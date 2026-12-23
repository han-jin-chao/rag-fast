package com.ecomai.platform.mcp.registry.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** MCP 工具调用日志。表无 deleted/update_time，故不继承 BaseEntity。 */
@Data
@TableName("mcp_call_log")
public class McpCallLog {

    @TableId(type = IdType.AUTO)
    private Long id;

    private String serverName;
    private String toolName;
    private String arguments;
    /** 是否成功：0 否 / 1 是 */
    private Integer success;
    private Long latencyMs;
    private String errorMsg;
    private String caller;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;
}