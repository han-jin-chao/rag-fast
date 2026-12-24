package com.ecomai.platform.kb.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.kb.entity.MaterialAsset;
import com.ecomai.platform.kb.service.MaterialAssetService;
import com.ecomai.platform.mat.service.MatService;
import com.ecomai.platform.security.LoginUser;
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
import java.util.Set;

/** 材料资产：本地资料库维护（新增/修改/删除仅管理员）。 */
@RestController
@RequestMapping("/api/material-assets")
@RequiredArgsConstructor
public class MaterialAssetController {

    private final MaterialAssetService materialAssetService;
    private final MatService matService;

    @OperationLog(value = "材料资产列表", module = "知识库")
    @GetMapping
    public Result<PageResult<MaterialAsset>> list(@RequestParam(required = false) String keyword,
                                            @RequestParam(required = false) String category,
                                            @RequestParam(defaultValue = "1") int page,
                                            @RequestParam(defaultValue = "10") int size) {
        LoginUser user = SecurityUtils.current();
        // 管理员可看全部；普通用户只返回本人/本部门/全员且未过期的授权素材
        Set<Long> visible = user.isAdmin() ? null : matService.authorizedAssetIds(user);
        return Result.ok(materialAssetService.page(keyword, category, page, size, visible));
    }

    @OperationLog(value = "材料分类", module = "知识库")
    @GetMapping("/categories")
    public Result<List<String>> categories() {
        return Result.ok(materialAssetService.categories());
    }

    @OperationLog(value = "新增材料", module = "知识库")
    @PostMapping
    public Result<MaterialAsset> create(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(materialAssetService.create(req));
    }

    @OperationLog(value = "更新材料", module = "知识库")
    @PutMapping("/{id}")
    public Result<MaterialAsset> update(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(materialAssetService.update(id, req));
    }

    @OperationLog(value = "删除材料", module = "知识库")
    @DeleteMapping("/{id}")
    public Result<Boolean> delete(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        materialAssetService.delete(id);
        return Result.ok(true);
    }
}
