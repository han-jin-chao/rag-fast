package com.ecomai.platform.system.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.config.AppProperties;
import com.ecomai.platform.security.JwtUtil;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.system.entity.SysUser;
import com.ecomai.platform.system.mapper.SysUserMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;

@Slf4j
@Service
@RequiredArgsConstructor
public class AuthService {

    private final SysUserMapper userMapper;
    private final PasswordEncoder passwordEncoder;
    private final JwtUtil jwtUtil;
    private final AppProperties props;
    private final StringRedisTemplate redis;

    public Map<String, Object> login(String username, String password) {
        String failKey = "ecom:login:fail:" + username;
        String failCount = redis.opsForValue().get(failKey);
        if (failCount != null && Integer.parseInt(failCount) >= 5) {
            throw new BusinessException(429, "失败次数过多，请 15 分钟后重试");
        }
        SysUser user = userMapper.selectOne(new LambdaQueryWrapper<SysUser>()
                .eq(SysUser::getUsername, username));
        if (user == null || !passwordEncoder.matches(password, user.getPassword())) {
            redis.opsForValue().increment(failKey);
            redis.expire(failKey, Duration.ofMinutes(15));
            throw new BusinessException(401, "用户名或密码错误");
        }
        if (user.getStatus() == null || user.getStatus() != 1) {
            throw new BusinessException(403, "账号已停用");
        }
        redis.delete(failKey);

        String token = jwtUtil.createToken(user.getId(), user.getUsername(), user.getRole());
        redis.opsForValue().set("ecom:auth:token:" + token, String.valueOf(user.getId()),
                Duration.ofHours(props.getJwtExpireHours()));

        Map<String, Object> data = new HashMap<>();
        data.put("token", token);
        data.put("user", toInfo(user));
        return data;
    }

    public void logout(String token) {
        if (token != null && !token.isBlank()) {
            redis.delete("ecom:auth:token:" + token);
            redis.opsForValue().set("ecom:auth:logout:" + token, "1",
                    Duration.ofHours(props.getJwtExpireHours()));
        }
    }

    public Map<String, Object> me() {
        LoginUser current = SecurityUtils.current();
        SysUser user = userMapper.selectById(current.id());
        if (user == null) {
            throw new BusinessException(401, "用户不存在");
        }
        return toInfo(user);
    }

    public Map<String, Object> register(String username, String password, String nickname, String department) {
        Long exists = userMapper.selectCount(new LambdaQueryWrapper<SysUser>()
                .eq(SysUser::getUsername, username));
        if (exists != null && exists > 0) {
            throw new BusinessException(400, "用户名已存在");
        }
        SysUser user = new SysUser();
        user.setUsername(username);
        user.setNickname(nickname == null || nickname.isBlank() ? username : nickname);
        user.setPassword(passwordEncoder.encode(password));
        user.setRole("USER");
        user.setDepartment(department);
        user.setStatus(1);
        userMapper.insert(user);
        return toInfo(user);
    }

    public Map<String, Object> toInfo(SysUser user) {
        Map<String, Object> info = new HashMap<>();
        info.put("id", user.getId());
        info.put("username", user.getUsername());
        info.put("nickname", user.getNickname());
        info.put("role", user.getRole());
        info.put("department", user.getDepartment());
        info.put("status", user.getStatus());
        // 默认口令用户标记需改密，前端据此提示
        info.put("mustChangePassword", user.getMustChangePassword() != null && user.getMustChangePassword() == 1);
        return info;
    }
}
