package com.ecomai.platform.mcp.registry.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.mcp.registry.entity.McpCallLog;
import com.ecomai.platform.mcp.registry.entity.McpRegistry;
import com.ecomai.platform.mcp.registry.mapper.McpCallLogMapper;
import com.ecomai.platform.mcp.registry.mapper.McpRegistryMapper;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

/** MCP 注册中心服务：注册 CRUD、调用日志、统计。 */
@Service
@RequiredArgsConstructor
public class McpRegistryService {

    private final McpRegistryMapper registryMapper;
    private final McpCallLogMapper callLogMapper;
    private final ObjectMapper objectMapper;
    private final com.ecomai.platform.service.AiClient aiClient;

    // ==================== 注册 ====================

    public List<McpRegistry> listRegistry(String keyword) {
        syncFromAi();
        return registryMapper.selectList(new LambdaQueryWrapper<McpRegistry>()
                .and(keyword != null && !keyword.isBlank(), w -> w
                        .like(McpRegistry::getServerName, keyword)
                        .or()
                        .like(McpRegistry::getDisplayName, keyword))
                .orderByDesc(McpRegistry::getId));
    }

    /**
     * 从 AI 服务（Python 进程内注册表）同步 MCP 服务清单。
     * 幂等：已存在的 serverName 只更新工具数与协议版本，不重复插入。
     */
    @Transactional
    public void syncFromAi() {
        try {
            Map<String, Object> data = aiClient.getJson("/api/mcp/registry");
            Object servers = data.get("servers");
            if (!(servers instanceof List<?> list)) {
                return;
            }
            for (Object item : list) {
                if (!(item instanceof Map<?, ?> map)) {
                    continue;
                }
                @SuppressWarnings("unchecked")
                Map<String, Object> server = (Map<String, Object>) map;
                String name = str(server.get("serverName"));
                if (name.isBlank()) {
                    continue;
                }
                McpRegistry exist = registryMapper.selectOne(
                        new LambdaQueryWrapper<McpRegistry>().eq(McpRegistry::getServerName, name), false);
                if (exist == null) {
                    McpRegistry entity = new McpRegistry();
                    entity.setServerName(name);
                    entity.setDisplayName(str(server.get("displayName")));
                    entity.setTransport(str(server.get("transport")));
                    entity.setEndpoint(str(server.get("endpoint")));
                    entity.setProtocolVersion(str(server.get("protocolVersion")));
                    entity.setAuthType(str(server.get("authType")));
                    entity.setToolCount(intVal(server.get("toolCount"), 0));
                    entity.setEnabled(1);
                    registryMapper.insert(entity);
                } else {
                    exist.setToolCount(intVal(server.get("toolCount"), exist.getToolCount()));
                    if (server.get("protocolVersion") != null) {
                        exist.setProtocolVersion(str(server.get("protocolVersion")));
                    }
                    registryMapper.updateById(exist);
                }
            }
        } catch (Exception e) {
            // AI 服务不可达时不影响本地注册数据展示
        }
    }

    public McpRegistry getRegistry(Long id) {
        McpRegistry registry = registryMapper.selectById(id);
        if (registry == null) {
            throw new BusinessException("MCP 注册不存在");
        }
        return registry;
    }

    @Transactional
    public McpRegistry createRegistry(Map<String, Object> req) {
        String serverName = str(req.get("serverName"));
        if (serverName.isBlank()) {
            throw new BusinessException("serverName 不能为空");
        }
        if (existsByServerName(serverName, null)) {
            throw new BusinessException("server_name 已存在：" + serverName);
        }
        McpRegistry registry = new McpRegistry();
        registry.setServerName(serverName);
        registry.setDisplayName(str(req.get("displayName")));
        registry.setTransport(defaultIfBlank(str(req.get("transport")), "stdio"));
        registry.setEndpoint(str(req.get("endpoint")));
        registry.setCommand(str(req.get("command")));
        registry.setArgsJson(toJson(req.get("argsJson")));
        registry.setProtocolVersion(str(req.get("protocolVersion")));
        registry.setAuthType(defaultIfBlank(str(req.get("authType")), "NONE"));
        registry.setAuthRef(str(req.get("authRef")));
        registry.setToolCount(intVal(req.get("toolCount"), 0));
        registry.setEnabled(intVal(req.get("enabled"), 1));
        registryMapper.insert(registry);
        return registry;
    }

    @Transactional
    public McpRegistry updateRegistry(Long id, Map<String, Object> req) {
        McpRegistry registry = getRegistry(id);
        if (req.containsKey("serverName")) {
            String serverName = str(req.get("serverName"));
            if (serverName.isBlank()) {
                throw new BusinessException("serverName 不能为空");
            }
            if (existsByServerName(serverName, id)) {
                throw new BusinessException("server_name 已存在：" + serverName);
            }
            registry.setServerName(serverName);
        }
        if (req.containsKey("displayName")) {
            registry.setDisplayName(str(req.get("displayName")));
        }
        if (req.containsKey("transport")) {
            registry.setTransport(defaultIfBlank(str(req.get("transport")), "stdio"));
        }
        if (req.containsKey("endpoint")) {
            registry.setEndpoint(str(req.get("endpoint")));
        }
        if (req.containsKey("command")) {
            registry.setCommand(str(req.get("command")));
        }
        if (req.containsKey("argsJson")) {
            registry.setArgsJson(toJson(req.get("argsJson")));
        }
        if (req.containsKey("protocolVersion")) {
            registry.setProtocolVersion(str(req.get("protocolVersion")));
        }
        if (req.containsKey("authType")) {
            registry.setAuthType(defaultIfBlank(str(req.get("authType")), "NONE"));
        }
        if (req.containsKey("authRef")) {
            registry.setAuthRef(str(req.get("authRef")));
        }
        if (req.containsKey("toolCount")) {
            registry.setToolCount(intVal(req.get("toolCount"), 0));
        }
        if (req.containsKey("enabled")) {
            registry.setEnabled(intVal(req.get("enabled"), 1));
        }
        registryMapper.updateById(registry);
        return registry;
    }

    @Transactional
    public void deleteRegistry(Long id) {
        if (registryMapper.selectById(id) == null) {
            throw new BusinessException("MCP 注册不存在");
        }
        registryMapper.deleteById(id);
    }

    private boolean existsByServerName(String serverName, Long excludeId) {
        Long count = registryMapper.selectCount(new LambdaQueryWrapper<McpRegistry>()
                .eq(McpRegistry::getServerName, serverName)
                .ne(excludeId != null, McpRegistry::getId, excludeId));
        return count != null && count > 0;
    }

    // ==================== 调用日志 ====================

    @Transactional
    public McpCallLog recordCall(Map<String, Object> req) {
        String serverName = str(req.get("serverName"));
        String toolName = str(req.get("toolName"));
        if (serverName.isBlank() || toolName.isBlank()) {
            throw new BusinessException("serverName 与 toolName 不能为空");
        }
        McpCallLog log = new McpCallLog();
        log.setServerName(serverName);
        log.setToolName(toolName);
        log.setArguments(toJson(req.get("arguments")));
        log.setSuccess(intVal(req.get("success"), 1));
        log.setLatencyMs(req.get("latencyMs") == null ? null : num(req.get("latencyMs")).longValue());
        log.setErrorMsg(str(req.get("errorMsg")));
        LoginUser user = SecurityUtils.currentOrNull();
        log.setCaller(user == null ? null : user.username());
        callLogMapper.insert(log);
        return log;
    }

    public PageResult<McpCallLog> listCalls(String serverName, int page, int size) {
        LambdaQueryWrapper<McpCallLog> wrapper = new LambdaQueryWrapper<McpCallLog>()
                .eq(serverName != null && !serverName.isBlank(), McpCallLog::getServerName, serverName)
                .orderByDesc(McpCallLog::getId);
        Page<McpCallLog> result = new Page<>(page, size);
        callLogMapper.selectPage(result, wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    // ==================== 统计 ====================

    /** 统计：注册数、调用总量/成功/失败、平均耗时、按 server 分组、按 tool Top10。 */
    public Map<String, Object> stats() {
        long registryCount = count(registryMapper.selectCount(null));
        List<McpCallLog> logs = callLogMapper.selectList(null);
        long total = logs.size();
        long success = logs.stream().filter(McpRegistryService::isSuccess).count();
        long fail = total - success;
        double avgLatency = logs.stream()
                .filter(l -> l.getLatencyMs() != null)
                .mapToLong(McpCallLog::getLatencyMs)
                .average()
                .orElse(0);

        Map<String, List<McpCallLog>> byServer = logs.stream()
                .collect(Collectors.groupingBy(McpCallLog::getServerName,
                        LinkedHashMap::new, Collectors.toList()));
        List<Map<String, Object>> serverStats = new ArrayList<>();
        for (Map.Entry<String, List<McpCallLog>> entry : byServer.entrySet()) {
            List<McpCallLog> list = entry.getValue();
            long ok = list.stream().filter(McpRegistryService::isSuccess).count();
            double avg = list.stream()
                    .filter(l -> l.getLatencyMs() != null)
                    .mapToLong(McpCallLog::getLatencyMs)
                    .average()
                    .orElse(0);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("serverName", entry.getKey());
            item.put("total", list.size());
            item.put("success", ok);
            item.put("fail", list.size() - ok);
            item.put("avgLatency", round(avg));
            serverStats.add(item);
        }
        serverStats.sort(Comparator.comparingLong(
                (Map<String, Object> m) -> ((Number) m.get("total")).longValue()).reversed());

        List<Map<String, Object>> topTools = logs.stream()
                .collect(Collectors.groupingBy(McpCallLog::getToolName, Collectors.counting()))
                .entrySet().stream()
                .sorted(Map.Entry.<String, Long>comparingByValue().reversed())
                .limit(10)
                .map(e -> {
                    Map<String, Object> item = new LinkedHashMap<>();
                    item.put("toolName", e.getKey());
                    item.put("total", e.getValue());
                    return item;
                })
                .toList();

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("registryCount", registryCount);
        result.put("totalCalls", total);
        result.put("successCount", success);
        result.put("failCount", fail);
        result.put("avgLatency", round(avgLatency));
        result.put("byServer", serverStats);
        result.put("topTools", topTools);
        return result;
    }

    // ==================== 工具 ====================

    private static boolean isSuccess(McpCallLog log) {
        return log.getSuccess() != null && log.getSuccess() == 1;
    }

    private static double round(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private static long count(Long c) {
        return c == null ? 0 : c;
    }

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }

    private static String defaultIfBlank(String value, String def) {
        return value == null || value.isBlank() ? def : value;
    }

    /** 数值解析：布尔 true/false 视为 1/0，无法解析（空串、非数字等）时回退默认值，避免抛 NumberFormatException。 */
    private static double numVal(Object o, double def) {
        if (o instanceof Boolean b) {
            return b ? 1d : 0d;
        }
        if (o == null) {
            return def;
        }
        String s = String.valueOf(o).trim();
        if (s.isEmpty()) {
            return def;
        }
        if ("true".equalsIgnoreCase(s)) {
            return 1d;
        }
        if ("false".equalsIgnoreCase(s)) {
            return 0d;
        }
        try {
            return Double.parseDouble(s);
        } catch (Exception e) {
            // 无法解析时回退默认值，避免 500
            return def;
        }
    }

    /** 兼容旧签名的数值解析，无法解析返回 0。 */
    private static Number num(Object o) {
        return numVal(o, 0d);
    }

    /** 整数解析：兼容布尔与字符串 true/false，失败回退默认值。 */
    private static int intVal(Object o, int def) {
        return (int) numVal(o, def);
    }

    private String toJson(Object o) {
        if (o == null) {
            return "";
        }
        if (o instanceof String s) {
            return s;
        }
        try {
            return objectMapper.writeValueAsString(o);
        } catch (Exception e) {
            return String.valueOf(o);
        }
    }
}