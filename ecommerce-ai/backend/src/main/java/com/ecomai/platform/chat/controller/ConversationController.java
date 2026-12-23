package com.ecomai.platform.chat.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.chat.entity.ChatConversation;
import com.ecomai.platform.chat.service.ConversationService;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** 会话管理：列表 / 新建 / 重命名 / 删除 / 消息记录，均做归属校验。 */
@RestController
@RequestMapping("/api/conversations")
@RequiredArgsConstructor
public class ConversationController {

    private final ConversationService conversationService;

    @OperationLog(value = "查询会话列表", module = "对话")
    @GetMapping
    public Result<List<ChatConversation>> list() {
        return Result.ok(conversationService.listMine());
    }

    @OperationLog(value = "新建会话", module = "对话")
    @PostMapping
    public Result<ChatConversation> create(@Valid @RequestBody Requests.ConversationCreate req) {
        return Result.ok(conversationService.create(req));
    }

    @OperationLog(value = "更新会话", module = "对话")
    @PutMapping("/{id}")
    public Result<ChatConversation> update(@PathVariable Long id,
                                           @Valid @RequestBody Requests.ConversationUpdate req) {
        return Result.ok(conversationService.update(id, req));
    }

    @OperationLog(value = "删除会话", module = "对话")
    @DeleteMapping("/{id}")
    public Result<Boolean> delete(@PathVariable Long id) {
        conversationService.delete(id);
        return Result.ok(true);
    }

    @OperationLog(value = "查询会话消息", module = "对话")
    @GetMapping("/{id}/messages")
    public Result<List<Map<String, Object>>> messages(@PathVariable Long id) {
        return Result.ok(conversationService.messages(id));
    }
}
