package com.ecomai.platform.ops.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.ecomai.platform.agent.entity.AgentRun;
import com.ecomai.platform.agent.mapper.AgentRunMapper;
import com.ecomai.platform.chat.entity.ChatConversation;
import com.ecomai.platform.chat.mapper.ChatConversationMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.kb.entity.KbFile;
import com.ecomai.platform.kb.mapper.KbFileMapper;
import com.ecomai.platform.service.AiClient;
import com.ecomai.platform.system.entity.SysUser;
import com.ecomai.platform.system.mapper.SysUserMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Map;

/** 运维聚合：AI 服务健康 / MCP / 入库进度 / 图结构 + 本地库计数。 */
@Service
@RequiredArgsConstructor
public class OpsService {

    private final AiClient aiClient;
    private final SysUserMapper userMapper;
    private final ChatConversationMapper conversationMapper;
    private final KbFileMapper kbFileMapper;
    private final AgentRunMapper agentRunMapper;

    public Map<String, Object> health() {
        return aiClient.getJson("/api/health");
    }

    public Map<String, Object> ingestProgress() {
        return aiClient.getJson("/api/ingest/status");
    }

    public Map<String, Object> overview() {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("health", safeAi(() -> aiClient.getJson("/api/health")));
        data.put("mcp", safeAi(() -> aiClient.getJson("/api/mcp/status")));
        data.put("ingest", safeAi(() -> aiClient.getJson("/api/ingest/status")));
        data.put("graph", safeAi(() -> aiClient.getJson("/api/graph")));
        data.put("local", localCounts());
        return data;
    }

    private Map<String, Object> localCounts() {
        Map<String, Object> local = new LinkedHashMap<>();
        local.put("users", userMapper.selectCount(new LambdaQueryWrapper<SysUser>()));
        local.put("conversations", conversationMapper.selectCount(
                new LambdaQueryWrapper<ChatConversation>()));
        local.put("files", kbFileMapper.selectCount(new LambdaQueryWrapper<KbFile>()));
        local.put("pendingFiles", kbFileMapper.selectCount(new LambdaQueryWrapper<KbFile>()
                .eq(KbFile::getStatus, "PENDING")));
        local.put("agentRuns", agentRunMapper.selectCount(new LambdaQueryWrapper<AgentRun>()));
        return local;
    }

    private Map<String, Object> safeAi(java.util.function.Supplier<Map<String, Object>> call) {
        try {
            return call.get();
        } catch (BusinessException e) {
            Map<String, Object> error = new LinkedHashMap<>();
            error.put("ok", false);
            error.put("message", e.getMessage());
            return error;
        }
    }
}
