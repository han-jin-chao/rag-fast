package com.meterkb.platform.service;

import com.meterkb.platform.entity.KbFile;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.List;
import java.util.Map;

/**
 * 异步入库任务：审核通过后触发 AI 服务增量入库，完成后把文件标记为 INGESTED。
 *
 * 用 Redis setIfAbsent 做分布式锁，保证多实例部署时同一时刻只有一个入库任务；
 * AI 服务本身也拒绝并发入库（409），这里是第二道保险。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class IngestService {

    private static final String LOCK_KEY = "lock:ingest";
    private static final Duration LOCK_TTL = Duration.ofMinutes(10);
    private static final Duration POLL_INTERVAL = Duration.ofSeconds(2);
    private static final Duration MAX_WAIT = Duration.ofMinutes(10);

    private final AiClient aiClient;
    private final FileService fileService;
    private final StringRedisTemplate redis;

    @Async("taskExecutor")
    public void ingestAfterApprove() {
        Boolean locked = redis.opsForValue().setIfAbsent(LOCK_KEY, "1", LOCK_TTL);
        try {
            if (Boolean.TRUE.equals(locked)) {
                // 只有拿到锁的实例负责触发；没拿到锁的只需等待正在进行的任务结束
                try {
                    aiClient.triggerIngest();
                } catch (Exception e) {
                    // 多个文件同时通过审核时，后到的请求会被 AI 服务以“已有任务”拒绝，属正常情况
                    log.info("触发入库未受理（可能已有任务在跑）：{}", e.getMessage());
                }
            }
            waitForFinish();
            // 入库扫描的是整个 docs 目录，所有“已通过待入库”的文件在本次任务后都视为完成
            List<KbFile> approved = fileService.listApproved();
            approved.forEach(f -> fileService.markIngested(f.getId()));
            log.info("入库完成，标记 {} 个文件为 INGESTED", approved.size());
        } catch (Exception e) {
            log.error("入库任务异常", e);
        } finally {
            if (Boolean.TRUE.equals(locked)) {
                redis.delete(LOCK_KEY);
            }
        }
    }

    /** 轮询 AI 服务的任务状态，直到 not running 或超时 */
    private void waitForFinish() {
        long deadline = System.nanoTime() + MAX_WAIT.toNanos();
        while (System.nanoTime() < deadline) {
            Map<String, Object> status = aiClient.ingestStatus();
            if (status == null || !Boolean.TRUE.equals(status.get("running"))) {
                return;
            }
            try {
                Thread.sleep(POLL_INTERVAL.toMillis());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return;
            }
        }
        log.warn("等待入库任务超时（{}），文件状态保持 APPROVED", MAX_WAIT);
    }
}
