package com.ecomai.platform.security;

public record LoginUser(Long id, String username, String role, String department) {

    public static final String ATTRIBUTE = "LOGIN_USER";

    public boolean isAdmin() {
        return "ADMIN".equalsIgnoreCase(role);
    }
}
