package com.ecomai.platform.chat.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.chat.entity.ChatConversation;
import com.ecomai.platform.chat.entity.ChatMessage;
import com.ecomai.platform.chat.mapper.ChatConversationMapper;
import com.ecomai.platform.chat.mapper.ChatMessageMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 会话服务：会话归属校验，仅本人（或管理员）可访问；删除会话时同步清理消息。
 */
@Service
@RequiredArgsConstructor
public class ConversationService extends ServiceImpl<ChatConversationMapper, ChatConversation> {

    private final ChatMessageMapper messageMapper;

    public List<ChatConversation> listMine() {
        LoginUser user = SecurityUtils.current();
        LambdaQueryWrapper<ChatConversation> wrapper = new LambdaQueryWrapper<ChatConversation>()
                .orderByDesc(ChatConversation::getUpdateTime)
                .orderByDesc(ChatConversation::getId);
        if (!user.isAdmin()) {
            wrapper.eq(ChatConversation::getUserId, user.id());
        }
        return list(wrapper);
    }

    public ChatConversation create(Requests.ConversationCreate req) {
        LoginUser user = SecurityUtils.current();
        ChatConversation c = new ChatConversation();
        c.setUserId(user.id());
        c.setTitle(req.getTitle() == null || req.getTitle().isBlank() ? "新对话" : req.getTitle().trim());
        c.setMode(req.getMode() == null || req.getMode().isBlank() ? "fast" : req.getMode());
        c.setMulti(Boolean.TRUE.equals(req.getMulti()) ? 1 : 0);
        save(c);
        return c;
    }

    public ChatConversation update(Long id, Requests.ConversationUpdate req) {
        ChatConversation c = getOwn(id);
        if (req.getTitle() != null && !req.getTitle().isBlank()) {
            c.setTitle(req.getTitle().trim());
        }
        if (req.getMode() != null && !req.getMode().isBlank()) {
            c.setMode(req.getMode());
        }
        updateById(c);
        return c;
    }

    @Transactional
    public void delete(Long id) {
        getOwn(id);
        removeById(id);
        messageMapper.delete(new LambdaQueryWrapper<ChatMessage>()
                .eq(ChatMessage::getConversationId, id));
    }

    public List<Map<String, Object>> messages(Long id) {
        getOwn(id);
        List<ChatMessage> list = messageMapper.selectList(new LambdaQueryWrapper<ChatMessage>()
                .eq(ChatMessage::getConversationId, id)
                .orderByAsc(ChatMessage::getCreateTime)
                .orderByAsc(ChatMessage::getId));
        return list.stream().map(m -> {
            Map<String, Object> item = new HashMap<>();
            item.put("id", m.getId());
            item.put("role", m.getRole());
            item.put("content", m.getContent() == null ? "" : m.getContent());
            item.put("trace", m.getTrace() == null ? "" : m.getTrace());
            item.put("mode", m.getMode());
            item.put("multi", m.getMulti());
            item.put("createTime", m.getCreateTime());
            return item;
        }).toList();
    }

    /** 取会话并做归属校验：不存在或不属于本人（非管理员）统一按“会话不存在”处理，避免越权探测。 */
    public ChatConversation getOwn(Long id) {
        ChatConversation c = getById(id);
        LoginUser user = SecurityUtils.current();
        if (c == null || (!user.isAdmin() && !c.getUserId().equals(user.id()))) {
            throw new BusinessException("会话不存在");
        }
        return c;
    }

    public void saveMessage(Long conversationId, Long userId, String role, String content,
                            String trace, String mode, Integer multi) {
        ChatMessage m = new ChatMessage();
        m.setConversationId(conversationId);
        m.setUserId(userId);
        m.setRole(role);
        m.setContent(content);
        m.setTrace(trace);
        m.setMode(mode);
        m.setMulti(multi);
        messageMapper.insert(m);
    }
}
