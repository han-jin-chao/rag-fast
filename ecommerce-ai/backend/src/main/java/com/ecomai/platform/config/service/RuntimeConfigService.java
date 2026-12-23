package com.ecomai.platform.config.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.config.entity.RuntimeConfig;
import com.ecomai.platform.config.mapper.RuntimeConfigMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 运行时配置服务：按 config_key 单条 upsert，支持批量部分更新与整体重置。 */
@Service
@RequiredArgsConstructor
public class RuntimeConfigService extends ServiceImpl<RuntimeConfigMapper, RuntimeConfig> {

    public List<RuntimeConfig> list() {
        return list(new LambdaQueryWrapper<RuntimeConfig>().orderByAsc(RuntimeConfig::getConfigKey));
    }

    public Map<String, Object> mapView() {
        Map<String, Object> result = new LinkedHashMap<>();
        Map<String, Object> values = new LinkedHashMap<>();
        for (RuntimeConfig c : list()) {
            values.put(c.getConfigKey(), c.getConfigValue());
        }
        result.put("configs", list());
        result.put("map", values);
        return result;
    }

    /** 部分更新：body 形如 {"key":"value"} 或 {"key":{"value":"...","description":"..."}}。 */
    public Map<String, Object> update(Map<String, Object> body) {
        if (body == null || body.isEmpty()) {
            throw new BusinessException("更新内容不能为空");
        }
        for (Map.Entry<String, Object> entry : body.entrySet()) {
            String key = entry.getKey();
            if (key == null || key.isBlank()) {
                continue;
            }
            String value;
            String description = null;
            if (entry.getValue() instanceof Map<?, ?> nested) {
                Object v = nested.get("value");
                value = v == null ? null : String.valueOf(v);
                Object d = nested.get("description");
                description = d == null ? null : String.valueOf(d);
            } else {
                value = entry.getValue() == null ? null : String.valueOf(entry.getValue());
            }
            upsert(key, value, description);
        }
        return mapView();
    }

    private void upsert(String key, String value, String description) {
        RuntimeConfig existing = getOne(new LambdaQueryWrapper<RuntimeConfig>()
                .eq(RuntimeConfig::getConfigKey, key));
        if (existing == null) {
            RuntimeConfig c = new RuntimeConfig();
            c.setConfigKey(key);
            c.setConfigValue(value);
            c.setDescription(description);
            save(c);
        } else {
            existing.setConfigValue(value);
            if (description != null) {
                existing.setDescription(description);
            }
            updateById(existing);
        }
    }

    /** 重置：清空所有运行时配置（恢复为空，由代码默认值兜底）。 */
    public void reset() {
        remove(new LambdaQueryWrapper<RuntimeConfig>());
    }
}
