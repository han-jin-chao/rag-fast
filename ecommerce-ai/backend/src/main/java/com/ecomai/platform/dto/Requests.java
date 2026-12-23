package com.ecomai.platform.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import lombok.Data;

import java.util.List;
import java.util.Map;

/** 请求体 DTO 集合。参数校验注解在系统边界生效，非法请求由全局异常处理返回 400。 */
public class Requests {

    private Requests() {
    }

    // ---------------- chat ----------------

    @Data
    public static class ChatStream {
        /** 允许为空：为空时后端自动创建会话 */
        public Long conversationId;

        @NotBlank(message = "问题不能为空")
        public String question;

        public String mode;

        public Boolean multi;

        /** AI 侧 thread_id，可空；为空时后端按用户 + 会话生成 */
        public String threadId;
    }

    @Data
    public static class ConversationCreate {
        public String title;
        public String mode;
        public Boolean multi;
    }

    @Data
    public static class ConversationUpdate {
        public String title;
        public String mode;
    }

    // ---------------- kb ----------------

    @Data
    public static class FileAudit {
        @NotNull(message = "审核结果不能为空")
        public Boolean approved;
        public String remark;
    }

    @Data
    public static class KbVectorDelete {
        @NotBlank(message = "文件名不能为空")
        public String fileName;
    }

    // ---------------- catalog ----------------

    @Data
    public static class CatalogProduct {
        @NotBlank(message = "型号不能为空")
        public String model;
    }

    @Data
    public static class CatalogMaterial {
        public String keyword;
    }

    // ---------------- agent ----------------

    @Data
    public static class AgentRun {
        @NotBlank(message = "任务不能为空")
        public String task;

        public String mode;

        public String threadId;
    }

    // ---------------- eval ----------------

    @Data
    public static class EvalCaseSave {
        @NotBlank(message = "问题不能为空")
        public String question;
        public String groupName;
        public String expected;
        public String expectDocs;
        public Boolean enabled;
        public String source;
    }

    @Data
    public static class EvalRunCreate {
        public String name;
        public String mode;
        public Long planId;
        public String group;
        public List<Long> caseIds;
    }

    @Data
    public static class EvalPlanSave {
        public Long id;

        @NotBlank(message = "方案名称不能为空")
        public String name;

        public String mode;
        public Integer topK;
        public Boolean enabled;
    }

    @Data
    public static class ManualScore {
        /** 0-100，留空表示清除评分 */
        public Integer score;
        public String comment;
    }

    @Data
    public static class PromoteCase {
        @NotNull(message = "消息 id 不能为空")
        public Long messageId;
        public String groupName;
        public String expected;
    }

    // ---------------- token ----------------

    @Data
    public static class TokenUsageRecord {
        public String scene;
        public String mode;
        public String model;
        public Long inputTokens;
        public Long outputTokens;
        public Long latencyMs;
        public Integer cacheHit;
    }

    @Data
    public static class QuotaAssign {
        @NotNull(message = "用户 id 不能为空")
        public Long userId;

        @NotNull(message = "配额不能为空")
        public Long quota;
    }

    // ---------------- system ----------------

    @Data
    public static class UserStatus {
        @NotNull(message = "状态不能为空")
        public Integer status;
    }

    @Data
    public static class UserRole {
        @NotBlank(message = "角色不能为空")
        public String role;
    }

    @Data
    public static class UserDepartment {
        public String department;
    }

    @Data
    public static class UserPassword {
        @NotBlank(message = "密码不能为空")
        public String password;
    }

    // ---------------- mcp ----------------

    @Data
    public static class McpCall {
        @NotBlank(message = "工具名不能为空")
        public String name;
        public Map<String, Object> args;
    }
}
