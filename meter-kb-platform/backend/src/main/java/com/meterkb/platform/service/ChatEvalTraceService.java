package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.ChatConversation;
import com.meterkb.platform.entity.ChatEvalTrace;
import com.meterkb.platform.entity.EvalCase;
import com.meterkb.platform.mapper.ChatEvalTraceMapper;
import com.meterkb.platform.mapper.EvalCaseMapper;
import com.meterkb.platform.security.LoginUser;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 对话评测轨迹：评测模式下的问答留痕，以及一键沉淀为回归用例。
 */
@Service
@RequiredArgsConstructor
public class ChatEvalTraceService {

    private final ChatEvalTraceMapper traceMapper;
    private final EvalCaseMapper evalCaseMapper;
    private final FileService fileService;
    private final ObjectMapper objectMapper;
    private final ConversationService conversationService;
    private final EvalService evalService;

    /** 记录一轮评测轨迹（由对话服务在完成回答后调用），返回带 id 的轨迹 */
    public ChatEvalTrace record(
            ChatConversation conv, Requests.ChatSend req, String answer, String mode,
            long startAt, LoginUser user) {
        ChatEvalTrace trace = new ChatEvalTrace();
        trace.setConversationId(conv.getThreadId());
        trace.setQuestion(req.getQuestion());
        trace.setAnswer(answer);
        trace.setSourcesJson(writeSources(answer));
        trace.setMode(mode);
        trace.setLatencyMs(System.currentTimeMillis() - startAt);
        trace.setPromoted(0);
        if (user != null) {
            trace.setUserId(user.id());
            trace.setUsername(user.username());
        }
        traceMapper.insert(trace);
        return trace;
    }

    /** 记录一轮评测轨迹（供其它场景复用） */
    public void record(ChatEvalTrace trace) {
        trace.setPromoted(0);
        traceMapper.insert(trace);
    }

    /** 从回答正文中识别被引用的知识库文件名，作为评测用例的期望文档 */
    private String writeSources(String answer) {
        if (answer == null || answer.isBlank()) {
            return null;
        }
        List<String> names = new java.util.ArrayList<>();
        try {
            for (String name : fileService.listAllNames()) {
                if (name != null && answer.contains(name)) {
                    names.add(name);
                }
            }
        } catch (Exception ignored) {
            // 识别来源失败不影响轨迹记录
        }
        if (names.isEmpty()) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(names);
        } catch (JsonProcessingException e) {
            return null;
        }
    }

    /** 轨迹列表：管理员看全部，普通用户只看自己的 */
    public Map<String, Object> page(LoginUser user, Integer page, Integer size) {
        int p = page == null || page < 1 ? 1 : page;
        int s = size == null || size < 1 ? 10 : Math.min(size, 100);
        // SQL Server 的 COUNT 查询不能带 ORDER BY，计数与列表分开构造条件
        LambdaQueryWrapper<ChatEvalTrace> countWrapper = new LambdaQueryWrapper<ChatEvalTrace>()
                .eq(!user.isAdmin(), ChatEvalTrace::getUserId, user.id());
        long total = traceMapper.selectCount(countWrapper);
        List<ChatEvalTrace> records = traceMapper.selectList(new LambdaQueryWrapper<ChatEvalTrace>()
                .eq(!user.isAdmin(), ChatEvalTrace::getUserId, user.id())
                .orderByDesc(ChatEvalTrace::getId)
                .last("OFFSET " + ((long) (p - 1) * s) + " ROWS FETCH NEXT " + s + " ROWS ONLY"));
        return Map.of("records", records.stream().map(this::toVo).toList(), "total", total);
    }

    /** 把轨迹沉淀为评测用例，并标记轨迹已沉淀 */
    public Map<String, Object> promote(Requests.PromoteChatCase req, LoginUser user) {
        ChatEvalTrace trace = traceNotNull(req.traceId);
        if (!user.isAdmin() && !user.id().equals(trace.getUserId())) {
            throw new BusinessException(403, "只能沉淀自己的评测轨迹");
        }
        List<String> docs = readSources(trace.getSourcesJson());

        EvalCase c = new EvalCase();
        c.setGroupName(emptyToNull(req.groupName) == null ? "通用" : req.groupName.trim());
        c.setQuestion(trace.getQuestion());
        // 未手动补充预期答案时，用实际回答作为回归基线
        c.setExpectedAnswer(emptyToNull(req.expectedAnswer) == null
                ? trace.getAnswer() : req.expectedAnswer.trim());
        c.setExpectedDocs(docs.isEmpty() ? null : String.join(",", docs));
        c.setEnabled(1);
        c.setSource("chat");
        evalCaseMapper.insert(c);

        trace.setPromoted(1);
        traceMapper.updateById(trace);

        Map<String, Object> vo = new HashMap<>();
        vo.put("caseId", c.getId());
        vo.put("question", c.getQuestion());
        vo.put("groupName", c.getGroupName());
        return vo;
    }

    public void delete(Long id, LoginUser user) {
        ChatEvalTrace trace = traceNotNull(id);
        if (!user.isAdmin() && !user.id().equals(trace.getUserId())) {
            throw new BusinessException(403, "只能删除自己的评测轨迹");
        }
        traceMapper.deleteById(id);
    }

    /**
     * 一键评测某个会话：把该会话在评测模式下记录的问答轨迹跑成一个评测批次。
     * 轨迹的 conversationId 存的是 threadId，需先由会话反查。
     */
    public Map<String, Object> evaluateConversation(Long conversationId) {
        ChatConversation conv = conversationService.getOwn(conversationId);
        List<ChatEvalTrace> traces = traceMapper.selectList(new LambdaQueryWrapper<ChatEvalTrace>()
                .eq(ChatEvalTrace::getConversationId, conv.getThreadId())
                .orderByAsc(ChatEvalTrace::getId));
        if (traces.isEmpty()) {
            throw new BusinessException("该会话暂无评测轨迹，请先开启评测模式后提问");
        }
        List<Map<String, Object>> aiCases = traces.stream().map(t -> {
            Map<String, Object> m = new HashMap<>();
            // 用例 id 用轨迹 id，便于结果反查轨迹
            m.put("id", t.getId());
            m.put("group", "对话评测");
            m.put("question", t.getQuestion());
            m.put("expected_answer", t.getAnswer() == null ? "" : t.getAnswer());
            m.put("expected_docs", readSources(t.getSourcesJson()));
            return m;
        }).toList();
        String title = conv.getTitle() == null || conv.getTitle().isBlank() ? "未命名会话" : conv.getTitle();
        return evalService.createRunFromCases(aiCases, "对话评测 · " + title, "deep", 5, "对话评测");
    }

    private ChatEvalTrace traceNotNull(Long id) {
        ChatEvalTrace trace = id == null ? null : traceMapper.selectById(id);
        if (trace == null) {
            throw new BusinessException("评测轨迹不存在");
        }
        return trace;
    }

    /** sourcesJson（数组） -> 文件名列表 */
    private List<String> readSources(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        try {
            List<String> list = objectMapper.readValue(json, new TypeReference<List<String>>() {});
            return list == null ? List.of() : list;
        } catch (JsonProcessingException e) {
            return List.of();
        }
    }

    private static String emptyToNull(String s) {
        return s == null || s.isBlank() ? null : s.trim();
    }

    private Map<String, Object> toVo(ChatEvalTrace t) {
        Map<String, Object> vo = new HashMap<>();
        vo.put("id", t.getId());
        vo.put("conversationId", t.getConversationId());
        vo.put("messageId", t.getMessageId());
        vo.put("question", t.getQuestion());
        vo.put("answer", t.getAnswer());
        vo.put("sources", readSources(t.getSourcesJson()));
        vo.put("mode", t.getMode());
        vo.put("latencyMs", t.getLatencyMs());
        vo.put("promoted", t.getPromoted() != null && t.getPromoted() == 1);
        vo.put("username", t.getUsername());
        vo.put("createTime", t.getCreateTime() == null ? "" : t.getCreateTime().toString());
        return vo;
    }
}
