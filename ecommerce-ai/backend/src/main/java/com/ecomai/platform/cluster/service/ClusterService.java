package com.ecomai.platform.cluster.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.cluster.entity.ClusterCallLog;
import com.ecomai.platform.cluster.entity.ClusterNode;
import com.ecomai.platform.cluster.entity.ClusterRoute;
import com.ecomai.platform.cluster.mapper.ClusterCallLogMapper;
import com.ecomai.platform.cluster.mapper.ClusterNodeMapper;
import com.ecomai.platform.cluster.mapper.ClusterRouteMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.atomic.AtomicInteger;

/** Agent 集群服务：节点注册、心跳、路由规则、按策略派发、集群统计。 */
@Service
@RequiredArgsConstructor
public class ClusterService extends ServiceImpl<ClusterNodeMapper, ClusterNode> {

    /** 心跳超时（秒）：超过视为 DOWN */
    private static final long HEARTBEAT_TIMEOUT_SECONDS = 120;
    /** 近 1 小时调用统计窗口 */
    private static final int CALL_WINDOW_HOURS = 1;

    private final ClusterRouteMapper routeMapper;
    private final ClusterCallLogMapper callLogMapper;
    /** 轮询游标：routeKey -> 当前下标 */
    private final Map<String, AtomicInteger> roundRobinCursor = new ConcurrentHashMap<>();

    // ==================== 节点 ====================

    public PageResult<ClusterNode> nodePage(String keyword, String agentRole, int page, int size) {
        LambdaQueryWrapper<ClusterNode> wrapper = new LambdaQueryWrapper<ClusterNode>()
                .and(keyword != null && !keyword.isBlank(),
                        w -> w.like(ClusterNode::getNodeCode, keyword)
                                .or().like(ClusterNode::getNodeName, keyword))
                .eq(agentRole != null && !agentRole.isBlank(), ClusterNode::getAgentRole, agentRole)
                .orderByAsc(ClusterNode::getNodeCode);
        Page<ClusterNode> result = page(new Page<>(page, size), wrapper);
        result.getRecords().forEach(this::markHeartbeatState);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public List<ClusterNode> nodeList(String agentRole) {
        List<ClusterNode> list = list(new LambdaQueryWrapper<ClusterNode>()
                .eq(agentRole != null && !agentRole.isBlank(), ClusterNode::getAgentRole, agentRole)
                .orderByAsc(ClusterNode::getNodeCode));
        list.forEach(this::markHeartbeatState);
        return list;
    }

    public ClusterNode createNode(Map<String, Object> req) {
        String code = str(req.get("nodeCode"));
        if (code == null || code.isBlank()) {
            throw new BusinessException("节点编码不能为空");
        }
        if (getOne(new LambdaQueryWrapper<ClusterNode>().eq(ClusterNode::getNodeCode, code)) != null) {
            throw new BusinessException("节点编码已存在：" + code);
        }
        ClusterNode node = new ClusterNode();
        node.setNodeCode(code);
        node.setNodeName(str(req.getOrDefault("nodeName", code)));
        node.setAgentRole(str(req.get("agentRole")));
        node.setEndpoint(str(req.get("endpoint")));
        node.setVersion(str(req.getOrDefault("version", "1.0.0")));
        node.setWeight(intVal(req.get("weight"), 100));
        node.setStatus("UP");
        node.setLastHeartbeat(LocalDateTime.now());
        node.setToolNames(str(req.get("toolNames")));
        node.setTags(str(req.get("tags")));
        save(node);
        return node;
    }

    public ClusterNode updateNode(Long id, Map<String, Object> req) {
        ClusterNode node = getById(id);
        if (node == null) {
            throw new BusinessException("节点不存在");
        }
        if (req.containsKey("nodeName")) {
            node.setNodeName(str(req.get("nodeName")));
        }
        if (req.containsKey("agentRole")) {
            node.setAgentRole(str(req.get("agentRole")));
        }
        if (req.containsKey("endpoint")) {
            node.setEndpoint(str(req.get("endpoint")));
        }
        if (req.containsKey("version")) {
            node.setVersion(str(req.get("version")));
        }
        if (req.containsKey("weight")) {
            node.setWeight(intVal(req.get("weight"), 100));
        }
        if (req.containsKey("status")) {
            node.setStatus(str(req.get("status")));
        }
        if (req.containsKey("toolNames")) {
            node.setToolNames(str(req.get("toolNames")));
        }
        if (req.containsKey("tags")) {
            node.setTags(str(req.get("tags")));
        }
        updateById(node);
        return node;
    }

    /** 心跳：更新存活时间、状态、版本与工具清单。 */
    public ClusterNode heartbeat(String nodeCode, Map<String, Object> req) {
        ClusterNode node = getOne(new LambdaQueryWrapper<ClusterNode>()
                .eq(ClusterNode::getNodeCode, nodeCode));
        if (node == null) {
            throw new BusinessException("节点未注册：" + nodeCode);
        }
        node.setLastHeartbeat(LocalDateTime.now());
        node.setStatus("UP");
        if (req.containsKey("version")) {
            node.setVersion(str(req.get("version")));
        }
        if (req.containsKey("endpoint")) {
            node.setEndpoint(str(req.get("endpoint")));
        }
        if (req.containsKey("toolNames")) {
            node.setToolNames(str(req.get("toolNames")));
        }
        updateById(node);
        return node;
    }

    /** 列表展示时按心跳时间标记存活状态，不落库。 */
    private void markHeartbeatState(ClusterNode node) {
        if (node.getLastHeartbeat() == null) {
            node.setStatus("DOWN");
            return;
        }
        boolean stale = node.getLastHeartbeat()
                .plusSeconds(HEARTBEAT_TIMEOUT_SECONDS)
                .isBefore(LocalDateTime.now());
        if (stale && "UP".equals(node.getStatus())) {
            node.setStatus("DOWN");
        }
    }

    // ==================== 路由 ====================

    public List<ClusterRoute> routeList() {
        return routeMapper.selectList(new LambdaQueryWrapper<ClusterRoute>().orderByAsc(ClusterRoute::getRouteKey));
    }

    public ClusterRoute createRoute(Map<String, Object> req) {
        String key = str(req.get("routeKey"));
        if (key == null || key.isBlank()) {
            throw new BusinessException("路由标识不能为空");
        }
        if (routeMapper.selectOne(new LambdaQueryWrapper<ClusterRoute>()
                .eq(ClusterRoute::getRouteKey, key)) != null) {
            throw new BusinessException("路由标识已存在：" + key);
        }
        ClusterRoute route = new ClusterRoute();
        route.setRouteKey(key);
        route.setStrategy(normalizeStrategy(str(req.get("strategy"))));
        route.setEnableFallback(intVal(req.get("enableFallback"), 1));
        route.setFallbackRole(str(req.get("fallbackRole")));
        route.setEnabled(intVal(req.get("enabled"), 1));
        routeMapper.insert(route);
        return route;
    }

    public ClusterRoute updateRoute(Long id, Map<String, Object> req) {
        ClusterRoute route = routeMapper.selectById(id);
        if (route == null) {
            throw new BusinessException("路由规则不存在");
        }
        if (req.containsKey("strategy")) {
            route.setStrategy(normalizeStrategy(str(req.get("strategy"))));
        }
        if (req.containsKey("enableFallback")) {
            route.setEnableFallback(intVal(req.get("enableFallback"), 1));
        }
        if (req.containsKey("fallbackRole")) {
            route.setFallbackRole(str(req.get("fallbackRole")));
        }
        if (req.containsKey("enabled")) {
            route.setEnabled(intVal(req.get("enabled"), 1));
        }
        routeMapper.updateById(route);
        return route;
    }

    public void deleteRoute(Long id) {
        if (routeMapper.selectById(id) == null) {
            throw new BusinessException("路由规则不存在");
        }
        routeMapper.deleteById(id);
    }

    // ==================== 派发 ====================

    /** 按路由规则选择节点并记录调用日志。 */
    public Map<String, Object> dispatch(Map<String, Object> req) {
        String routeKey = str(req.get("routeKey"));
        if (routeKey == null || routeKey.isBlank()) {
            throw new BusinessException("路由标识不能为空");
        }
        String task = str(req.get("task"));
        ClusterRoute route = routeMapper.selectOne(new LambdaQueryWrapper<ClusterRoute>()
                .eq(ClusterRoute::getRouteKey, routeKey)
                .eq(ClusterRoute::getEnabled, 1));
        if (route == null) {
            throw new BusinessException("路由规则不存在或未启用：" + routeKey);
        }

        List<ClusterNode> candidates = nodeList(route.getFallbackRole());
        if (candidates.isEmpty()) {
            candidates = nodeList(null);
        }
        List<ClusterNode> up = candidates.stream()
                .filter(n -> "UP".equals(n.getStatus()))
                .toList();
        if (up.isEmpty()) {
            throw new BusinessException("无可用节点，路由：" + routeKey);
        }

        ClusterNode chosen = pick(up, route.getStrategy());
        ClusterCallLog log = new ClusterCallLog();
        log.setRouteKey(routeKey);
        log.setTask(task == null ? "" : task.length() > 2000 ? task.substring(0, 2000) : task);
        log.setNodeCode(chosen.getNodeCode());
        log.setAgentRole(chosen.getAgentRole());
        log.setStrategy(route.getStrategy());
        log.setSuccess(1);
        callLogMapper.insert(log);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("nodeCode", chosen.getNodeCode());
        result.put("nodeName", chosen.getNodeName());
        result.put("endpoint", chosen.getEndpoint());
        result.put("agentRole", chosen.getAgentRole());
        result.put("strategy", route.getStrategy());
        return result;
    }

    private ClusterNode pick(List<ClusterNode> up, String strategy) {
        return switch (strategy) {
            case "WEIGHTED_RANDOM" -> weightedRandom(up);
            case "LEAST_USED" -> leastUsed(up);
            default -> roundRobin(up, "default");
        };
    }

    private ClusterNode roundRobin(List<ClusterNode> up, String key) {
        AtomicInteger cursor = roundRobinCursor.computeIfAbsent(key, k -> new AtomicInteger(0));
        int idx = Math.floorMod(cursor.getAndIncrement(), up.size());
        return up.get(idx);
    }

    private ClusterNode weightedRandom(List<ClusterNode> up) {
        int total = up.stream().mapToInt(n -> n.getWeight() == null || n.getWeight() <= 0 ? 1 : n.getWeight()).sum();
        int point = ThreadLocalRandom.current().nextInt(total);
        for (ClusterNode node : up) {
            int w = node.getWeight() == null || node.getWeight() <= 0 ? 1 : node.getWeight();
            point -= w;
            if (point < 0) {
                return node;
            }
        }
        return up.get(up.size() - 1);
    }

    private ClusterNode leastUsed(List<ClusterNode> up) {
        LocalDateTime since = LocalDateTime.now().minusHours(CALL_WINDOW_HOURS);
        Map<String, Long> usage = new LinkedHashMap<>();
        for (ClusterNode node : up) {
            Long count = callLogMapper.selectCount(new LambdaQueryWrapper<ClusterCallLog>()
                    .eq(ClusterCallLog::getNodeCode, node.getNodeCode())
                    .ge(ClusterCallLog::getCreateTime, since));
            usage.put(node.getNodeCode(), count == null ? 0L : count);
        }
        return up.stream()
                .min(Comparator.comparingLong(n -> usage.getOrDefault(n.getNodeCode(), 0L)))
                .orElse(up.get(0));
    }

    // ==================== 统计 ====================

    public Map<String, Object> stats() {
        long total = count();
        long up = count(new LambdaQueryWrapper<ClusterNode>().eq(ClusterNode::getStatus, "UP"));
        long down = Math.max(0, total - up);

        Map<String, Long> byRole = new LinkedHashMap<>();
        for (ClusterNode node : list()) {
            String role = node.getAgentRole() == null || node.getAgentRole().isBlank()
                    ? "UNASSIGNED" : node.getAgentRole();
            byRole.merge(role, 1L, Long::sum);
        }

        LocalDateTime since = LocalDateTime.now().minusHours(CALL_WINDOW_HOURS);
        long calls = callLogMapper.selectCount(new LambdaQueryWrapper<ClusterCallLog>()
                .ge(ClusterCallLog::getCreateTime, since));
        long success = callLogMapper.selectCount(new LambdaQueryWrapper<ClusterCallLog>()
                .ge(ClusterCallLog::getCreateTime, since)
                .eq(ClusterCallLog::getSuccess, 1));

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("nodeTotal", total);
        result.put("nodeUp", up);
        result.put("nodeDown", down);
        result.put("byRole", byRole);
        result.put("callsLastHour", calls);
        result.put("successRate", calls == 0 ? 0D : Math.round(success * 10000.0 / calls) / 100.0);
        result.put("routeTotal", routeMapper.selectCount(null));
        return result;
    }

    // ==================== 工具 ====================

    private static String normalizeStrategy(String raw) {
        if (raw == null || raw.isBlank()) {
            return "ROUND_ROBIN";
        }
        String s = raw.trim().toUpperCase();
        return switch (s) {
            case "WEIGHTED_RANDOM", "LEAST_USED" -> s;
            default -> "ROUND_ROBIN";
        };
    }

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }

    private static int intVal(Object o, int def) {
        if (o == null) {
            return def;
        }
        try {
            return Integer.parseInt(String.valueOf(o));
        } catch (NumberFormatException e) {
            return def;
        }
    }
}