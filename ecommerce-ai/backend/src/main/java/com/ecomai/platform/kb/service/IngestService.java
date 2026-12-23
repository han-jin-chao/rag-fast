package com.ecomai.platform.kb.service;

import com.ecomai.platform.kb.entity.KbFile;
import com.ecomai.platform.kb.mapper.KbFileMapper;
import com.ecomai.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;

/** 入库服务：调用 AI 侧 /api/ingest 触发后台解析入库，并轮询 /api/ingest/status 标记文件 INGESTED。 */
@Slf4j
@Service
@RequiredArgsConstructor
public class IngestService {

    private final AiClient aiClient;
    private final KbFileMapper kbFileMapper;
    private final AtomicBoolean running = new AtomicBoolean(false);

    /** 立即触发一次后台入库（线程池异步执行，不阻塞 HTTP 请求）。 */
    @Async("taskExecutor")
    public void triggerIngestAsync() {
        startIngest();
    }

    /** 同步触发一次入库，返回 AI 侧响应。 */
    public Map<String, Object> startIngest() {
        if (!running.compareAndSet(false, true)) {
            return Map.of("ok", true, "message", "入库任务正在执行中");
        }
        try {
            Object result = aiClient.postJson("/api/ingest", new HashMap<String, Object>());
            log.info("已触发 AI 入库：{}", result);
            return result instanceof Map<?, ?> map ? castMap(map) : Map.of("ok", true);
        } catch (Exception e) {
            log.warn("触发 AI 入库失败：{}", e.getMessage());
            return Map.of("ok", false, "message", e.getMessage());
        } finally {
            running.set(false);
        }
    }

    /** 查询 AI 侧入库进度；若已完成则把已审核文件标记为 INGESTED。 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> status() {
        Map<String, Object> status = aiClient.getJson("/api/ingest/status");
        Object runningFlag = status.get("running");
        boolean isRunning = Boolean.TRUE.equals(runningFlag)
                || "true".equalsIgnoreCase(String.valueOf(runningFlag));
        if (!isRunning) {
            markApprovedAsIngested();
        }
        return status;
    }

    private void markApprovedAsIngested() {
        List<KbFile> approved = kbFileMapper.selectList(
                new com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<KbFile>()
                        .eq(KbFile::getStatus, FileService.APPROVED));
        for (KbFile f : approved) {
            f.setStatus(FileService.INGESTED);
            kbFileMapper.updateById(f);
        }
    }

    private Map<String, Object> castMap(Map<?, ?> map) {
        Map<String, Object> out = new HashMap<>();
        map.forEach((k, v) -> out.put(String.valueOf(k), v));
        return out;
    }
}
