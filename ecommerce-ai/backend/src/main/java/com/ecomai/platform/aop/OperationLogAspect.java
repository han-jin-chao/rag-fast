package com.ecomai.platform.aop;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.system.entity.SysAuditLog;
import com.ecomai.platform.system.mapper.SysAuditLogMapper;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Component;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;
import org.springframework.web.multipart.MultipartFile;

import java.util.concurrent.Executor;

/**
 * 操作日志切面：方法正常返回后，把日志提交到线程池异步落库，不拖慢主流程。
 * 登录/注册等未认证接口执行时取不到操作人，只记录 IP 与参数。
 */
@Slf4j
@Aspect
@Component
@RequiredArgsConstructor
public class OperationLogAspect {

    private final SysAuditLogMapper auditLogMapper;
    private final ObjectMapper objectMapper;
    @Qualifier("taskExecutor")
    private final Executor taskExecutor;

    @Around("@annotation(operationLog)")
    public Object around(ProceedingJoinPoint joinPoint, OperationLog operationLog) throws Throwable {
        Object result = joinPoint.proceed();
        try {
            SysAuditLog auditLog = buildLog(joinPoint, operationLog);
            taskExecutor.execute(() -> auditLogMapper.insert(auditLog));
        } catch (Exception e) {
            log.warn("操作日志记录失败：{}", e.getMessage());
        }
        return result;
    }

    private SysAuditLog buildLog(ProceedingJoinPoint joinPoint, OperationLog operationLog) {
        SysAuditLog auditLog = new SysAuditLog();
        LoginUser user = SecurityUtils.currentOrNull();
        if (user != null) {
            auditLog.setUserId(user.id());
            auditLog.setUsername(user.username());
        }
        auditLog.setModule(operationLog.module());
        auditLog.setAction(operationLog.value());
        auditLog.setDetail(toJson(joinPoint.getArgs()));
        auditLog.setIp(currentIp());
        return auditLog;
    }

    private String toJson(Object[] args) {
        try {
            Object[] printable = new Object[args.length];
            for (int i = 0; i < args.length; i++) {
                printable[i] = args[i] instanceof MultipartFile m
                        ? "[file] " + m.getOriginalFilename() : args[i];
            }
            String json = objectMapper.writeValueAsString(printable);
            return json.length() > 900 ? json.substring(0, 900) : json;
        } catch (Exception e) {
            return null;
        }
    }

    private String currentIp() {
        if (RequestContextHolder.getRequestAttributes() instanceof ServletRequestAttributes attrs) {
            HttpServletRequest request = attrs.getRequest();
            String forwarded = request.getHeader("X-Forwarded-For");
            return forwarded != null ? forwarded.split(",")[0].trim() : request.getRemoteAddr();
        }
        return null;
    }
}
