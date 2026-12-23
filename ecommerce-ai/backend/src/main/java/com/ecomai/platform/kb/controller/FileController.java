package com.ecomai.platform.kb.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.kb.entity.KbFile;
import com.ecomai.platform.kb.service.FileService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.Resource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Map;

/** 知识库文件：上传 / 列表 / 待审核 / 审核 / 删除 / 下载 / 内容预览。 */
@RestController
@RequestMapping("/api/files")
@RequiredArgsConstructor
public class FileController {

    private final FileService fileService;

    @OperationLog(value = "上传文件", module = "知识库")
    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public Result<Map<String, Object>> upload(@RequestParam("file") MultipartFile file) {
        return Result.ok(fileService.upload(file));
    }

    @OperationLog(value = "文件列表", module = "知识库")
    @GetMapping
    public Result<PageResult<KbFile>> list(@RequestParam(required = false) String status,
                                     @RequestParam(required = false) String keyword,
                                     @RequestParam(defaultValue = "1") int page,
                                     @RequestParam(defaultValue = "10") int size) {
        return Result.ok(fileService.page(status, keyword, page, size));
    }

    @OperationLog(value = "待审核文件", module = "知识库")
    @GetMapping("/pending")
    public Result<PageResult<KbFile>> pending(@RequestParam(defaultValue = "1") int page,
                                        @RequestParam(defaultValue = "10") int size) {
        return Result.ok(fileService.adminPage("PENDING", null, page, size));
    }

    @OperationLog(value = "审核文件", module = "知识库")
    @PostMapping("/{id}/audit")
    public Result<KbFile> audit(@PathVariable Long id, @Valid @RequestBody Requests.FileAudit req) {
        return Result.ok(fileService.audit(id, req));
    }

    @OperationLog(value = "删除文件", module = "知识库")
    @DeleteMapping("/{id}")
    public Result<Boolean> remove(@PathVariable Long id) {
        fileService.delete(id);
        return Result.ok(true);
    }

    @OperationLog(value = "下载文件", module = "知识库")
    @GetMapping("/{id}/download")
    public ResponseEntity<Resource> download(@PathVariable Long id) {
        KbFile kb = fileService.getOwn(id);
        Resource resource = fileService.resource(id);
        String encoded = URLEncoder.encode(kb.getFileName(), StandardCharsets.UTF_8).replace("+", "%20");
        return ResponseEntity.ok()
                .header(HttpHeaders.CONTENT_DISPOSITION,
                        ContentDisposition.attachment().filename(encoded, StandardCharsets.UTF_8).build().toString())
                .contentType(MediaType.APPLICATION_OCTET_STREAM)
                .body(resource);
    }

    @OperationLog(value = "查看文件内容", module = "知识库")
    @GetMapping("/{id}/content")
    public Result<Map<String, Object>> content(@PathVariable Long id) {
        return Result.ok(fileService.content(id));
    }
}
