package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.SysUser;
import com.meterkb.platform.mapper.UserMapper;
import com.meterkb.platform.security.JwtUtil;
import com.meterkb.platform.security.LoginUser;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.Map;

/**
 * 认证服务：登录签发 JWT（token 存 Redis）、登出即失效、Redis 登录失败限流。
 *
 * Redis 键约定：
 *   auth:token:{token}          → 用户 id，TTL 与 JWT 一致；登出直接删除
 *   login:fail:{username}       → 15 分钟内失败次数，达到 5 次锁定
 */
@Service
@RequiredArgsConstructor
public class AuthService extends ServiceImpl<UserMapper, SysUser> {

    private static final String TOKEN_KEY = "auth:token:";
    private static final String FAIL_KEY = "login:fail:";
    private static final int MAX_FAIL = 5;
    private static final Duration FAIL_WINDOW = Duration.ofMinutes(15);

    private final JwtUtil jwtUtil;
    private final PasswordEncoder passwordEncoder;
    private final StringRedisTemplate redis;

    public Map<String, Object> login(Requests.Login req) {
        String failKey = FAIL_KEY + req.getUsername();
        String fails = redis.opsForValue().get(failKey);
        if (fails != null && Integer.parseInt(fails) >= MAX_FAIL) {
            throw new BusinessException("登录失败次数过多，请 15 分钟后再试");
        }

        SysUser user = getOne(new LambdaQueryWrapper<SysUser>().eq(SysUser::getUsername, req.getUsername()));
        if (user == null || !passwordEncoder.matches(req.getPassword(), user.getPassword())) {
            Long count = redis.opsForValue().increment(failKey);
            if (count != null && count == 1) {
                redis.expire(failKey, FAIL_WINDOW);
            }
            throw new BusinessException("用户名或密码错误");
        }
        if (user.getStatus() != 1) {
            throw new BusinessException("账号已被禁用，请联系管理员");
        }
        redis.delete(failKey);

        String token = jwtUtil.generate(user.getId(), user.getRole());
        redis.opsForValue().set(TOKEN_KEY + token, String.valueOf(user.getId()),
            Duration.ofMillis(jwtUtil.getExpireMillis()));

        return Map.of("token", token, "user", toVo(user));
    }

    public void register(Requests.Register req) {
        long exists = count(new LambdaQueryWrapper<SysUser>().eq(SysUser::getUsername, req.getUsername()));
        if (exists > 0) {
            throw new BusinessException("用户名已存在");
        }
        SysUser user = new SysUser();
        user.setUsername(req.getUsername());
        user.setPassword(passwordEncoder.encode(req.getPassword()));
        user.setNickname(req.getNickname() == null || req.getNickname().isBlank() ? req.getUsername() : req.getNickname());
        user.setRole("USER");
        user.setStatus(1);
        save(user);
    }

    public void logout(String token) {
        redis.delete(TOKEN_KEY + token);
    }

    /** token 是否仍有效（未登出、未过期） */
    public boolean isTokenActive(String token, Long userId) {
        return String.valueOf(userId).equals(redis.opsForValue().get(TOKEN_KEY + token));
    }

    /** 当前用户信息（密码永不外泄） */
    public Map<String, Object> currentUser() {
        SysUser user = getById(LoginUser.current().id());
        if (user == null) {
            throw new BusinessException(401, "用户不存在");
        }
        return toVo(user);
    }

    /** 修改密码 / 禁用用户后，让其已签发的 token 全部失效 */
    public void evictUserTokens(Long userId) {
        var keys = redis.keys(TOKEN_KEY + "*");
        if (keys == null) {
            return;
        }
        for (String key : keys) {
            if (String.valueOf(userId).equals(redis.opsForValue().get(key))) {
                redis.delete(key);
            }
        }
    }

    private Map<String, Object> toVo(SysUser user) {
        return Map.of("id", user.getId(), "username", user.getUsername(),
            "nickname", user.getNickname() == null ? user.getUsername() : user.getNickname(),
            "role", user.getRole(),
            "department", user.getDepartment() == null ? "" : user.getDepartment());
    }
}
