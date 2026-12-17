package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.ChatConversation;
import com.meterkb.platform.entity.KbFile;
import com.meterkb.platform.entity.SysUser;
import com.meterkb.platform.mapper.ConversationMapper;
import com.meterkb.platform.mapper.FileMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.HashMap;
import java.util.Map;

/**
 * 用户管理（管理员）与平台统计。
 */
@Service
@RequiredArgsConstructor
public class UserService {

    private final AuthService authService;
    private final PasswordEncoder passwordEncoder;
    private final FileMapper fileMapper;
    private final ConversationMapper conversationMapper;

    public PageResult<Map<String, Object>> page(String keyword, int page, int size) {
        LambdaQueryWrapper<SysUser> wrapper = new LambdaQueryWrapper<>();
        if (keyword != null && !keyword.isBlank()) {
            wrapper.and(w -> w.like(SysUser::getUsername, keyword).or().like(SysUser::getNickname, keyword));
        }
        wrapper.orderByDesc(SysUser::getCreateTime);
        Page<SysUser> result = authService.page(new Page<>(page, size), wrapper);
        return new PageResult<>(result.getRecords().stream().map(UserService::toVo).toList(), result.getTotal());
    }

    public void updateStatus(Long id, Integer status) {
        if (status == null || (status != 0 && status != 1)) {
            throw new BusinessException("状态只能是 0 或 1");
        }
        SysUser user = getNotNull(id);
        if (status == 0 && isLastEnabledAdmin(user)) {
            throw new BusinessException("不能禁用最后一个启用的管理员");
        }
        user.setStatus(status);
        authService.updateById(user);
        // 禁用后让其已登录的 token 立即失效
        if (status == 0) {
            authService.evictUserTokens(id);
        }
    }

    public void updateRole(Long id, String role) {
        SysUser user = getNotNull(id);
        if ("ADMIN".equals(user.getRole()) && !"ADMIN".equals(role) && isLastEnabledAdmin(user)) {
            throw new BusinessException("不能把最后一个启用的管理员降为普通用户");
        }
        user.setRole(role);
        authService.updateById(user);
        // 角色变更后旧 token 里的角色信息过期，强制重新登录
        authService.evictUserTokens(id);
    }

    public void updateDepartment(Long id, String department) {
        SysUser user = getNotNull(id);
        user.setDepartment(department == null ? null : department.trim());
        authService.updateById(user);
    }

    public void resetPassword(Long id, Requests.UserPassword req) {
        SysUser user = getNotNull(id);
        user.setPassword(passwordEncoder.encode(req.getPassword()));
        authService.updateById(user);
        authService.evictUserTokens(id);
    }

    public Map<String, Object> stats() {
        Map<String, Object> stats = new HashMap<>();
        stats.put("userCount", authService.count());
        stats.put("fileCount", fileMapper.selectCount(null));
        stats.put("conversationCount", conversationMapper.selectCount(null));
        stats.put("pendingCount", fileMapper.selectCount(
            new LambdaQueryWrapper<KbFile>().eq(KbFile::getStatus, KbFile.PENDING)));
        return stats;
    }

    /**
     * 该账号是否为「最后一个处于启用状态的管理员」。
     * 是则禁止停用 / 降为普通用户，避免平台被锁死；不再对内置 admin(id=1) 做特殊限制。
     */
    private boolean isLastEnabledAdmin(SysUser user) {
        if (!"ADMIN".equals(user.getRole()) || user.getStatus() == null || user.getStatus() != 1) {
            return false;
        }
        Long count = authService.count(new LambdaQueryWrapper<SysUser>()
            .eq(SysUser::getRole, "ADMIN")
            .eq(SysUser::getStatus, 1));
        return count != null && count <= 1;
    }

    private SysUser getNotNull(Long id) {
        SysUser user = authService.getById(id);
        if (user == null) {
            throw new BusinessException("用户不存在");
        }
        return user;
    }

    private static Map<String, Object> toVo(SysUser u) {
        Map<String, Object> vo = new HashMap<>();
        vo.put("id", u.getId());
        vo.put("username", u.getUsername());
        vo.put("nickname", u.getNickname());
        vo.put("department", u.getDepartment());
        vo.put("role", u.getRole());
        vo.put("status", u.getStatus());
        vo.put("createTime", u.getCreateTime());
        return vo;
    }
}
