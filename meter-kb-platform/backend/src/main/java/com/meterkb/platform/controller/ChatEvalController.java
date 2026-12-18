package com.meterkb.platform.controller;

import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.ChatEvalTraceService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/**
 * 对话评测轨迹（所有登录用户）：查看自己在评测模式下的问答留痕，
 * 可一键沉淀为评测用例或删除。
 */
@RestController
@RequestMapping("/api/eval/traces")
@RequiredArgsConstructor
public class ChatEvalController {

    private final ChatEvalTraceService traceService;

    @GetMapping
    public Result<Map<String, Object>> list(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        return Result.ok(traceService.page(LoginUser.current(), page, size));
    }

    /** 沉淀为评测用例（归属当前登录用户） */
    @PostMapping("/promote")
    public Result<Map<String, Object>> promote(@Valid @RequestBody Requests.PromoteChatCase req) {
        return Result.ok(traceService.promote(req, LoginUser.current()));
    }

    @DeleteMapping("/{id}")
    public Result<Void> delete(@PathVariable Long id) {
        traceService.delete(id, LoginUser.current());
        return Result.ok();
    }
}
