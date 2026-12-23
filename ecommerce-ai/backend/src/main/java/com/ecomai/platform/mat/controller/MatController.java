package com.ecomai.platform.mat.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.kb.entity.MaterialAsset;
import com.ecomai.platform.mat.entity.MatGrant;
import com.ecomai.platform.mat.entity.MatTag;
import com.ecomai.platform.mat.service.MatService;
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

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** 素材管理增强：标签、打标签、授权、AI 生成、检索、概览统计。 */
@RestController
@RequestMapping("/api/mat")
@RequiredArgsConstructor
public class MatController {

    private final MatService matService;

    // ==================== 标签 ====================

    @OperationLog(value = "素材标签列表", module = "素材管理")
    @GetMapping("/tags")
    public Result<List<MatTag>> tags(@RequestParam(required = false) String tagType) {
        return Result.ok(matService.tagList(tagType));
    }

    @OperationLog(value = "新增素材标签", module = "素材管理")
    @PostMapping("/tags")
    public Result<MatTag> createTag(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(matService.createTag(req));
    }

    @OperationLog(value = "更新素材标签", module = "素材管理")
    @PutMapping("/tags/{id}")
    public Result<MatTag> updateTag(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(matService.updateTag(id, req));
    }

    @OperationLog(value = "删除素材标签", module = "素材管理")
    @DeleteMapping("/tags/{id}")
    public Result<Boolean> deleteTag(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        matService.deleteTag(id);
        return Result.ok(true);
    }

    // ==================== 资产打标签 ====================

    @OperationLog(value = "素材标签查询", module = "素材管理")
    @GetMapping("/assets/{id}/tags")
    public Result<List<MatTag>> assetTags(@PathVariable Long id) {
        return Result.ok(matService.getAssetTags(id));
    }

    @OperationLog(value = "设置素材标签", module = "素材管理")
    @PostMapping("/assets/{id}/tags")
    public Result<List<MatTag>> setAssetTags(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        List<Long> tagIds = new ArrayList<>();
        if (req.get("tagIds") instanceof List<?> list) {
            for (Object o : list) {
                if (o != null) {
                    tagIds.add(Long.parseLong(String.valueOf(o)));
                }
            }
        }
        return Result.ok(matService.setAssetTags(id, tagIds));
    }

    // ==================== 授权 ====================

    @OperationLog(value = "素材授权列表", module = "素材管理")
    @GetMapping("/grants")
    public Result<List<MatGrant>> grants(@RequestParam(required = false) Long assetId) {
        SecurityUtils.requireAdmin();
        return Result.ok(matService.grantList(assetId));
    }

    @OperationLog(value = "新增素材授权", module = "素材管理")
    @PostMapping("/grants")
    public Result<MatGrant> grant(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(matService.grant(req));
    }

    @OperationLog(value = "删除素材授权", module = "素材管理")
    @DeleteMapping("/grants/{id}")
    public Result<Boolean> removeGrant(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        matService.removeGrant(id);
        return Result.ok(true);
    }

    @OperationLog(value = "可见素材列表", module = "素材管理")
    @GetMapping("/assets/authorized")
    public Result<List<MaterialAsset>> authorized() {
        return Result.ok(matService.authorizedAssets());
    }

    // ==================== AI 生成 ====================

    @OperationLog(value = "AI 素材生成", module = "素材管理")
    @PostMapping("/generate")
    public Result<Map<String, Object>> generate(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(matService.generate(req));
    }

    // ==================== 检索 ====================

    @OperationLog(value = "素材检索", module = "素材管理")
    @PostMapping("/search")
    public Result<PageResult<MaterialAsset>> search(@RequestBody Map<String, Object> req) {
        return Result.ok(matService.search(req));
    }

    // ==================== 概览统计 ====================

    @OperationLog(value = "素材管理概览", module = "素材管理")
    @GetMapping("/overview")
    public Result<Map<String, Object>> overview() {
        return Result.ok(matService.overview());
    }
}