package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 评测用例：问题 + 预期答案 + 期望召回文档，按业务分组管理。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eval_case")
public class EvalCase extends BaseEntity {

    /** 业务分组：故障类 / 协议类 / 校准规范类 ... */
    private String groupName;
    private String question;
    /** 预期标准答案，用于 BLEU / ROUGE 文本相似度 */
    private String expectedAnswer;
    /** 期望召回文档（逗号分隔），用于 Recall@k / MRR */
    private String expectedDocs;
    /** 1 参与评测 / 0 停用 */
    private Integer enabled;
    /** 来源：manual 人工创建 / chat 对话评测轨迹沉淀 */
    private String source;
}
