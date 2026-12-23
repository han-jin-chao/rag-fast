package com.ecomai.platform.system.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.ecomai.platform.agent.mapper.AgentRunMapper;
import com.ecomai.platform.chat.mapper.ChatConversationMapper;
import com.ecomai.platform.chat.mapper.ChatMessageMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.kb.entity.KbFile;
import com.ecomai.platform.kb.mapper.KbFileMapper;
import com.ecomai.platform.service.AiClient;
import com.ecomai.platform.system.entity.SysUser;
import com.ecomai.platform.system.mapper.SysUserMapper;
import com.ecomai.platform.token.entity.TokenUsage;
import com.ecomai.platform.token.mapper.TokenUsageMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 平台统计：用户 / 会话 / 文件 / 向量 / Agent 运行 / 今日 Token / 待审核。 */
@Service
@RequiredArgsConstructor
public class StatsService {

    private final SysUserMapper userMapper;
    private final ChatConversationMapper conversationMapper;
    private final ChatMessageMapper messageMapper;
    private final KbFileMapper kbFileMapper;
    private final AgentRunMapper agentRunMapper;
    private final TokenUsageMapper tokenUsageMapper;
    private final AiClient aiClient;

    public Map<String, Object> stats() {
        long userCount = userMapper.selectCount(new LambdaQueryWrapper<SysUser>());
        long conversationCount = conversationMapper.selectCount(
                new LambdaQueryWrapper<com.ecomai.platform.chat.entity.ChatConversation>());
        long messageCount = messageMapper.selectCount(
                new LambdaQueryWrapper<com.ecomai.platform.chat.entity.ChatMessage>());
        long fileCount = kbFileMapper.selectCount(new LambdaQueryWrapper<KbFile>());
        long pendingCount = kbFileMapper.selectCount(new LambdaQueryWrapper<KbFile>()
                .eq(KbFile::getStatus, "PENDING"));
        long agentRunCount = agentRunMapper.selectCount(
                new LambdaQueryWrapper<com.ecomai.platform.agent.entity.AgentRun>());
        long todayToken = todayToken();

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("userCount", userCount);
        data.put("conversationCount", conversationCount);
        data.put("messageCount", messageCount);
        data.put("fileCount", fileCount);
        data.put("agentRunCount", agentRunCount);
        data.put("todayToken", todayToken);
        data.put("pendingCount", pendingCount);
        data.put("vectorCount", vectorCount());
        return data;
    }

    /** 向量数：优先取 AI 侧统计，失败则按已入库文件数兜底。 */
    private long vectorCount() {
        try {
            Map<String, Object> vectors = aiClient.getJson("/api/kb/vectors");
            Object count = vectors.get("count");
            if (count instanceof Number n) {
                return n.longValue();
            }
            Object items = vectors.get("items");
            if (items instanceof List<?> list) {
                return list.size();
            }
            return 0;
        } catch (BusinessException e) {
            return kbFileMapper.selectCount(new LambdaQueryWrapper<KbFile>()
                    .eq(KbFile::getStatus, "INGESTED"));
        }
    }

    private long todayToken() {
        LocalDateTime start = LocalDate.now().atStartOfDay();
        List<TokenUsage> rows = tokenUsageMapper.selectList(new LambdaQueryWrapper<TokenUsage>()
                .ge(TokenUsage::getCreateTime, start));
        return rows.stream()
                .mapToLong(u -> (u.getInputTokens() == null ? 0 : u.getInputTokens())
                        + (u.getOutputTokens() == null ? 0 : u.getOutputTokens()))
                .sum();
    }
}
