package com.ecomai.platform.kb.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.config.AppProperties;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.kb.entity.KbFile;
import com.ecomai.platform.kb.mapper.KbFileMapper;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

/** 知识库文件服务：上传、审核（复制进 AI 文档目录）、删除、下载、文本预览。 */
@Service
@RequiredArgsConstructor
public class FileService extends ServiceImpl<KbFileMapper, KbFile> {

    public static final String PENDING = "PENDING";
    public static final String APPROVED = "APPROVED";
    public static final String REJECTED = "REJECTED";
    public static final String INGESTED = "INGESTED";

    private static final Set<String> TEXT_TYPES =
            Set.of("txt", "md", "csv", "json", "html", "htm", "xml", "log");

    private final AppProperties appProperties;
    private final IngestService ingestService;

    public Map<String, Object> upload(MultipartFile file) {
        LoginUser user = SecurityUtils.current();
        if (file.isEmpty()) {
            throw new BusinessException("文件不能为空");
        }
        String original = file.getOriginalFilename() == null ? "file" : file.getOriginalFilename();
        String ext = extension(original);
        Path uploadDir;
        try {
            uploadDir = Path.of(appProperties.uploadDir());
            Files.createDirectories(uploadDir);
        } catch (IOException e) {
            throw new BusinessException("上传目录不可用：" + e.getMessage());
        }
        String stored = UUID.randomUUID().toString().replace("-", "") + (ext.isEmpty() ? "" : "." + ext);
        Path target = uploadDir.resolve(stored);
        try {
            file.transferTo(target);
        } catch (IOException e) {
            throw new BusinessException("文件保存失败：" + e.getMessage());
        }

        KbFile kb = new KbFile();
        kb.setUserId(user.id());
        kb.setFileName(original);
        kb.setFileType(ext);
        kb.setFileSize(file.getSize());
        kb.setFilePath(target.toAbsolutePath().toString());
        kb.setStatus(PENDING);
        save(kb);

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("id", kb.getId());
        data.put("fileName", kb.getFileName());
        data.put("status", kb.getStatus());
        return data;
    }

    /** 当前用户可见的文件分页：普通用户仅本人，管理员可见全部。 */
    public PageResult<KbFile> page(String status, String keyword, int page, int size) {
        LoginUser user = SecurityUtils.current();
        return pageInternal(status, keyword, page, size, user.isAdmin() ? null : user.id());
    }

    public PageResult<KbFile> adminPage(String status, String keyword, int page, int size) {
        return pageInternal(status, keyword, page, size, null);
    }

    private PageResult<KbFile> pageInternal(String status, String keyword, int page, int size, Long userId) {
        LambdaQueryWrapper<KbFile> wrapper = new LambdaQueryWrapper<KbFile>()
                .eq(status != null && !status.isBlank(), KbFile::getStatus, status)
                .like(keyword != null && !keyword.isBlank(), KbFile::getFileName, keyword)
                .eq(userId != null, KbFile::getUserId, userId)
                .orderByDesc(KbFile::getId);
        Page<KbFile> result = page(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    @Transactional
    public KbFile audit(Long id, Requests.FileAudit req) {
        KbFile kb = getById(id);
        if (kb == null) {
            throw new BusinessException("文件不存在");
        }
        if (!PENDING.equals(kb.getStatus())) {
            throw new BusinessException("文件不在待审核状态");
        }
        if (Boolean.TRUE.equals(req.getApproved())) {
            copyToDocs(kb);
            kb.setStatus(APPROVED);
            kb.setRemark(req.getRemark());
            updateById(kb);
            ingestService.triggerIngestAsync();
        } else {
            kb.setStatus(REJECTED);
            kb.setRemark(req.getRemark());
            updateById(kb);
        }
        return kb;
    }

    private void copyToDocs(KbFile kb) {
        try {
            Path docs = Path.of(appProperties.docsDir());
            Files.createDirectories(docs);
            Path source = Path.of(kb.getFilePath());
            Path target = docs.resolve(Path.of(kb.getFilePath()).getFileName());
            if (Files.exists(source)) {
                Files.copy(source, target, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException e) {
            throw new BusinessException("文件复制到知识库目录失败：" + e.getMessage());
        }
    }

    @Transactional
    public void delete(Long id) {
        KbFile kb = getOwn(id);
        try {
            Files.deleteIfExists(Path.of(kb.getFilePath()));
        } catch (IOException e) {
            // 物理文件删除失败不阻断记录删除
        }
        removeById(kb.getId());
    }

    public Resource resource(Long id) {
        KbFile kb = getOwn(id);
        return new FileSystemResource(kb.getFilePath());
    }

    /** 文本类文件返回正文预览；二进制文件返回说明。 */
    public Map<String, Object> content(Long id) {
        KbFile kb = getOwn(id);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("id", kb.getId());
        data.put("fileName", kb.getFileName());
        data.put("fileType", kb.getFileType());
        data.put("status", kb.getStatus());
        if (kb.getFileType() != null && TEXT_TYPES.contains(kb.getFileType().toLowerCase())) {
            try {
                data.put("content", Files.readString(Path.of(kb.getFilePath()), StandardCharsets.UTF_8));
            } catch (IOException e) {
                throw new BusinessException("文件读取失败：" + e.getMessage());
            }
        } else {
            data.put("content", null);
            data.put("note", "该文件类型仅支持下载查看");
        }
        return data;
    }

    public KbFile getOwn(Long id) {
        KbFile kb = getById(id);
        LoginUser user = SecurityUtils.current();
        if (kb == null || (!user.isAdmin() && !kb.getUserId().equals(user.id()))) {
            throw new BusinessException("文件不存在");
        }
        return kb;
    }

    public List<String> listAllNames() {
        return list(new LambdaQueryWrapper<KbFile>()
                        .select(KbFile::getFileName))
                .stream().map(KbFile::getFileName).toList();
    }

    public List<String> listApproved() {
        return list(new LambdaQueryWrapper<KbFile>()
                        .select(KbFile::getFileName)
                        .in(KbFile::getStatus, APPROVED, INGESTED))
                .stream().map(KbFile::getFileName).toList();
    }

    public void markIngested(Long id) {
        KbFile kb = getById(id);
        if (kb != null && APPROVED.equals(kb.getStatus())) {
            kb.setStatus(INGESTED);
            updateById(kb);
        }
    }

    public void resetIngestedAll() {
        update(new LambdaUpdateWrapper<KbFile>()
                .set(KbFile::getStatus, APPROVED)
                .eq(KbFile::getStatus, INGESTED));
    }

    public void resetIngestedByName(String fileName) {
        update(new LambdaUpdateWrapper<KbFile>()
                .set(KbFile::getStatus, APPROVED)
                .eq(KbFile::getStatus, INGESTED)
                .eq(KbFile::getFileName, fileName));
    }

    /** 与 AI 侧向量清单对齐：标记 INGESTED、其余已审核文件保持 APPROVED。 */
    public void syncIndexedFiles(List<String> names) {
        if (names == null || names.isEmpty()) {
            return;
        }
        update(new LambdaUpdateWrapper<KbFile>()
                .set(KbFile::getStatus, INGESTED)
                .in(KbFile::getFileName, names));
    }

    private static String extension(String name) {
        int idx = name.lastIndexOf('.');
        return idx < 0 ? "" : name.substring(idx + 1).toLowerCase();
    }
}
