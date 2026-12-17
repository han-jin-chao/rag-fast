package com.meterkb.platform.aop;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.entity.AuditLog;
import com.meterkb.platform.mapper.AuditLogMapper;
import com.meterkb.platform.security.LoginUser;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.stereotype.Component;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;

/**
 * 操作日志切面：方法正常返回后，把日志提交到线程池异步落库，不拖慢主流程。
 */
@Slf4j
@Aspect
@Component
public class OperationLogAspect {

    private final AuditLogMapper auditLogMapper;
    private final ObjectMapper objectMapper;
    private final ThreadPoolTaskExecutor taskExecutor;

    public OperationLogAspect(AuditLogMapper auditLogMapper, ObjectMapper objectMapper,
                              @Qualifier("taskExecutor") ThreadPoolTaskExecutor taskExecutor) {
        this.auditLogMapper = auditLogMapper;
        this.objectMapper = objectMapper;
        this.taskExecutor = taskExecutor;
    }

    @Around("@annotation(operationLog)")
    public Object around(ProceedingJoinPoint joinPoint, OperationLog operationLog) throws Throwable {
        Object result = joinPoint.proceed();
        try {
            // 请求上下文只在当前线程可见，提交任务前先取好
            AuditLog auditLog = buildLog(joinPoint, operationLog.value());
            taskExecutor.execute(() -> auditLogMapper.insert(auditLog));
        } catch (Exception e) {
            log.warn("操作日志记录失败：{}", e.getMessage());
        }
        return result;
    }

    private AuditLog buildLog(ProceedingJoinPoint joinPoint, String operation) {
        AuditLog auditLog = new AuditLog();
        try {
            LoginUser user = LoginUser.current();
            auditLog.setUserId(user.id());
            auditLog.setUsername(user.username());
        } catch (RuntimeException e) {
            // 登录/注册接口执行时尚未认证，没有操作人信息
        }
        auditLog.setOperation(operation);
        auditLog.setMethod(joinPoint.getSignature().toShortString());
        auditLog.setParams(toJson(joinPoint.getArgs()));
        auditLog.setIp(currentIp());
        return auditLog;
    }

    private String toJson(Object[] args) {
        try {
            // 文件流等参数不可序列化，统一只记录类型名
            Object[] printable = new Object[args.length];
            for (int i = 0; i < args.length; i++) {
                printable[i] = args[i] instanceof org.springframework.web.multipart.MultipartFile m
                    ? "[file] " + m.getOriginalFilename() : args[i];
            }
            String json = objectMapper.writeValueAsString(printable);
            return json.length() > 2000 ? json.substring(0, 2000) : json;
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
