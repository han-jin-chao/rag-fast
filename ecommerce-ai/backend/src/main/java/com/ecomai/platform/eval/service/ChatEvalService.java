package com.ecomai.platform.eval.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.ecomai.platform.chat.entity.ChatConversation;
import com.ecomai.platform.chat.entity.ChatMessage;
import com.ecomai.platform.chat.mapper.ChatConversationMapper;
import com.ecomai.platform.chat.mapper.ChatMessageMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.eval.entity.EvalCase;
import com.ecomai.platform.eval.entity.EvalRun;
import com.ecomai.platform.eval.mapper.EvalCaseMapper;
import com.ecomai.platform.eval.mapper.EvalRunMapper;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 会话评测：把历史对话沉淀为评测用例并执行。
 * 说明：schema 未建独立的评测 trace 表，轨迹直接从 chat_message 的 assistant 消息派生。
 */
@Service
@RequiredArgsConstructor
public class ChatEvalService {

    private static final int TRACE_SCAN_LIMIT = 500;
    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("MMdd-HHmmss");

    private final ChatConversationMapper conversationMapper;
    private final ChatMessageMapper messageMapper;
    private final EvalCaseMapper evalCaseMapper;
    private final EvalRunMapper evalRunMapper;
    private final EvalRunner evalRunner;

    /** 轨迹列表：当前用户的 assistant 消息 + 其前一条 user 消息作为问题。 */
    public PageResult<Map<String, Object>> traces(int page, int size) {
        LoginUser user = SecurityUtils.current();
        LambdaQueryWrapper<ChatMessage> wrapper = new LambdaQueryWrapper<ChatMessage>()
                .eq(ChatMessage::getRole, "assistant")
                .eq(!user.isAdmin(), ChatMessage::getUserId, user.id())
                .orderByDesc(ChatMessage::getId)
                .last("OFFSET 0 ROWS FETCH NEXT " + TRACE_SCAN_LIMIT + " ROWS ONLY");
        List<ChatMessage> messages = messageMapper.selectList(wrapper);

        List<Map<String, Object>> all = new ArrayList<>();
        for (ChatMessage m : messages) {
            ChatMessage question = findPrecedingUserMessage(m);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("messageId", m.getId());
            item.put("conversationId", m.getConversationId());
            item.put("question", question == null ? "" : question.getContent());
            item.put("answer", m.getContent() == null ? "" : m.getContent());
            item.put("mode", m.getMode());
            item.put("multi", m.getMulti());
            item.put("createTime", m.getCreateTime());
            all.add(item);
        }

        int from = Math.min((page - 1) * size, all.size());
        int to = Math.min(from + size, all.size());
        return PageResult.of(all.subList(from, to), all.size());
    }

    /** 把一条 assistant 消息提升为评测用例。 */
    public EvalCase promote(Requests.PromoteCase req) {
        LoginUser user = SecurityUtils.current();
        ChatMessage message = messageMapper.selectById(req.getMessageId());
        if (message == null || !"assistant".equals(message.getRole())
                || (!user.isAdmin() && !user.id().equals(message.getUserId()))) {
            throw new BusinessException("消息不存在");
        }
        ChatMessage question = findPrecedingUserMessage(message);
        EvalCase c = new EvalCase();
        c.setQuestion(question == null || question.getContent() == null ? "" : question.getContent());
        c.setGroupName(req.getGroupName() == null || req.getGroupName().isBlank() ? "对话沉淀" : req.getGroupName());
        c.setExpected(req.getExpected());
        c.setExpectDocs(null);
        c.setSource("chat");
        c.setEnabled(1);
        evalCaseMapper.insert(c);
        return c;
    }

    /** 用会话中的用户提问构造用例并立即执行评测。 */
    public EvalRun evaluateConversation(Long conversationId) {
        LoginUser user = SecurityUtils.current();
        ChatConversation conversation = conversationMapper.selectById(conversationId);
        if (conversation == null || (!user.isAdmin() && !conversation.getUserId().equals(user.id()))) {
            throw new BusinessException("会话不存在");
        }
        List<ChatMessage> userMessages = messageMapper.selectList(
                new LambdaQueryWrapper<ChatMessage>()
                        .eq(ChatMessage::getConversationId, conversationId)
                        .eq(ChatMessage::getRole, "user")
                        .orderByAsc(ChatMessage::getId));
        List<Long> caseIds = new ArrayList<>();
        for (ChatMessage m : userMessages) {
            EvalCase c = new EvalCase();
            c.setQuestion(m.getContent() == null ? "" : m.getContent());
            c.setGroupName("会话评测");
            c.setExpected(null);
            c.setExpectDocs(null);
            c.setSource("chat");
            c.setEnabled(1);
            evalCaseMapper.insert(c);
            caseIds.add(c.getId());
        }
        if (caseIds.isEmpty()) {
            throw new BusinessException("该会话没有可评测的提问");
        }
        EvalRun run = new EvalRun();
        run.setPlanId(null);
        run.setMode("fast");
        run.setStatus("RUNNING");
        run.setTotal(caseIds.size());
        run.setPassed(0);
        run.setAvgScore(0f);
        evalRunMapper.insert(run);
        evalRunner.execute(run.getId(), caseIds, "fast");
        return run;
    }

    private ChatMessage findPrecedingUserMessage(ChatMessage assistant) {
        return messageMapper.selectOne(new LambdaQueryWrapper<ChatMessage>()
                .eq(ChatMessage::getConversationId, assistant.getConversationId())
                .eq(ChatMessage::getRole, "user")
                .lt(ChatMessage::getId, assistant.getId())
                .orderByDesc(ChatMessage::getId)
                .last("OFFSET 0 ROWS FETCH NEXT 1 ROWS ONLY"));
    }
}
