package com.ecomai.platform.cluster.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.cluster.entity.ClusterNode;
import com.ecomai.platform.cluster.entity.ClusterRoute;
import com.ecomai.platform.cluster.service.ClusterService;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** Agent 集群：节点注册与心跳、路由规则、按策略派发、集群统计。 */
@RestController
@RequestMapping("/api/cluster")
@RequiredArgsConstructor
public class ClusterController {

    private final ClusterService clusterService;

    // ==================== 节点 ====================

    @OperationLog(value = "集群节点列表", module = "Agent集群")
    @GetMapping("/nodes")
    public Result<PageResult<ClusterNode>> nodes(@RequestParam(required = false) String keyword,
                                                 @RequestParam(required = false) String agentRole,
                                                 @RequestParam(defaultValue = "1") int page,
                                                 @RequestParam(defaultValue = "10") int size) {
        return Result.ok(clusterService.nodePage(keyword, agentRole, page, size));
    }

    @OperationLog(value = "注册集群节点", module = "Agent集群")
    @PostMapping("/nodes")
    public Result<ClusterNode> createNode(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(clusterService.createNode(req));
    }

    @OperationLog(value = "更新集群节点", module = "Agent集群")
    @PutMapping("/nodes/{id}")
    public Result<ClusterNode> updateNode(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(clusterService.updateNode(id, req));
    }

    @OperationLog(value = "下线集群节点", module = "Agent集群")
    @DeleteMapping("/nodes/{id}")
    public Result<Boolean> deleteNode(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        return Result.ok(clusterService.removeById(id));
    }

    @OperationLog(value = "集群节点心跳", module = "Agent集群")
    @PostMapping("/nodes/{nodeCode}/heartbeat")
    public Result<ClusterNode> heartbeat(@PathVariable String nodeCode,
                                         @RequestBody(required = false) Map<String, Object> req) {
        return Result.ok(clusterService.heartbeat(nodeCode, req == null ? Map.of() : req));
    }

    // ==================== 路由 ====================

    @OperationLog(value = "集群路由列表", module = "Agent集群")
    @GetMapping("/routes")
    public Result<List<ClusterRoute>> routes() {
        return Result.ok(clusterService.routeList());
    }

    @OperationLog(value = "新增集群路由", module = "Agent集群")
    @PostMapping("/routes")
    public Result<ClusterRoute> createRoute(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(clusterService.createRoute(req));
    }

    @OperationLog(value = "更新集群路由", module = "Agent集群")
    @PutMapping("/routes/{id}")
    public Result<ClusterRoute> updateRoute(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(clusterService.updateRoute(id, req));
    }

    @OperationLog(value = "删除集群路由", module = "Agent集群")
    @DeleteMapping("/routes/{id}")
    public Result<Boolean> deleteRoute(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        clusterService.deleteRoute(id);
        return Result.ok(true);
    }

    // ==================== 派发与统计 ====================

    @OperationLog(value = "集群任务派发", module = "Agent集群")
    @PostMapping("/dispatch")
    public Result<Map<String, Object>> dispatch(@RequestBody Map<String, Object> req) {
        return Result.ok(clusterService.dispatch(req));
    }

    @OperationLog(value = "集群统计", module = "Agent集群")
    @GetMapping("/stats")
    public Result<Map<String, Object>> stats() {
        return Result.ok(clusterService.stats());
    }
}