package com.ecomai.platform.aop;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 操作日志注解：标注在 Controller 方法上，切面异步记录操作人、模块、参数与 IP。
 */
@Target(ElementType.METHOD)
@Retention(RetentionPolicy.RUNTIME)
public @interface OperationLog {

    /** 操作描述，如 "上传文件" */
    String value();

    /** 业务模块，落库到 sys_audit_log.module */
    String module() default "通用";
}
