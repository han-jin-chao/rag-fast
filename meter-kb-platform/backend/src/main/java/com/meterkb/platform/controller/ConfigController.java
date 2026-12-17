package com.meterkb.platform.controller;

import com.meterkb.platform.common.Result;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/**
 * 运行时配置中心（仅管理员）：页面调整模型 / Token / RAG / Agent 参数，AI 服务热更新。
 */
@RestController
@RequestMapping("/api/admin/config")
@RequiredArgsConstructor
public class ConfigController {

    private final AiClient aiClient;

    /** 当前生效配置 + 前端渲染 schema */
    @GetMapping
    public Result<Map<String, Object>> get() {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.getConfig());
    }

    /** 部分更新：只提交需要改的段与键 */
    @PutMapping
    public Result<Map<String, Object>> update(@RequestBody Map<String, Object> patch) {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.updateConfig(patch));
    }

    /** 清空覆盖文件，恢复代码默认值 */
    @DeleteMapping
    public Result<Map<String, Object>> reset() {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.resetConfig());
    }
}
