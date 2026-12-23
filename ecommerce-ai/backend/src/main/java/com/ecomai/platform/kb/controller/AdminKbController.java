package com.ecomai.platform.kb.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.config.AppProperties;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.kb.entity.KbFile;
import com.ecomai.platform.kb.service.FileService;
import com.ecomai.platform.kb.service.IngestService;
import com.ecomai.platform.service.AiClient;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 知识库管理（管理员）：文件清单、向量清单、文档切片、重建向量、触发/查询入库、
 * 同步已索引文件、删除/清空向量。AI 服务未提供的接口按本地数据兜底或返回明确错误。
 */
@RestController
@RequestMapping("/api/admin/kb")
@RequiredArgsConstructor
@PreAuthorize("hasRole('ADMIN')")
public class AdminKbController {

    private final FileService fileService;
    private final IngestService ingestService;
    private final AiClient aiClient;
    private final AppProperties appProperties;

    @OperationLog(value = "知识库文件清单", module = "知识库")
    @GetMapping("/files")
    public Result<PageResult<KbFile>> files(@RequestParam(required = false) String status,
                                      @RequestParam(required = false) String keyword,
                                      @RequestParam(defaultValue = "1") int page,
                                      @RequestParam(defaultValue = "10") int size) {
        return Result.ok(fileService.adminPage(status, keyword, page, size));
    }

    @OperationLog(value = "向量清单", module = "知识库")
    @GetMapping("/vectors")
    public Result<Map<String, Object>> vectors() {
        try {
            return Result.ok(aiClient.getJson("/api/kb/vectors"));
        } catch (BusinessException e) {
            List<KbFile> files = fileService.list(new com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<KbFile>()
                    .in(KbFile::getStatus, FileService.APPROVED, FileService.INGESTED)
                    .orderByDesc(KbFile::getId));
            Map<String, Object> fallback = new LinkedHashMap<>();
            fallback.put("ok", true);
            fallback.put("count", files.size());
            fallback.put("items", files);
            fallback.put("fallback", true);
            fallback.put("message", "AI 服务未提供向量清单接口，返回本地已入库文件");
            return Result.ok(fallback);
        }
    }

    @OperationLog(value = "文档切片", module = "知识库")
    @GetMapping("/documents/{name}/chunks")
    public Result<Map<String, Object>> chunks(@PathVariable String name) {
        try {
            return Result.ok(aiClient.getJson("/api/kb/documents/" + name + "/chunks"));
        } catch (BusinessException e) {
            Map<String, Object> fallback = new LinkedHashMap<>();
            fallback.put("ok", true);
            fallback.put("document", name);
            fallback.put("chunks", List.of());
            fallback.put("fallback", true);
            fallback.put("message", "AI 服务未提供切片接口");
            return Result.ok(fallback);
        }
    }

    @OperationLog(value = "重建向量", module = "知识库")
    @PostMapping("/rebuild")
    public Result<Map<String, Object>> rebuild() {
        fileService.resetIngestedAll();
        Map<String, Object> result = ingestService.startIngest();
        Map<String, Object> data = new LinkedHashMap<>(result);
        data.put("reset", true);
        return Result.ok(data);
    }

    @OperationLog(value = "触发入库", module = "知识库")
    @PostMapping("/ingest")
    public Result<Map<String, Object>> ingest() {
        return Result.ok(ingestService.startIngest());
    }

    @OperationLog(value = "入库进度", module = "知识库")
    @GetMapping("/ingest-status")
    public Result<Map<String, Object>> ingestStatus() {
        return Result.ok(ingestService.status());
    }

    @OperationLog(value = "同步已索引文件", module = "知识库")
    @GetMapping("/sync-files")
    public Result<Map<String, Object>> syncFiles() {
        List<String> names = new ArrayList<>();
        try {
            Map<String, Object> vectors = aiClient.getJson("/api/kb/vectors");
            Object items = vectors.get("items");
            if (items instanceof List<?> list) {
                for (Object item : list) {
                    if (item instanceof Map<?, ?> map) {
                        Object n = map.get("fileName") != null ? map.get("fileName") : map.get("name");
                        if (n != null) {
                            names.add(String.valueOf(n));
                        }
                    } else if (item != null) {
                        names.add(String.valueOf(item));
                    }
                }
            }
        } catch (BusinessException e) {
            names = scanDocsDir();
        }
        fileService.syncIndexedFiles(names);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ok", true);
        data.put("count", names.size());
        data.put("names", names);
        return Result.ok(data);
    }

    @OperationLog(value = "删除向量", module = "知识库")
    @PostMapping("/vectors/delete")
    public Result<Map<String, Object>> deleteVector(@Valid @RequestBody Requests.KbVectorDelete req) {
        fileService.resetIngestedByName(req.getFileName());
        try {
            aiClient.postJson("/api/kb/vectors/delete", Map.of("fileName", req.getFileName()));
        } catch (BusinessException e) {
            // AI 侧无该接口时，本地状态已回退为 APPROVED
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ok", true);
        data.put("fileName", req.getFileName());
        return Result.ok(data);
    }

    @OperationLog(value = "清空向量", module = "知识库")
    @PostMapping("/vectors/clear")
    public Result<Map<String, Object>> clearVectors() {
        fileService.resetIngestedAll();
        try {
            aiClient.postJson("/api/kb/vectors/clear", Map.of());
        } catch (BusinessException e) {
            // AI 侧无该接口时，本地状态已回退为 APPROVED
        }
        return Result.ok(Map.of("ok", true));
    }

    private List<String> scanDocsDir() {
        List<String> names = new ArrayList<>();
        try {
            Path dir = Path.of(appProperties.docsDir());
            if (Files.isDirectory(dir)) {
                try (var stream = Files.list(dir)) {
                    stream.filter(Files::isRegularFile)
                            .forEach(p -> names.add(p.getFileName().toString()));
                }
            }
        } catch (Exception e) {
            // 目录不可用时返回空清单
        }
        return names;
    }
}
