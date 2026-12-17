package com.meterkb.platform.controller;

import com.meterkb.platform.aop.OperationLog;
import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.ChatConversation;
import com.meterkb.platform.service.ConversationService;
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

/**
 * 会话接口：一个会话 = 一份独立的 AI 记忆。
 */
@RestController
@RequestMapping("/api/conversations")
@RequiredArgsConstructor
public class ConversationController {

    private final ConversationService conversationService;

    @GetMapping
    public Result<List<ChatConversation>> list() {
        return Result.ok(conversationService.listMine());
    }

    @PostMapping
    @OperationLog("新建会话")
    public Result<ChatConversation> create(@Valid @RequestBody(required = false) Requests.ConversationCreate req) {
        return Result.ok(conversationService.create(req == null ? new Requests.ConversationCreate() : req));
    }

    @PutMapping("/{id}")
    @OperationLog("修改会话")
    public Result<ChatConversation> update(@PathVariable Long id,
                                          @Valid @RequestBody Requests.ConversationUpdate req) {
        return Result.ok(conversationService.update(id, req));
    }

    /** 删除会话：同时删除该会话的记忆（AI 侧工作记忆 + 归档），删除后不可恢复 */
    @DeleteMapping("/{id}")
    @OperationLog("删除会话")
    public Result<Void> delete(@PathVariable Long id) {
        conversationService.delete(id);
        return Result.ok();
    }

    @GetMapping("/{id}/messages")
    public Result<List<Map<String, Object>>> messages(@PathVariable Long id) {
        return Result.ok(conversationService.messages(id));
    }
}
