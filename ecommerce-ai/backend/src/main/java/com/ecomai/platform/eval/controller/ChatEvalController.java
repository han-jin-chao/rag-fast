package com.ecomai.platform.eval.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.eval.entity.EvalCase;
import com.ecomai.platform.eval.entity.EvalRun;
import com.ecomai.platform.eval.service.ChatEvalService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** 会话评测：从历史对话取轨迹、提升为用例、按会话执行评测。 */
@RestController
@RequestMapping("/api/eval")
@RequiredArgsConstructor
public class ChatEvalController {

    private final ChatEvalService chatEvalService;

    @OperationLog(value = "对话轨迹", module = "评测")
    @GetMapping("/traces")
    public Result<PageResult<Map<String, Object>>> traces(@RequestParam(defaultValue = "1") int page,
                                                          @RequestParam(defaultValue = "10") int size) {
        return Result.ok(chatEvalService.traces(page, size));
    }

    @OperationLog(value = "轨迹提升为用例", module = "评测")
    @PostMapping("/traces/promote")
    public Result<EvalCase> promote(@Valid @RequestBody Requests.PromoteCase req) {
        return Result.ok(chatEvalService.promote(req));
    }

    @OperationLog(value = "按会话评测", module = "评测")
    @PostMapping("/conversations/{id}/evaluate")
    public Result<EvalRun> evaluate(@PathVariable Long id) {
        return Result.ok(chatEvalService.evaluateConversation(id));
    }
}
