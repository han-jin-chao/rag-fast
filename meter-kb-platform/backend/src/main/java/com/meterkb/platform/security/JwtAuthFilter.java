package com.meterkb.platform.security;

import com.meterkb.platform.entity.SysUser;
import com.meterkb.platform.service.AuthService;
import io.jsonwebtoken.Claims;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.List;

/**
 * JWT 认证过滤器：签名有效 + Redis 中存在该 token（未登出）+ 用户未被禁用，三者都满足才放行。
 */
@Component
@RequiredArgsConstructor
public class JwtAuthFilter extends OncePerRequestFilter {

    private final JwtUtil jwtUtil;
    private final AuthService authService;

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String header = request.getHeader("Authorization");
        if (header != null && header.startsWith("Bearer ")) {
            String token = header.substring(7);
            LoginUser user = resolve(token);
            if (user != null) {
                List<SimpleGrantedAuthority> authorities =
                    List.of(new SimpleGrantedAuthority("ROLE_" + user.role()));
                SecurityContextHolder.getContext().setAuthentication(
                    new UsernamePasswordAuthenticationToken(user, null, authorities));
            }
        }
        chain.doFilter(request, response);
    }

    private LoginUser resolve(String token) {
        Claims claims = jwtUtil.parse(token);
        if (claims == null) {
            return null;
        }
        Long userId = Long.valueOf(claims.getSubject());
        // Redis 不存在说明已登出或已过期
        if (!authService.isTokenActive(token, userId)) {
            return null;
        }
        SysUser user = authService.getById(userId);
        if (user == null || user.getStatus() != 1) {
            return null;
        }
        return new LoginUser(
            user.getId(), user.getUsername(), user.getRole(), user.getDepartment());
    }
}
