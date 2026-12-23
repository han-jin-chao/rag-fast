package com.ecomai.platform.system.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.system.entity.SysUser;
import com.ecomai.platform.system.mapper.SysUserMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

/** 用户管理服务（管理员）：分页查询与状态 / 角色 / 部门 / 密码调整。 */
@Service
@RequiredArgsConstructor
public class UserService {

    private final SysUserMapper userMapper;
    private final PasswordEncoder passwordEncoder;

    public PageResult<SysUser> page(int page, int size, String keyword) {
        Page<SysUser> result = userMapper.selectPage(new Page<>(page, size),
                new LambdaQueryWrapper<SysUser>()
                        .and(keyword != null && !keyword.isBlank(), w -> w
                                .like(SysUser::getUsername, keyword)
                                .or().like(SysUser::getNickname, keyword))
                        .orderByAsc(SysUser::getId));
        result.getRecords().forEach(u -> u.setPassword(null));
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public SysUser updateStatus(Long id, Requests.UserStatus req) {
        SysUser user = requireUser(id);
        user.setStatus(req.getStatus());
        userMapper.updateById(user);
        user.setPassword(null);
        return user;
    }

    public SysUser updateRole(Long id, Requests.UserRole req) {
        SysUser user = requireUser(id);
        user.setRole(req.getRole());
        userMapper.updateById(user);
        user.setPassword(null);
        return user;
    }

    public SysUser updateDepartment(Long id, Requests.UserDepartment req) {
        SysUser user = requireUser(id);
        user.setDepartment(req.getDepartment());
        userMapper.updateById(user);
        user.setPassword(null);
        return user;
    }

    public void updatePassword(Long id, Requests.UserPassword req) {
        SysUser user = requireUser(id);
        user.setPassword(passwordEncoder.encode(req.getPassword()));
        userMapper.updateById(user);
    }

    private SysUser requireUser(Long id) {
        SysUser user = userMapper.selectById(id);
        if (user == null) {
            throw new BusinessException("用户不存在");
        }
        return user;
    }
}
