package com.ecomai.platform.mat.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.kb.entity.MaterialAsset;
import com.ecomai.platform.kb.mapper.MaterialAssetMapper;
import com.ecomai.platform.mat.entity.MatAssetTag;
import com.ecomai.platform.mat.entity.MatGenerate;
import com.ecomai.platform.mat.entity.MatGrant;
import com.ecomai.platform.mat.entity.MatTag;
import com.ecomai.platform.mat.mapper.MatAssetTagMapper;
import com.ecomai.platform.mat.mapper.MatGenerateMapper;
import com.ecomai.platform.mat.mapper.MatGrantMapper;
import com.ecomai.platform.mat.mapper.MatTagMapper;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Collectors;

/** 素材管理增强服务：标签、打标签、授权、AI 生成、检索、概览统计。 */
@Slf4j
@Service
@RequiredArgsConstructor
public class MatService extends ServiceImpl<MatTagMapper, MatTag> {

    /** AiClient 未暴露模型名，AI 侧固定使用 LongCat-2.5。 */
    private static final String MODEL = "LongCat-2.5";

    private final MatTagMapper tagMapper;
    private final MatAssetTagMapper assetTagMapper;
    private final MatGrantMapper grantMapper;
    private final MatGenerateMapper generateMapper;
    private final MaterialAssetMapper materialAssetMapper;
    private final AiClient aiClient;

    // ==================== 标签 ====================

    public List<MatTag> tagList(String tagType) {
        return tagMapper.selectList(new LambdaQueryWrapper<MatTag>()
                .eq(tagType != null && !tagType.isBlank(), MatTag::getTagType, tagType)
                .orderByAsc(MatTag::getId));
    }

    public MatTag createTag(Map<String, Object> req) {
        String name = str(req.get("tagName")).trim();
        if (name.isBlank()) {
            throw new BusinessException("标签名称不能为空");
        }
        if (tagMapper.selectOne(new LambdaQueryWrapper<MatTag>()
                .eq(MatTag::getTagName, name), false) != null) {
            throw new BusinessException("标签名称已存在");
        }
        MatTag tag = new MatTag();
        tag.setTagName(name);
        tag.setTagType(str(req.get("tagType")));
        tagMapper.insert(tag);
        return tag;
    }

    public MatTag updateTag(Long id, Map<String, Object> req) {
        MatTag tag = tagMapper.selectById(id);
        if (tag == null) {
            throw new BusinessException("标签不存在");
        }
        if (req.containsKey("tagName")) {
            String name = str(req.get("tagName")).trim();
            if (name.isBlank()) {
                throw new BusinessException("标签名称不能为空");
            }
            MatTag exist = tagMapper.selectOne(new LambdaQueryWrapper<MatTag>()
                    .eq(MatTag::getTagName, name)
                    .ne(MatTag::getId, id), false);
            if (exist != null) {
                throw new BusinessException("标签名称已存在");
            }
            tag.setTagName(name);
        }
        if (req.containsKey("tagType")) {
            tag.setTagType(str(req.get("tagType")));
        }
        tagMapper.updateById(tag);
        return tag;
    }

    @Transactional
    public void deleteTag(Long id) {
        if (tagMapper.selectById(id) == null) {
            throw new BusinessException("标签不存在");
        }
        tagMapper.deleteById(id);
        // mat_asset_tag 无 deleted 列，物理删除关联行
        assetTagMapper.delete(new LambdaQueryWrapper<MatAssetTag>()
                .eq(MatAssetTag::getTagId, id));
    }

    // ==================== 资产打标签 ====================

    /** 设置素材标签：先删后插，返回设置后的标签列表。 */
    @Transactional
    public List<MatTag> setAssetTags(Long assetId, List<Long> tagIds) {
        if (assetId == null) {
            throw new BusinessException("assetId 不能为空");
        }
        assetTagMapper.delete(new LambdaQueryWrapper<MatAssetTag>()
                .eq(MatAssetTag::getAssetId, assetId));
        if (tagIds != null) {
            for (Long tagId : new LinkedHashSet<>(tagIds)) {
                if (tagId == null) {
                    continue;
                }
                MatAssetTag row = new MatAssetTag();
                row.setAssetId(assetId);
                row.setTagId(tagId);
                assetTagMapper.insert(row);
            }
        }
        return getAssetTags(assetId);
    }

    public List<MatTag> getAssetTags(Long assetId) {
        List<Long> tagIds = assetTagMapper.selectList(new LambdaQueryWrapper<MatAssetTag>()
                        .eq(MatAssetTag::getAssetId, assetId))
                .stream().map(MatAssetTag::getTagId).toList();
        if (tagIds.isEmpty()) {
            return List.of();
        }
        return tagMapper.selectList(new LambdaQueryWrapper<MatTag>()
                .in(MatTag::getId, tagIds)
                .orderByAsc(MatTag::getId));
    }

    // ==================== 授权 ====================

    public MatGrant grant(Map<String, Object> req) {
        Long assetId = toLong(req.get("assetId"));
        if (assetId == null) {
            throw new BusinessException("assetId 不能为空");
        }
        String granteeType = str(req.get("granteeType")).toUpperCase();
        if (!granteeType.matches("USER|DEPT|ALL")) {
            throw new BusinessException("granteeType 仅支持 USER/DEPT/ALL");
        }
        MatGrant g = new MatGrant();
        g.setAssetId(assetId);
        g.setGranteeType(granteeType);
        g.setGranteeId(toLong(req.get("granteeId")));
        String permission = str(req.get("permission"));
        g.setPermission(permission.isBlank() ? "VIEW" : permission);
        g.setExpireTime(parseTime(req.get("expireTime")));
        if (("USER".equals(granteeType) || "DEPT".equals(granteeType)) && g.getGranteeId() == null) {
            throw new BusinessException("USER/DEPT 授权需指定 granteeId");
        }
        grantMapper.insert(g);
        return g;
    }

    public List<MatGrant> grantList(Long assetId) {
        return grantMapper.selectList(new LambdaQueryWrapper<MatGrant>()
                .eq(assetId != null, MatGrant::getAssetId, assetId)
                .orderByDesc(MatGrant::getId));
    }

    public void removeGrant(Long id) {
        if (grantMapper.selectById(id) == null) {
            throw new BusinessException("授权不存在");
        }
        grantMapper.deleteById(id);
    }

    /** 当前用户可见素材：ALL 或 USER+本人 或 DEPT+本人部门，且未过期。 */
    public List<MaterialAsset> authorizedAssets() {
        return authorizedAssets(SecurityUtils.current());
    }

    /** 指定用户的可见素材（授权判定与过期过滤的唯一入口，供 Controller 复用）。 */
    public List<MaterialAsset> authorizedAssets(LoginUser user) {
        Long deptId = parseLongOrNull(user.department());
        List<MatGrant> grants = grantMapper.selectList(new LambdaQueryWrapper<MatGrant>()
                .and(w -> w.isNull(MatGrant::getExpireTime)
                        .or().gt(MatGrant::getExpireTime, LocalDateTime.now())));
        Set<Long> assetIds = new LinkedHashSet<>();
        for (MatGrant g : grants) {
            if ("ALL".equals(g.getGranteeType())
                    || ("USER".equals(g.getGranteeType()) && g.getGranteeId() != null
                        && g.getGranteeId().equals(user.id()))
                    || ("DEPT".equals(g.getGranteeType()) && deptId != null
                        && deptId.equals(g.getGranteeId()))) {
                assetIds.add(g.getAssetId());
            }
        }
        if (assetIds.isEmpty()) {
            return List.of();
        }
        return materialAssetMapper.selectList(new LambdaQueryWrapper<MaterialAsset>()
                .in(MaterialAsset::getId, assetIds)
                .orderByDesc(MaterialAsset::getId));
    }

    /** 当前用户可见素材ID集合（用于列表接口的授权过滤）。 */
    public Set<Long> authorizedAssetIds(LoginUser user) {
        return authorizedAssets(user).stream().map(MaterialAsset::getId).collect(Collectors.toSet());
    }

    // ==================== AI 生成 ====================

    /** 调 AiClient 生成素材文案并落 mat_generate，返回 {id, resultText}。 */
    public Map<String, Object> generate(Map<String, Object> req) {
        LoginUser user = SecurityUtils.current();
        Long assetId = toLong(req.get("assetId"));
        String prompt = str(req.get("prompt"));
        String genType = str(req.get("genType")).toUpperCase();
        if (genType.isBlank()) {
            genType = "COPY";
        }
        if (!genType.matches("COPY|SPEC|SCRIPT")) {
            throw new BusinessException("genType 仅支持 COPY/SPEC/SCRIPT");
        }
        MaterialAsset asset = assetId == null ? null : materialAssetMapper.selectById(assetId);

        String resultText;
        String status;
        try {
            resultText = callAi(buildPrompt(prompt, genType, asset), user);
            if (resultText.isBlank()) {
                resultText = "AI 未返回内容";
            }
            status = "SUCCESS";
        } catch (Exception e) {
            log.warn("素材生成失败：{}", e.getMessage());
            String msg = e.getMessage() == null ? "" : e.getMessage().trim();
            // 避免「AI 生成失败：AI 生成失败：…」重复前缀
            resultText = msg.startsWith("AI 生成失败：") ? msg : "AI 生成失败：" + msg;
            status = "FAILED";
        }

        MatGenerate gen = new MatGenerate();
        gen.setAssetId(assetId);
        gen.setPrompt(prompt);
        gen.setGenType(genType);
        gen.setModel(MODEL);
        gen.setUserId(user.id());
        gen.setStatus(status);
        gen.setResultText(resultText);
        generateMapper.insert(gen);

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("id", gen.getId());
        data.put("resultText", resultText);
        return data;
    }

    /** 同步调用 AiClient.streamChat（SSE），收集 done/token 事件拼出完整文案；error 事件记录到 errorRef。 */
    private String callAi(String question, LoginUser user) {
        Map<String, Object> body = new HashMap<>();
        body.put("question", question);
        body.put("thread_id", "mat_" + user.id() + "_" + UUID.randomUUID());
        body.put("mode", "fast");
        body.put("multi", false);
        StringBuilder tokens = new StringBuilder();
        AtomicReference<String> done = new AtomicReference<>();
        AtomicReference<String> errorRef = new AtomicReference<>();
        AtomicBoolean errorEvent = new AtomicBoolean(false);
        aiClient.streamChat(body,
                        event -> {
                            // SSE 事件名：error 表示 AI 侧失败（如 402 余额不足）
                            if ("error".equalsIgnoreCase(event)) {
                                errorEvent.set(true);
                                errorRef.set("AI 服务返回错误事件");
                            } else {
                                errorEvent.set(false);
                            }
                        },
                        data -> {
                            if (data == null) {
                                return;
                            }
                            if (errorEvent.get()) {
                                Object msg = data.get("message");
                                if (msg == null) {
                                    msg = data.get("error");
                                }
                                if (msg == null) {
                                    msg = data.get("detail");
                                }
                                errorRef.set(msg == null ? String.valueOf(data) : String.valueOf(msg));
                                return;
                            }
                            Object content = data.get("content");
                            if (content != null) {
                                tokens.append(content);
                            }
                            Object answer = data.get("answer");
                            if (answer != null && !String.valueOf(answer).isBlank()) {
                                done.set(String.valueOf(answer));
                            }
                        })
                .blockLast(Duration.ofMinutes(2));
        String text = done.get() != null ? done.get() : tokens.toString();
        text = text == null ? "" : text.trim();
        String error = errorRef.get();
        // 只要收到 error 事件就判定失败（即使已有部分文本），避免把截断内容当成成功结果
        if (error != null) {
            String partial = text.isBlank() ? ""
                : "（已生成部分内容：" + text.substring(0, Math.min(200, text.length())) + "…）";
            throw new BusinessException(502, "AI 生成失败：" + sanitize(error) + partial);
        }
        return text;
    }

    /** 脱敏：去除内部 URL / 主机信息，避免向前端泄露服务地址。 */
    private static String sanitize(String s) {
        if (s == null) {
            return "";
        }
        return s.replaceAll("https?://\\S+", "***").trim();
    }

    private String buildPrompt(String prompt, String genType, MaterialAsset asset) {
        String title = asset == null ? "" : str(asset.getTitle());
        String category = asset == null ? "" : str(asset.getCategory());
        String content = asset == null ? "" : str(asset.getContent());
        String base = "素材标题：" + title + "\n素材分类：" + category + "\n素材内容：" + content + "\n";
        String task = switch (genType) {
            case "SPEC" -> "请为该素材撰写规格说明，列出关键参数与适用场景。";
            case "SCRIPT" -> "请为该素材编写销售话术，便于销售人员与客户沟通。";
            default -> "请为该素材撰写营销文案，突出产品卖点，吸引客户。";
        };
        return base + task + (prompt.isBlank() ? "" : "\n补充要求：" + prompt);
    }

    // ==================== 检索 ====================

    /** 按标题/内容模糊 + 标签关联 + 分类过滤，分页返回素材。 */
    public PageResult<MaterialAsset> search(Map<String, Object> req) {
        String keyword = str(req.get("keyword"));
        String tagName = str(req.get("tagName"));
        String category = str(req.get("category"));
        int page = intVal(req.get("page"), 1);
        int size = intVal(req.get("size"), 10);

        List<Long> assetIds = null;
        if (!tagName.isBlank()) {
            MatTag tag = tagMapper.selectOne(new LambdaQueryWrapper<MatTag>()
                    .eq(MatTag::getTagName, tagName), false);
            if (tag == null) {
                return PageResult.of(List.of(), 0);
            }
            assetIds = assetTagMapper.selectList(new LambdaQueryWrapper<MatAssetTag>()
                            .eq(MatAssetTag::getTagId, tag.getId()))
                    .stream().map(MatAssetTag::getAssetId).distinct().toList();
            if (assetIds.isEmpty()) {
                return PageResult.of(List.of(), 0);
            }
        }

        LambdaQueryWrapper<MaterialAsset> wrapper = new LambdaQueryWrapper<MaterialAsset>()
                .and(!keyword.isBlank(), w -> w.like(MaterialAsset::getTitle, keyword)
                        .or().like(MaterialAsset::getContent, keyword))
                .eq(!category.isBlank(), MaterialAsset::getCategory, category)
                .in(assetIds != null, MaterialAsset::getId, assetIds)
                .orderByDesc(MaterialAsset::getId);
        Page<MaterialAsset> result = materialAssetMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    // ==================== 概览统计 ====================

    public Map<String, Object> overview() {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("assetCount", materialAssetMapper.selectCount(new LambdaQueryWrapper<>()));
        data.put("tagCount", tagMapper.selectCount(new LambdaQueryWrapper<>()));
        data.put("grantCount", grantMapper.selectCount(new LambdaQueryWrapper<>()));
        data.put("generateCount", generateMapper.selectCount(new LambdaQueryWrapper<>()));
        return data;
    }

    // ==================== 工具 ====================

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }

    private static Long toLong(Object o) {
        if (o == null || String.valueOf(o).isBlank()) {
            return null;
        }
        return Long.parseLong(String.valueOf(o).trim());
    }

    private static int intVal(Object o, int def) {
        if (o == null || String.valueOf(o).isBlank()) {
            return def;
        }
        return (int) Double.parseDouble(String.valueOf(o).trim());
    }

    private static Long parseLongOrNull(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        try {
            return Long.parseLong(s.trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static LocalDateTime parseTime(Object o) {
        if (o == null || String.valueOf(o).isBlank()) {
            return null;
        }
        String s = String.valueOf(o).trim();
        try {
            return LocalDateTime.parse(s);
        } catch (Exception ignored) {
            // 尝试常见格式
        }
        try {
            return LocalDateTime.parse(s, DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"));
        } catch (Exception ignored) {
            return null;
        }
    }
}