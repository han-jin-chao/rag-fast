package com.meterkb.platform.controller;

import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.AiClient;
import com.meterkb.platform.service.FileService;
import com.meterkb.platform.service.IngestService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/**
 * 知识库管理（仅管理员）：
 *  - 查看全部知识库文件（含上传人）
 *  - 查看 / 删除向量库中的向量
 *  - 一键清空全部向量
 *  - 手动触发增量入库
 */
@RestController
@RequestMapping("/api/admin/kb")
@RequiredArgsConstructor
public class AdminKbController {

    private final FileService fileService;
    private final AiClient aiClient;
    private final IngestService ingestService;

    /** 全部知识库文件（不做 uploader_id 过滤） */
    @GetMapping("/files")
    public Result<PageResult<Map<String, Object>>> files(
            @RequestParam(required = false) String status,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        LoginUser.requireAdmin();
        return Result.ok(fileService.page(status, page, size, false));
    }

    /** 向量库清单：文件 + 各文件向量块数 + 母块数 */
    @GetMapping("/vectors")
    public Result<Map<String, Object>> vectors() {
        LoginUser.requireAdmin();
        List<Map<String, Object>> files = aiClient.listVectorFiles();
        int chunkCount = files.stream()
            .mapToInt(f -> ((Number) f.getOrDefault("chunks", 0)).intValue())
            .sum();
        int parentCount = files.stream()
            .mapToInt(f -> ((Number) f.getOrDefault("parentCount", 0)).intValue())
            .sum();
        Map<String, Object> data = new java.util.HashMap<>();
        data.put("files", files);
        data.put("fileCount", files.size());
        data.put("chunkCount", chunkCount);
        data.put("parentCount", parentCount);
        return Result.ok(data);
    }

    /** 子母索引结构：母块 → 子块层级（前端可视化） */
    @GetMapping("/documents/{fileName}/chunks")
    public Result<Map<String, Object>> documentChunks(@PathVariable String fileName) {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.documentChunks(fileName));
    }

    /** 重建索引：清空向量并重新入库，使子母切块/母块关系生效 */
    @PostMapping("/documents/rebuild")
    public Result<Void> rebuild() {
        LoginUser.requireAdmin();
        aiClient.rebuildIndex();
        fileService.resetIngestedAll();
        return Result.ok();
    }

    /** 删除单个文件的向量（保留物理文件，可重新入库） */
    @PostMapping("/vectors/delete")
    public Result<Void> deleteVectors(@RequestBody Requests.KbVectorDelete req) {
        LoginUser.requireAdmin();
        aiClient.deleteVectors(req.getFileName());
        fileService.resetIngestedByName(req.getFileName());
        return Result.ok();
    }

    /** 一键清空全部向量：危险操作，前端需二次确认 */
    @PostMapping("/vectors/clear")
    public Result<Void> clearVectors() {
        LoginUser.requireAdmin();
        aiClient.clearVectors();
        fileService.resetIngestedAll();
        return Result.ok();
    }

    /** 手动触发增量入库（只灌 data/docs 中新增的文件，不动已有向量） */
    @PostMapping("/ingest")
    public Result<Void> ingest() {
        LoginUser.requireAdmin();
        ingestService.ingestAfterApprove();
        return Result.ok();
    }

    /** 入库任务状态：前端触发后轮询，直到 running=false */
    @GetMapping("/ingest-status")
    public Result<Map<String, Object>> ingestStatus() {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.ingestStatus());
    }

    /**
     * 把向量库里已有、但 kb_file 无记录的文件补登进来，
     * 让管理员能在「知识库管理」里看到并管理全部存量语料。
     */
    @PostMapping("/sync-files")
    public Result<Integer> syncFiles() {
        LoginUser.requireAdmin();
        List<String> names = aiClient.listVectorFiles().stream()
            .map(f -> (String) f.get("fileName"))
            .filter(java.util.Objects::nonNull)
            .toList();
        return Result.ok(fileService.syncIndexedFiles(names));
    }

    /** 删除知识库文件（含向量与物理文件），与普通文件删除同一逻辑 */
    @DeleteMapping("/files/{id}")
    public Result<Void> deleteFile(@PathVariable Long id) {
        LoginUser.requireAdmin();
        fileService.delete(id);
        return Result.ok();
    }
}
