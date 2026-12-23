package com.ecomai.platform.system.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.system.entity.SysAuditLog;
import com.ecomai.platform.system.mapper.SysAuditLogMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

/** 操作日志查询。 */
@Service
@RequiredArgsConstructor
public class AuditService {

    private final SysAuditLogMapper auditLogMapper;

    /** 全量分页（管理员）。 */
    public PageResult<SysAuditLog> page(int page, int size, String module, String keyword) {
        Page<SysAuditLog> result = auditLogMapper.selectPage(new Page<>(page, size),
                new LambdaQueryWrapper<SysAuditLog>()
                        .eq(module != null && !module.isBlank(), SysAuditLog::getModule, module)
                        .and(keyword != null && !keyword.isBlank(), w -> w
                                .like(SysAuditLog::getUsername, keyword)
                                .or().like(SysAuditLog::getAction, keyword))
                        .orderByDesc(SysAuditLog::getId));
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    /** 我的操作日志。 */
    public PageResult<SysAuditLog> pageMine(int page, int size) {
        LoginUser user = SecurityUtils.current();
        Page<SysAuditLog> result = auditLogMapper.selectPage(new Page<>(page, size),
                new LambdaQueryWrapper<SysAuditLog>()
                        .eq(SysAuditLog::getUserId, user.id())
                        .orderByDesc(SysAuditLog::getId));
        return PageResult.of(result.getRecords(), result.getTotal());
    }
}
