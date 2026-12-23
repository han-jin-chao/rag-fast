package com.ecomai.platform.system.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.system.entity.SysUser;
import com.ecomai.platform.system.service.UserService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 用户管理（仅管理员）。 */
@RestController
@RequestMapping("/api/users")
@RequiredArgsConstructor
@PreAuthorize("hasRole('ADMIN')")
public class UserController {

    private final UserService userService;

    @OperationLog(value = "用户分页", module = "用户管理")
    @GetMapping
    public Result<PageResult<SysUser>> page(@RequestParam(defaultValue = "1") int page,
                                      @RequestParam(defaultValue = "10") int size,
                                      @RequestParam(required = false) String keyword) {
        return Result.ok(userService.page(page, size, keyword));
    }

    @OperationLog(value = "调整用户状态", module = "用户管理")
    @PutMapping("/{id}/status")
    public Result<SysUser> status(@PathVariable Long id, @Valid @RequestBody Requests.UserStatus req) {
        return Result.ok(userService.updateStatus(id, req));
    }

    @OperationLog(value = "调整用户角色", module = "用户管理")
    @PutMapping("/{id}/role")
    public Result<SysUser> role(@PathVariable Long id, @Valid @RequestBody Requests.UserRole req) {
        return Result.ok(userService.updateRole(id, req));
    }

    @OperationLog(value = "调整用户部门", module = "用户管理")
    @PutMapping("/{id}/department")
    public Result<SysUser> department(@PathVariable Long id,
                                      @Valid @RequestBody Requests.UserDepartment req) {
        return Result.ok(userService.updateDepartment(id, req));
    }

    @OperationLog(value = "重置用户密码", module = "用户管理")
    @PutMapping("/{id}/password")
    public Result<Boolean> password(@PathVariable Long id,
                                    @Valid @RequestBody Requests.UserPassword req) {
        userService.updatePassword(id, req);
        return Result.ok(true);
    }
}
