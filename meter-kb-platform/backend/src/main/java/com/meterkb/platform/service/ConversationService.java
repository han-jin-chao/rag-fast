package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.ChatConversation;
import com.meterkb.platform.entity.ChatMessage;
import com.meterkb.platform.mapper.ConversationMapper;
import com.meterkb.platform.mapper.MessageMapper;
import com.meterkb.platform.security.LoginUser;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * 会话服务：会话只能被本人访问；删除会话时同步删除其消息和 AI 侧记忆。
 */
@Service
@RequiredArgsConstructor
public class ConversationService extends ServiceImpl<ConversationMapper, ChatConversation> {

    private final MessageMapper messageMapper;
    private final AiClient aiClient;
    private final ObjectMapper objectMapper;

    public List<ChatConversation> listMine() {
        return list(new LambdaQueryWrapper<ChatConversation>()
            .eq(ChatConversation::getUserId, LoginUser.current().id())
            .orderByDesc(ChatConversation::getUpdateTime));
    }

    public ChatConversation create(Requests.ConversationCreate req) {
        ChatConversation c = new ChatConversation();
        c.setUserId(LoginUser.current().id());
        // thread_id 带 userId 前缀：记忆按账号 + 会话双重隔离，
        // 既避免不同账号串记忆，也便于按用户审计 / 排查（AI 侧按 thread_id 存记忆）
        c.setThreadId(LoginUser.current().id() + "_" + UUID.randomUUID().toString().replace("-", ""));
        c.setTitle(req.getTitle() == null || req.getTitle().isBlank() ? "新对话" : req.getTitle());
        c.setMode(req.getMode() == null ? "fast" : req.getMode());
        save(c);
        return c;
    }

    public ChatConversation update(Long id, Requests.ConversationUpdate req) {
        ChatConversation c = getOwn(id);
        if (req.getTitle() != null && !req.getTitle().isBlank()) {
            c.setTitle(req.getTitle());
        }
        if (req.getMode() != null) {
            c.setMode(req.getMode());
        }
        updateById(c);
        return c;
    }

    /** 删除会话 = 删除消息 + 删除 AI 侧记忆（工作记忆与归档一并清除） */
    @Transactional
    public void delete(Long id) {
        ChatConversation c = getOwn(id);
        removeById(id);
        messageMapper.delete(new LambdaQueryWrapper<ChatMessage>().eq(ChatMessage::getConversationId, id));
        aiClient.deleteSession(c.getThreadId());
    }

    public List<Map<String, Object>> messages(Long id) {
        getOwn(id);
        List<ChatMessage> list = messageMapper.selectList(new LambdaQueryWrapper<ChatMessage>()
            .eq(ChatMessage::getConversationId, id)
            .orderByAsc(ChatMessage::getCreateTime)
            .orderByAsc(ChatMessage::getId));
        return list.stream().map(m -> {
            // trace 可为 null，Map.of 不接受 null，这里用 HashMap 组装
            Map<String, Object> item = new java.util.HashMap<>();
            item.put("id", m.getId());
            item.put("role", m.getRole());
            item.put("content", m.getContent() == null ? "" : m.getContent());
            item.put("trace", parseTrace(m.getTrace()));
            item.put("createTime", m.getCreateTime());
            return item;
        }).toList();
    }

    /**
     * trace 在库里是 JSON 字符串，读出时还原为数组返回。
     * 前端按数组渲染工具轨迹，若直接透传字符串会导致渲染报错、整页白屏。
     */
    private List<Map<String, Object>> parseTrace(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        try {
            return objectMapper.readValue(json, new TypeReference<List<Map<String, Object>>>() {
            });
        } catch (Exception e) {
            return List.of();
        }
    }

    /** 取本人会话，不存在或不属于本人都按“会话不存在”处理，避免越权探测 */
    public ChatConversation getOwn(Long id) {
        ChatConversation c = getById(id);
        if (c == null || !c.getUserId().equals(LoginUser.current().id())) {
            throw new BusinessException("会话不存在");
        }
        return c;
    }

    public void saveMessage(Long conversationId, String role, String content) {
        saveMessage(conversationId, role, content, null);
    }

    public void saveMessage(Long conversationId, String role, String content, String trace) {
        ChatMessage m = new ChatMessage();
        m.setConversationId(conversationId);
        m.setRole(role);
        m.setContent(content);
        m.setTrace(trace);
        messageMapper.insert(m);
    }
}
