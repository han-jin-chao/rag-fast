package com.meterkb.platform.security;

import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;

/**
 * 当前登录用户（存放在 SecurityContext 的 principal）。
 */
public record LoginUser(Long id, String username, String role, String department) {

    /** 取当前登录用户；接口已受 Security 保护，理论上不会为空 */
    public static LoginUser current() {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof LoginUser user) {
            return user;
        }
        throw new com.meterkb.platform.common.BusinessException(401, "未登录或登录已失效");
    }

    public boolean isAdmin() {
        return "ADMIN".equals(role);
    }

    /** 管理员专属接口调用，非管理员直接 403 */
    public static void requireAdmin() {
        if (!current().isAdmin()) {
            throw new com.meterkb.platform.common.BusinessException(403, "仅管理员可执行该操作");
        }
    }
}
