package com.meterkb.platform.controller;

import com.meterkb.platform.aop.OperationLog;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.AiClient;
import com.meterkb.platform.service.FileService;
import com.meterkb.platform.service.IngestService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.reactive.function.client.WebClientResponseException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Map;

/**
 * 知识库文件接口：上传 / 列表 / 下载 / 删除 + 管理员审核。
 */
@Slf4j
@RestController
@RequestMapping("/api/files")
@RequiredArgsConstructor
public class FileController {

    private final FileService fileService;
    private final IngestService ingestService;
    private final AiClient aiClient;

    @PostMapping
    @OperationLog("上传文件")
    public Result<Map<String, Object>> upload(@RequestParam("file") MultipartFile file) {
        return Result.ok(fileService.upload(file));
    }

    @GetMapping
    public Result<PageResult<Map<String, Object>>> page(
            @RequestParam(required = false) String status,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        return Result.ok(fileService.page(status, page, size));
    }

    @GetMapping("/pending")
    public Result<PageResult<Map<String, Object>>> pending(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        LoginUser.requireAdmin();
        return Result.ok(fileService.pendingPage(page, size));
    }

    @PostMapping("/{id}/audit")
    @OperationLog("审核文件")
    public Result<Void> audit(@PathVariable Long id, @Valid @RequestBody Requests.FileAudit req) {
        LoginUser.requireAdmin();
        fileService.audit(id, req);
        // 审核通过后异步增量入库，接口立即返回，前端可轮询文件状态
        if (Boolean.TRUE.equals(req.getApproved())) {
            ingestService.ingestAfterApprove();
        }
        return Result.ok();
    }

    @DeleteMapping("/{id}")
    @OperationLog("删除文件")
    public Result<Void> delete(@PathVariable Long id) {
        fileService.delete(id);
        return Result.ok();
    }

    @GetMapping("/names")
    public Result<java.util.List<String>> names() {
        return Result.ok(fileService.listAllNames());
    }

    @GetMapping("/{id}/download")
    public ResponseEntity<Resource> download(@PathVariable Long id) throws IOException {
        FileService.FileResource fr = fileService.resource(id);
        ContentDisposition disposition = ContentDisposition.attachment()
            .filename(fr.fileName(), StandardCharsets.UTF_8)
            .build();
        return ResponseEntity.ok()
            .header(HttpHeaders.CONTENT_DISPOSITION, disposition.toString())
            .contentType(MediaType.APPLICATION_OCTET_STREAM)
            .body(new FileSystemResource(fr.path()));
    }

    /** 预览：返回文件全文纯文本（已入库文件所有登录用户可看；复用 resource 的权限校验） */
    @GetMapping("/{id}/content")
    public Result<Map<String, Object>> content(@PathVariable Long id) {
        FileService.FileResource fr = fileService.resource(id);
        try {
            return Result.ok(aiClient.documentContent(fr.fileName()));
        } catch (Exception e) {
            // 原始异常（可能含内部服务地址）只记日志，返回给前端一律用脱敏文案
            log.warn("读取文件全文失败 fileId={} fileName={}: {}", id, fr.fileName(), e.toString());
            if (e instanceof WebClientResponseException wcre
                    && wcre.getStatusCode().value() == HttpStatus.NOT_FOUND.value()) {
                // 下游明确 404：文件尚未入库，属于可预期的业务状态
                throw new BusinessException(404, "该文件尚未完成入库，暂无可预览内容");
            }
            // 其他下游异常（连接失败 / 5xx 等）：通用文案，避免泄漏内部 URL / 主机名
            throw new BusinessException(400, "文件内容暂时无法获取，请稍后重试");
        }
    }
}
