package com.ecomai.platform.kb.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.kb.entity.MaterialAsset;
import com.ecomai.platform.kb.mapper.MaterialAssetMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Collection;
import java.util.List;
import java.util.Map;

/** 材料资产服务：本地资料库维护（表无 user_id，为共享数据）。 */
@Service
@RequiredArgsConstructor
public class MaterialAssetService extends ServiceImpl<MaterialAssetMapper, MaterialAsset> {

    public PageResult<MaterialAsset> page(String keyword, String category, int page, int size) {
        return page(keyword, category, page, size, null);
    }

    /** 带授权过滤的分页：assetIds 为 null 表示不过滤（管理员），否则只返回该集合内的素材。 */
    public PageResult<MaterialAsset> page(String keyword, String category, int page, int size,
                                          Collection<Long> assetIds) {
        if (assetIds != null && assetIds.isEmpty()) {
            return PageResult.of(List.of(), 0);
        }
        LambdaQueryWrapper<MaterialAsset> wrapper = new LambdaQueryWrapper<MaterialAsset>()
                .like(keyword != null && !keyword.isBlank(), MaterialAsset::getTitle, keyword)
                .eq(category != null && !category.isBlank(), MaterialAsset::getCategory, category)
                .in(assetIds != null, MaterialAsset::getId, assetIds)
                .orderByDesc(MaterialAsset::getId);
        Page<MaterialAsset> result = page(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public List<String> categories() {
        return list(new LambdaQueryWrapper<MaterialAsset>()
                        .select(MaterialAsset::getCategory)
                        .isNotNull(MaterialAsset::getCategory))
                .stream().map(MaterialAsset::getCategory).distinct().sorted().toList();
    }

    public MaterialAsset create(Map<String, Object> req) {
        MaterialAsset asset = new MaterialAsset();
        asset.setTitle(str(req.get("title")));
        asset.setCategory(str(req.get("category")));
        asset.setContent(str(req.get("content")));
        asset.setSourceFile(str(req.get("sourceFile")));
        asset.setStatus("ACTIVE");
        if (asset.getTitle().isBlank()) {
            throw new BusinessException("标题不能为空");
        }
        save(asset);
        return asset;
    }

    public MaterialAsset update(Long id, Map<String, Object> req) {
        MaterialAsset asset = getById(id);
        if (asset == null) {
            throw new BusinessException("材料不存在");
        }
        if (req.containsKey("title")) {
            asset.setTitle(str(req.get("title")));
        }
        if (req.containsKey("category")) {
            asset.setCategory(str(req.get("category")));
        }
        if (req.containsKey("content")) {
            asset.setContent(str(req.get("content")));
        }
        if (req.containsKey("sourceFile")) {
            asset.setSourceFile(str(req.get("sourceFile")));
        }
        if (req.containsKey("status")) {
            asset.setStatus(str(req.get("status")));
        }
        updateById(asset);
        return asset;
    }

    @Transactional
    public void delete(Long id) {
        if (getById(id) == null) {
            throw new BusinessException("材料不存在");
        }
        removeById(id);
    }

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }
}
