package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 系统用户 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("sys_user")
public class SysUser extends BaseEntity {

    private String username;
    private String password;
    private String nickname;
    /** 部门，用于企业技能的部门级授权 */
    private String department;
    /** USER / ADMIN / REVIEWER */
    private String role;
    /** 1 启用 / 0 禁用 */
    private Integer status;
}
