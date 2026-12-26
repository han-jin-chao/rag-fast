package com.meterkb.platform.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.Data;

import java.util.List;

/** 请求体 DTO 集合。参数校验注解在系统边界生效，非法请求直接返回 400。 */
public class Requests {

    private Requests() {
    }

    @Data
    public static class Login {
        @NotBlank(message = "用户名不能为空")
        public String username;

        @NotBlank(message = "密码不能为空")
        public String password;
    }

    @Data
    public static class Register {
        @NotBlank(message = "用户名不能为空")
        @Size(min = 3, max = 20, message = "用户名长度须为 3-20 位")
        public String username;

        @NotBlank(message = "密码不能为空")
        @Size(min = 6, max = 32, message = "密码长度须为 6-32 位")
        public String password;

        public String nickname;
    }

    @Data
    public static class ConversationCreate {
        public String title;

        @Pattern(regexp = "fast|deep|auto", message = "模式只能是 fast、deep 或 auto")
        public String mode;
    }

    @Data
    public static class ConversationUpdate {
        public String title;

        @Pattern(regexp = "fast|deep|auto", message = "模式只能是 fast、deep 或 auto")
        public String mode;
    }

    @Data
    public static class ChatSend {
        // 允许为空：后端在缺失时自动创建会话，故不加 @NotNull
        public Long conversationId;

        @NotBlank(message = "问题不能为空")
        public String question;

        @Pattern(regexp = "fast|deep|auto", message = "模式只能是 fast、deep 或 auto")
        public String mode;

        /** 评测模式：开启后自动记录本轮问答轨迹，供评测中心沉淀为用例 */
        public Boolean evalMode = false;

        /** 多 Agent 协作模式：开启后本轮问题交给「调度/检索/撰写/评审」多角色协作图处理 */
        public Boolean multi = false;
    }

    @Data
    public static class FileAudit {
        @NotNull(message = "审核结果不能为空")
        public Boolean approved;

        public String remark;
    }

    /** 知识库管理：按文件名删除向量 */
    @Data
    public static class KbVectorDelete {
        @NotBlank(message = "文件名不能为空")
        public String fileName;
    }

    @Data
    public static class UserStatus {
        @NotNull(message = "状态不能为空")
        public Integer status;
    }

    @Data
    public static class UserRole {
        @NotBlank(message = "角色不能为空")
        @Pattern(regexp = "USER|ADMIN|REVIEWER", message = "角色只能是 USER、ADMIN 或 REVIEWER")
        public String role;
    }

    @Data
    public static class UserDepartment {
        @Size(max = 50, message = "部门名称最长 50 字")
        public String department;
    }

    @Data
    public static class UserPassword {
        @NotBlank(message = "密码不能为空")
        @Size(min = 6, max = 32, message = "密码长度须为 6-32 位")
        public String password;
    }

    @Data
    public static class Search {
        @NotBlank(message = "查询内容不能为空")
        public String query;

        @Pattern(regexp = "fast|deep", message = "模式只能是 fast 或 deep")
        public String mode;

        /** 检索范围：content=按内容（默认），title=按标题 */
        @Pattern(regexp = "content|title", message = "检索范围只能是 content 或 title")
        public String scope;
    }

    /** 新增 / 编辑评测用例 */
    @Data
    public static class EvalCaseSave {
        @NotBlank(message = "问题不能为空")
        public String question;

        /** 业务分组，如 故障类/协议类/校准规范类 */
        public String groupName;

        /** 预期标准答案，用于 BLEU / ROUGE */
        public String expectedAnswer;

        /** 期望召回文档，多个用逗号分隔 */
        public String expectedDocs;

        /** true/false 是否参与评测，留空视为 true */
        public Boolean enabled;

        /** 来源：manual 人工创建 / chat 对话沉淀，留空视为 manual */
        public String source;

        /** 用例编码 */
        public String caseCode;

        /** 分类 */
        public String category;

        /** 优先级 */
        public String priority;

        /** 前置条件 */
        public String precondition;

        /** 验收标准 */
        public String acceptanceCriteria;

        /** 负责人 */
        public String owner;

        /** 标签 */
        public String tags;

        /** 难度 */
        public String difficulty;

        /** 测试类型 */
        public String testType;

        /** 版本 */
        public String version;

        /** 状态 */
        public String status;
    }

    /** 批量导入：一次提交多条用例 */
    @Data
    public static class EvalCaseImport {
        @NotNull(message = "cases 不能为空")
        public java.util.List<EvalCaseSave> cases;
    }

    /** 评测方案：保存一组可复用的评测参数 */
    @Data
    public static class EvalPlanSave {
        public Long id;

        @NotBlank(message = "方案名称不能为空")
        public String name;

        @Pattern(regexp = "fast|deep|auto", message = "模式只能是 fast、deep 或 auto")
        public String mode;

        /** 检索指标截止位，默认 5 */
        public Integer k;

        /** 限定分组，可空表示全部 */
        public String groupName;

        /** 通过率阈值（0-1） */
        public Double passThreshold;

        /** 指标权重 JSON */
        public String weightsJson;

        /** 方案绑定的用例 id 列表 */
        public List<Long> caseIds;
    }

    /** 把对话评测轨迹沉淀为评测用例 */
    @Data
    public static class PromoteChatCase {
        public Long traceId;

        /** 归属分组 */
        public String groupName;

        /** 可补充预期标准答案 */
        public String expectedAnswer;
    }

    /** 发起一次批量评测 */
    @Data
    public static class EvalRunCreate {
        public String name;

        @Pattern(regexp = "fast|deep|auto", message = "模式只能是 fast、deep 或 auto")
        public String mode;

        /** 检索指标截止位，默认 5 */
        public Integer k;

        /** 按分组筛选用例，可空表示全部 */
        public String group;

        /** 指定用例 id 列表，可空表示按分组/全部 */
        public List<Long> caseIds;

        /** 关联的评测方案，可空 */
        public Long planId;

        /** 方案名快照，便于批次列表展示 */
        public String planName;
    }

    /** 人工评测打分（resultId 由路径传入，后端回填，故不加 @NotNull） */
    @Data
    public static class ManualScore {
        public Long resultId;

        /** 1-5 分，留空表示清除评分 */
        public Integer score;

        /** 错误类型：幻觉/召回错误/上下文丢失/答案正确等 */
        public String errorType;

        public String comment;
    }

    /** Token 配额分配 / 调整（管理员） */
    @Data
    public static class TokenQuota {
        @NotBlank(message = "用户 id 不能为空")
        public String userId;

        /** 周期内可用 token 上限，0 表示不限 */
        @NotNull(message = "配额不能为空")
        public Integer quota;

        public String username;

        @Pattern(regexp = "day|month|total", message = "周期只能是 day、month 或 total")
        public String period;

        /** 1=启用配额限制，0=停用 */
        public Integer status;
    }
}
