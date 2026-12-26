package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.config.AppProperties;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.KbFile;
import com.meterkb.platform.entity.SysUser;
import com.meterkb.platform.mapper.FileMapper;
import com.meterkb.platform.mapper.UserMapper;
import com.meterkb.platform.security.LoginUser;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.time.LocalDateTime;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * 知识库文件服务：上传 → 审核 → 入库。
 * 状态流转：PENDING →（通过）APPROVED →（入库完成）INGESTED
 *                ↘（驳回）REJECTED
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class FileService extends ServiceImpl<FileMapper, KbFile> {

    /** 与 meter_kb SUPPORTED_EXTS 保持一致；.doc 为二进制旧格式无法解析，须转 .docx */
    private static final Set<String> ALLOWED_EXTS =
        Set.of(".txt", ".md", ".docx", ".pdf", ".xlsx", ".xls", ".pptx", ".csv");

    /** 内置管理员 id：存量语料无上传人，统一挂在该账号下 */
    private static final Long BUILTIN_ADMIN_ID = 1L;

    private final AppProperties props;
    private final AiClient aiClient;
    private final UserMapper userMapper;
    private final FileMapper fileMapper;

    public Map<String, Object> upload(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new BusinessException("上传文件不能为空");
        }
        String name = file.getOriginalFilename() == null ? "" : file.getOriginalFilename();
        String ext = extOf(name).toLowerCase();
        if (".doc".equals(ext)) {
            throw new BusinessException("不支持 .doc 旧格式，请先转换为 .docx 再上传");
        }
        if (!ALLOWED_EXTS.contains(ext)) {
            throw new BusinessException("不支持的文件类型：" + ext + "，允许：" + ALLOWED_EXTS);
        }

        Path dir = Paths.get(props.getUploadDir());
        Path target = dir.resolve(UUID.randomUUID() + ext);
        try {
            Files.createDirectories(dir);
            Files.copy(file.getInputStream(), target, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            throw new BusinessException("文件保存失败：" + e.getMessage());
        }

        KbFile kbFile = new KbFile();
        kbFile.setFileName(name);
        kbFile.setStoredName(target.getFileName().toString());
        kbFile.setFilePath(target.toString());
        kbFile.setFileSize(file.getSize());
        kbFile.setUploaderId(LoginUser.current().id());
        kbFile.setStatus(KbFile.PENDING);
        kbFile.setIngested(0);
        save(kbFile);
        return toVo(kbFile);
    }

    /** 文件列表：普通用户只看自己上传的，管理员看全部 */
    public PageResult<Map<String, Object>> page(String status, int page, int size) {
        LoginUser user = LoginUser.current();
        return page(status, page, size, !user.isAdmin());
    }

    /** 文件分页（管理端）：onlyMine=false 时查全部文件，并附带上传人昵称 */
    public PageResult<Map<String, Object>> page(
            String status, int page, int size, boolean onlyMine) {
        LambdaQueryWrapper<KbFile> wrapper = new LambdaQueryWrapper<>();
        if (onlyMine) {
            wrapper.eq(KbFile::getUploaderId, LoginUser.current().id());
        }
        if (status != null && !status.isBlank()) {
            wrapper.eq(KbFile::getStatus, status);
        }
        wrapper.orderByDesc(KbFile::getCreateTime);
        Page<KbFile> result = page(new Page<>(page, size), wrapper);
        return new PageResult<>(withChunks(toVoList(result.getRecords())), result.getTotal());
    }

    /** 给文件列表补上「向量块数」，让个人文件页也能看到入库进度（与知识库管理口径一致） */
    private List<Map<String, Object>> withChunks(List<Map<String, Object>> vos) {
        if (vos.isEmpty()) {
            return vos;
        }
        Map<String, Integer> chunkMap = new HashMap<>();
        try {
            for (Map<String, Object> vf : aiClient.listVectorFiles()) {
                Object name = vf.get("fileName");
                Object chunks = vf.get("chunks");
                if (name != null && chunks instanceof Number n) {
                    chunkMap.put(String.valueOf(name), n.intValue());
                }
            }
        } catch (Exception e) {
            log.warn("获取向量块数失败：{}", e.getMessage());
        }
        for (Map<String, Object> vo : vos) {
            Object name = vo.get("fileName");
            vo.put("chunks", name == null ? 0 : chunkMap.getOrDefault(String.valueOf(name), 0));
        }
        return vos;
    }

    public PageResult<Map<String, Object>> pendingPage(int page, int size) {
        Page<KbFile> result = page(new Page<>(page, size), new LambdaQueryWrapper<KbFile>()
            .eq(KbFile::getStatus, KbFile.PENDING)
            .orderByAsc(KbFile::getCreateTime));
        return new PageResult<>(toVoList(result.getRecords()), result.getTotal());
    }

    /** 下载：返回磁盘文件与展示名 */
    public record FileResource(Path path, String fileName) {
    }

    public FileResource resource(Long id) {
        LoginUser user = LoginUser.current();
        KbFile file = getNotNull(id);
        // 已入库文件属于公共知识库，所有登录用户可下载/预览；未入库的仅本人或管理员
        boolean isPublic = file.getIngested() != null && file.getIngested() == 1;
        if (!user.isAdmin() && !isPublic && !file.getUploaderId().equals(user.id())) {
            throw new BusinessException(403, "无权访问该文件");
        }
        Path path = Paths.get(file.getFilePath());
        if (!Files.exists(path)) {
            throw new BusinessException("物理文件已不存在");
        }
        return new FileResource(path, file.getFileName());
    }

    /** 按文件名批量查 id：检索结果据此补全下载/预览入口；游离文件（未走上传流程）不在 map 中 */
    public Map<String, Long> mapIdsByFileNames(Collection<String> fileNames) {
        if (fileNames == null || fileNames.isEmpty()) {
            return Map.of();
        }
        List<KbFile> files = list(
            new LambdaQueryWrapper<KbFile>().in(KbFile::getFileName, fileNames)
        );
        Map<String, Long> m = new HashMap<>();
        for (KbFile f : files) {
            m.put(f.getFileName(), f.getId());
        }
        return m;
    }

    /**
     * 审核：通过则把文件复制到知识库文档目录，由调用方继续触发异步入库；驳回须填写原因。
     */
    public void audit(Long id, Requests.FileAudit req) {
        KbFile file = getNotNull(id);
        if (!KbFile.PENDING.equals(file.getStatus())) {
            throw new BusinessException("该文件已被审核");
        }
        file.setAuditorId(LoginUser.current().id());
        file.setAuditTime(LocalDateTime.now());
        file.setAuditRemark(req.getRemark());

        if (Boolean.TRUE.equals(req.getApproved())) {
            Path source = Paths.get(file.getFilePath());
            Path docsDir = Paths.get(props.getDocsDir());
            Path target = docsDir.resolve(file.getFileName());
            if (Files.exists(target)) {
                throw new BusinessException("知识库已存在同名文件：" + file.getFileName());
            }
            try {
                Files.createDirectories(docsDir);
                Files.copy(source, target, StandardCopyOption.REPLACE_EXISTING);
            } catch (IOException e) {
                throw new BusinessException("复制到知识库目录失败：" + e.getMessage());
            }
            file.setStatus(KbFile.APPROVED);
        } else {
            if (req.getRemark() == null || req.getRemark().isBlank()) {
                throw new BusinessException("驳回必须填写原因");
            }
            file.setStatus(KbFile.REJECTED);
        }
        updateById(file);
    }

    /** 删除文件：已入库的同步删除向量库数据和知识库文档，再清理上传目录文件 */
    @Transactional
    public void delete(Long id) {
        LoginUser user = LoginUser.current();
        KbFile file = getNotNull(id);
        if (!user.isAdmin() && !file.getUploaderId().equals(user.id())) {
            throw new BusinessException(403, "只能删除自己上传的文件");
        }
        if (file.getIngested() != null && file.getIngested() == 1) {
            try {
                aiClient.deleteDocument(file.getFileName());
            } catch (Exception e) {
                // 原始异常（可能含内部服务地址）只记日志，返回给前端用通用文案
                log.warn("删除知识库文档失败 fileName={}: {}", file.getFileName(), e.toString());
                throw new BusinessException("删除知识库文档失败，请稍后重试");
            }
        }
        removeById(id);
        deleteQuietly(Paths.get(file.getFilePath()));
    }

    /** 供异步入库任务回写状态 */
    public void markIngested(Long id) {
        KbFile file = new KbFile();
        file.setId(id);
        file.setStatus(KbFile.INGESTED);
        file.setIngested(1);
        updateById(file);
    }

    /** 清空向量后调用：把所有「已入库」文件回退为已通过待入库，等待重新增量入库 */
    @Transactional
    public int resetIngestedAll() {
        KbFile patch = new KbFile();
        patch.setStatus(KbFile.APPROVED);
        patch.setIngested(0);
        return fileMapper.update(patch, new LambdaUpdateWrapper<KbFile>()
            .eq(KbFile::getIngested, 1)
            .set(KbFile::getStatus, KbFile.APPROVED)
            .set(KbFile::getIngested, 0));
    }

    /** 删除某文件向量后调用：若该文件已无向量，则回退为待入库 */
    @Transactional
    public void resetIngestedByName(String fileName) {
        List<KbFile> files = fileMapper.selectList(new LambdaQueryWrapper<KbFile>()
            .eq(KbFile::getFileName, fileName));
        for (KbFile f : files) {
            if (f.getIngested() != null && f.getIngested() == 1) {
                f.setStatus(KbFile.APPROVED);
                f.setIngested(0);
                updateById(f);
            }
        }
    }

    /** 全部已登记文件名（去重）：供前端识别 AI 回答中的来源文件链接 */
    public List<String> listAllNames() {
        return fileMapper.selectList(
                        new LambdaQueryWrapper<KbFile>().select(KbFile::getFileName))
                .stream()
                .map(KbFile::getFileName)
                .filter(Objects::nonNull)
                .distinct()
                .sorted()
                .toList();
    }

    public KbFile getNotNull(Long id) {
        KbFile file = getById(id);
        if (file == null) {
            throw new BusinessException("文件不存在");
        }
        return file;
    }

    /** 列表中处于 APPROVED（已通过待入库）的文件 */
    public List<KbFile> listApproved() {
        return list(new LambdaQueryWrapper<KbFile>().eq(KbFile::getStatus, KbFile.APPROVED));
    }

    /**
     * 把向量库中已存在的文件名补登到 kb_file（存量语料没有上传记录，
     * 否则管理员在「知识库管理」里看不到、也无法下载/删除）。
     * 已存在的跳过；返回新增条数。
     */
    @Transactional
    public int syncIndexedFiles(List<String> fileNames) {
        if (fileNames == null || fileNames.isEmpty()) {
            return 0;
        }
        Path docsDir = Paths.get(props.getDocsDir());
        // 语料放在 doc/docx/pdf 等子目录里，向量库只存文件名，这里建一次「文件名 → 真实路径」索引
        Map<String, Path> pathIndex = indexByFileName(docsDir);
        int inserted = 0;
        for (String name : fileNames) {
            if (name == null || name.isBlank()) {
                continue;
            }
            Path path = pathIndex.getOrDefault(name, docsDir.resolve(name));
            long size = 0L;
            try {
                if (Files.exists(path)) {
                    size = Files.size(path);
                }
            } catch (IOException ignored) {
                // 取不到大小按 0 处理，不影响登记
            }
            // 已登记的补全真实路径与大小（首次同步时路径可能缺失）
            List<KbFile> existings = fileMapper.selectList(
                new LambdaQueryWrapper<KbFile>().eq(KbFile::getFileName, name));
            if (!existings.isEmpty()) {
                KbFile old = existings.get(0);
                boolean pathMissing =
                    old.getFilePath() == null || !Files.exists(Paths.get(old.getFilePath()));
                if (pathMissing || old.getFileSize() == null || old.getFileSize() == 0L) {
                    old.setFilePath(path.toString());
                    old.setFileSize(size);
                    updateById(old);
                }
                continue;
            }
            KbFile file = new KbFile();
            file.setFileName(name);
            file.setStoredName(name);
            file.setFilePath(path.toString());
            file.setFileSize(size);
            file.setStatus(KbFile.INGESTED);
            file.setIngested(1);
            // uploader_id 非空，存量语料统一记到内置管理员名下
            file.setUploaderId(BUILTIN_ADMIN_ID);
            file.setAuditRemark("存量语料同步");
            save(file);
            inserted++;
        }
        return inserted;
    }

    /** 递归建立「文件名 → 真实路径」索引，兼容语料按 doc/docx/pdf 等子目录存放 */
    private Map<String, Path> indexByFileName(Path root) {
        Map<String, Path> index = new HashMap<>();
        if (!Files.isDirectory(root)) {
            return index;
        }
        try (Stream<Path> stream = Files.walk(root)) {
            stream.filter(Files::isRegularFile)
                .forEach(p -> index.putIfAbsent(p.getFileName().toString(), p));
        } catch (IOException e) {
            log.warn("遍历文档目录失败：{}", e.getMessage());
        }
        return index;
    }

    public Map<String, Object> toVo(KbFile f) {
        return toVo(f, null);
    }

    public Map<String, Object> toVo(KbFile f, String uploaderName) {
        Map<String, Object> vo = new HashMap<>();
        vo.put("id", f.getId());
        vo.put("fileName", f.getFileName());
        vo.put("fileSize", f.getFileSize());
        vo.put("status", f.getStatus());
        vo.put("auditRemark", f.getAuditRemark());
        vo.put("ingested", f.getIngested());
        vo.put("uploaderName", uploaderName);
        vo.put("createTime", f.getCreateTime());
        return vo;
    }

    /** 批量转 VO，并一次性补齐上传人昵称，避免逐行查库 */
    private List<Map<String, Object>> toVoList(List<KbFile> files) {
        Set<Long> ids = files.stream().map(KbFile::getUploaderId).collect(Collectors.toSet());
        Map<Long, String> names = new HashMap<>();
        if (!ids.isEmpty()) {
            userMapper.selectList(new LambdaQueryWrapper<SysUser>().in(SysUser::getId, ids))
                .forEach(u -> names.put(u.getId(), u.getNickname()));
        }
        return files.stream()
            .map(f -> toVo(f, names.getOrDefault(f.getUploaderId(), "未知用户")))
            .toList();
    }

    private static String extOf(String name) {
        int idx = name.lastIndexOf('.');
        return idx < 0 ? "" : name.substring(idx);
    }

    private static void deleteQuietly(Path path) {
        try {
            Files.deleteIfExists(path);
        } catch (IOException e) {
            log.warn("删除物理文件失败：{}", path);
        }
    }
}
