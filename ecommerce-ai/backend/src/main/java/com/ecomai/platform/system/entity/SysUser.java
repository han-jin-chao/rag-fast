package com.ecomai.platform.system.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

@Data
@EqualsAndHashCode(callSuper = true)
@TableName("sys_user")
public class SysUser extends BaseEntity {

    private String username;
    private String nickname;
    private String password;
    private String role;
    private String department;
    private Integer status;
    /** 是否必须修改初始密码（默认口令登录后强制改密）：1 是 / 0 否 */
    private Integer mustChangePassword;
}
