package com.meterkb.platform.controller;

import com.meterkb.platform.aop.OperationLog;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.AuthService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/**
 * 认证接口：登录 / 注册 / 登出 / 当前用户。
 */
@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

    private final AuthService authService;

    @PostMapping("/login")
    @OperationLog("用户登录")
    public Result<Map<String, Object>> login(@Valid @RequestBody Requests.Login req) {
        return Result.ok(authService.login(req));
    }

    @PostMapping("/register")
    @OperationLog("用户注册")
    public Result<Void> register(@Valid @RequestBody Requests.Register req) {
        authService.register(req);
        return Result.ok();
    }

    @PostMapping("/logout")
    public Result<Void> logout(@RequestHeader("Authorization") String authorization) {
        authService.logout(authorization.substring(7));
        return Result.ok();
    }

    @GetMapping("/me")
    public Result<Map<String, Object>> me() {
        return Result.ok(authService.currentUser());
    }

    @GetMapping("/ping")
    public Result<Long> ping() {
        return Result.ok(LoginUser.current().id());
    }
}
