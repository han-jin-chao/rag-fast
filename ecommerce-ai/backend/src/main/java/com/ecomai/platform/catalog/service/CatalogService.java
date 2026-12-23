package com.ecomai.platform.catalog.service;

import com.ecomai.platform.catalog.entity.ProductSyncLog;
import com.ecomai.platform.catalog.mapper.ProductSyncLogMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.service.AiClient;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.Map;

/** 商品目录服务：代理 AI 目录服务，并把每次调用结果写入 product_sync_log。 */
@Service
@RequiredArgsConstructor
public class CatalogService {

    private final AiClient aiClient;
    private final ProductSyncLogMapper syncLogMapper;
    private final ObjectMapper objectMapper;

    public Map<String, Object> product(Requests.CatalogProduct req) {
        Map<String, Object> result;
        try {
            result = aiClient.postJson("/api/catalog/product", Map.of("model", req.getModel()));
        } catch (BusinessException e) {
            throw new BusinessException("商品同步失败：" + e.getMessage());
        }
        log(req.getModel(), "PRODUCT", result, "AI");
        return result;
    }

    public Map<String, Object> materials(Requests.CatalogMaterial req) {
        String keyword = req.getKeyword();
        Map<String, Object> result;
        try {
            if (keyword == null || keyword.isBlank()) {
                result = aiClient.getJson("/api/catalog/materials");
            } else {
                result = aiClient.postJson("/api/catalog/materials", Map.of("keyword", keyword));
            }
        } catch (BusinessException e) {
            throw new BusinessException("材料查询失败：" + e.getMessage());
        }
        log(keyword, "MATERIAL", result, "AI");
        return result;
    }

    public Map<String, Object> salesLogs() {
        Map<String, Object> result;
        try {
            result = aiClient.getJson("/api/catalog/sales-logs");
        } catch (BusinessException e) {
            throw new BusinessException("销售记录查询失败：" + e.getMessage());
        }
        log(null, "SALES", result, "AI");
        return result;
    }

    private void log(String model, String action, Map<String, Object> result, String source) {
        try {
            ProductSyncLog log = new ProductSyncLog();
            log.setModel(model == null ? "-" : model);
            log.setAction(action);
            log.setDetail(toJson(result));
            log.setSource(source);
            syncLogMapper.insert(log);
        } catch (Exception e) {
            // 同步日志失败不影响主流程
        }
    }

    private String toJson(Map<String, Object> result) {
        try {
            String json = objectMapper.writeValueAsString(result);
            return json.length() > 1000 ? json.substring(0, 1000) : json;
        } catch (Exception e) {
            return null;
        }
    }
}
