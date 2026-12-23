package com.ecomai.platform.mcp.registry.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** MCP 注册中心：已接入的 MCP Server 注册表。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("mcp_registry")
public class McpRegistry extends BaseEntity {

    private String serverName;
    private String displayName;
    /** stdio / sse / http */
    private String transport;
    private String endpoint;
    private String command;
    private String argsJson;
    private String protocolVersion;
    /** NONE / TOKEN / BASIC */
    private String authType;
    private String authRef;
    private Integer toolCount;
    /** 是否启用：0 否 / 1 是 */
    private Integer enabled;
}