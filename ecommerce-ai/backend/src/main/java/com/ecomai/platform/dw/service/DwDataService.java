package com.ecomai.platform.dw.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.dw.entity.DwDaily;
import com.ecomai.platform.dw.entity.DwEvent;
import com.ecomai.platform.dw.entity.DwExport;
import com.ecomai.platform.dw.entity.DwMetric;
import com.ecomai.platform.dw.entity.DwReport;
import com.ecomai.platform.dw.mapper.DwDailyMapper;
import com.ecomai.platform.dw.mapper.DwEventMapper;
import com.ecomai.platform.dw.mapper.DwExportMapper;
import com.ecomai.platform.dw.mapper.DwMetricMapper;
import com.ecomai.platform.dw.mapper.DwReportMapper;
import com.ecomai.platform.security.SecurityUtils;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.stream.Collectors;

/** 数据中台服务：指标、埋点事件、每日聚合、报表、导出、概览。 */
@Service
@RequiredArgsConstructor
public class DwDataService {

    private static final String DIM_CHANNEL = "channel";
    private static final String DIM_TOTAL = "total";
    private static final String DEFAULT_DIM = "unknown";
    private static final int REPORT_DAYS = 30;

    private final DwMetricMapper metricMapper;
    private final DwEventMapper eventMapper;
    private final DwDailyMapper dailyMapper;
    private final DwReportMapper reportMapper;
    private final DwExportMapper exportMapper;
    private final ObjectMapper objectMapper;

    // ==================== 指标 ====================

    public PageResult<DwMetric> metricPage(String keyword, String category, int page, int size) {
        LambdaQueryWrapper<DwMetric> wrapper = new LambdaQueryWrapper<>();
        if (keyword != null && !keyword.isBlank()) {
            wrapper.and(w -> w.like(DwMetric::getMetricCode, keyword)
                    .or().like(DwMetric::getMetricName, keyword));
        }
        wrapper.eq(category != null && !category.isBlank(), DwMetric::getCategory, category)
                .orderByDesc(DwMetric::getId);
        Page<DwMetric> result = metricMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public DwMetric createMetric(Map<String, Object> req) {
        DwMetric metric = new DwMetric();
        metric.setMetricCode(str(req.get("metricCode")).trim());
        metric.setMetricName(str(req.get("metricName")));
        metric.setCategory(str(req.get("category")));
        metric.setUnit(str(req.get("unit")));
        metric.setCaliber(str(req.get("caliber")));
        metric.setSourceType(str(req.get("sourceType")));
        metric.setSourceRef(str(req.get("sourceRef")));
        metric.setAggregate(str(req.get("aggregate")));
        metric.setEnabled(intVal(req.get("enabled"), 1));
        if (metric.getMetricCode().isBlank()) {
            throw new BusinessException("指标编码不能为空");
        }
        if (metric.getMetricName().isBlank()) {
            throw new BusinessException("指标名称不能为空");
        }
        if (metricExists(metric.getMetricCode(), null)) {
            throw new BusinessException("指标编码已存在：" + metric.getMetricCode());
        }
        metricMapper.insert(metric);
        return metric;
    }

    public DwMetric updateMetric(Long id, Map<String, Object> req) {
        DwMetric metric = metricMapper.selectById(id);
        if (metric == null) {
            throw new BusinessException("指标不存在");
        }
        if (req.containsKey("metricCode")) {
            String code = str(req.get("metricCode")).trim();
            if (code.isBlank()) {
                throw new BusinessException("指标编码不能为空");
            }
            if (!code.equals(metric.getMetricCode()) && metricExists(code, id)) {
                throw new BusinessException("指标编码已存在：" + code);
            }
            metric.setMetricCode(code);
        }
        if (req.containsKey("metricName")) {
            metric.setMetricName(str(req.get("metricName")));
        }
        if (req.containsKey("category")) {
            metric.setCategory(str(req.get("category")));
        }
        if (req.containsKey("unit")) {
            metric.setUnit(str(req.get("unit")));
        }
        if (req.containsKey("caliber")) {
            metric.setCaliber(str(req.get("caliber")));
        }
        if (req.containsKey("sourceType")) {
            metric.setSourceType(str(req.get("sourceType")));
        }
        if (req.containsKey("sourceRef")) {
            metric.setSourceRef(str(req.get("sourceRef")));
        }
        if (req.containsKey("aggregate")) {
            metric.setAggregate(str(req.get("aggregate")));
        }
        if (req.containsKey("enabled")) {
            metric.setEnabled(intVal(req.get("enabled"), 1));
        }
        metricMapper.updateById(metric);
        return metric;
    }

    @Transactional
    public void deleteMetric(Long id) {
        if (metricMapper.selectById(id) == null) {
            throw new BusinessException("指标不存在");
        }
        metricMapper.deleteById(id);
    }

    private boolean metricExists(String code, Long excludeId) {
        Long count = metricMapper.selectCount(new LambdaQueryWrapper<DwMetric>()
                .eq(DwMetric::getMetricCode, code)
                .ne(excludeId != null, DwMetric::getId, excludeId));
        return count != null && count > 0;
    }

    // ==================== 事件 ====================

    /** 上报事件并对其 source_type=TRACK 的启用指标做当日预聚合。 */
    @Transactional
    public Map<String, Object> track(Map<String, Object> req) {
        String eventName = str(req.get("eventName"));
        if (eventName.isBlank()) {
            throw new BusinessException("eventName 不能为空");
        }
        String channel = str(req.get("channel"));
        String propsJson = null;
        Object props = req.get("props");
        if (props instanceof Map<?, ?> map) {
            try {
                propsJson = objectMapper.writeValueAsString(map);
            } catch (Exception e) {
                propsJson = null;
            }
            Object ch = map.get("channel");
            if (ch != null && !str(ch).isBlank()) {
                channel = str(ch);
            }
        } else if (props != null) {
            propsJson = str(props);
        }
        if (channel.isBlank()) {
            channel = DEFAULT_DIM;
        }

        DwEvent event = new DwEvent();
        event.setEventName(eventName);
        event.setUserId(toLong(req.get("userId")));
        event.setSessionId(str(req.get("sessionId")));
        event.setChannel(channel);
        event.setPropsJson(propsJson);
        event.setEventTime(parseDateTime(req.get("eventTime"), LocalDateTime.now()));
        eventMapper.insert(event);

        LocalDate statDate = event.getEventTime().toLocalDate();
        List<DwMetric> metrics = metricMapper.selectList(new LambdaQueryWrapper<DwMetric>()
                .eq(DwMetric::getSourceType, "TRACK")
                .eq(DwMetric::getEnabled, 1));
        for (DwMetric metric : metrics) {
            String targetEvent = blankToNull(metric.getSourceRef()) == null ? eventName : metric.getSourceRef();
            long count = countEvents(statDate, targetEvent, channel);
            upsertDaily(statDate, metric.getMetricCode(), DIM_CHANNEL, channel, count);
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("event", event);
        result.put("aggregatedMetrics", metrics.size());
        return result;
    }

    public PageResult<DwEvent> eventPage(String eventName, String channel, LocalDate statDate,
                                         int page, int size) {
        LambdaQueryWrapper<DwEvent> wrapper = new LambdaQueryWrapper<DwEvent>()
                .eq(eventName != null && !eventName.isBlank(), DwEvent::getEventName, eventName)
                .eq(channel != null && !channel.isBlank(), DwEvent::getChannel, channel)
                .orderByDesc(DwEvent::getId);
        if (statDate != null) {
            wrapper.ge(DwEvent::getEventTime, statDate.atStartOfDay())
                    .lt(DwEvent::getEventTime, statDate.plusDays(1));
        }
        Page<DwEvent> result = eventMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    // ==================== 聚合 ====================

    /** 重算指定日期聚合：清空该日相关指标旧数据后按事件重新统计写入 dw_daily。 */
    @Transactional
    public Map<String, Object> aggregate(Map<String, Object> req) {
        LocalDate statDate = parseDate(req.get("statDate"));
        if (statDate == null) {
            statDate = LocalDate.now();
        }
        List<String> codes = splitCodes(req.get("metricCodes"));
        List<DwMetric> metrics;
        if (codes.isEmpty()) {
            metrics = metricMapper.selectList(null);
        } else {
            metrics = metricMapper.selectList(new LambdaQueryWrapper<DwMetric>()
                    .in(DwMetric::getMetricCode, codes));
        }
        int rows = 0;
        for (DwMetric metric : metrics) {
            dailyMapper.delete(new LambdaQueryWrapper<DwDaily>()
                    .eq(DwDaily::getStatDate, statDate)
                    .eq(DwDaily::getMetricCode, metric.getMetricCode()));
            String targetEvent = blankToNull(metric.getSourceRef());
            if ("TRACK".equalsIgnoreCase(metric.getSourceType())) {
                List<DwEvent> events = eventMapper.selectList(new LambdaQueryWrapper<DwEvent>()
                        .ge(DwEvent::getEventTime, statDate.atStartOfDay())
                        .lt(DwEvent::getEventTime, statDate.plusDays(1))
                        .eq(targetEvent != null, DwEvent::getEventName, targetEvent));
                Map<String, Long> byChannel = events.stream()
                        .collect(Collectors.groupingBy(
                                e -> e.getChannel() == null ? DEFAULT_DIM : e.getChannel(),
                                Collectors.counting()));
                for (Map.Entry<String, Long> entry : byChannel.entrySet()) {
                    upsertDaily(statDate, metric.getMetricCode(), DIM_CHANNEL, entry.getKey(), entry.getValue());
                    rows++;
                }
            } else {
                long total = countEvents(statDate, targetEvent, null);
                upsertDaily(statDate, metric.getMetricCode(), DIM_TOTAL, DIM_TOTAL, total);
                rows++;
            }
        }
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("statDate", statDate.toString());
        result.put("metricCount", metrics.size());
        result.put("rows", rows);
        return result;
    }

    public PageResult<DwDaily> dailyPage(String metricCode, LocalDate statDate, String dimension,
                                         int page, int size) {
        LambdaQueryWrapper<DwDaily> wrapper = new LambdaQueryWrapper<DwDaily>()
                .eq(metricCode != null && !metricCode.isBlank(), DwDaily::getMetricCode, metricCode)
                .eq(statDate != null, DwDaily::getStatDate, statDate)
                .eq(dimension != null && !dimension.isBlank(), DwDaily::getDimension, dimension)
                .orderByDesc(DwDaily::getStatDate)
                .orderByDesc(DwDaily::getId);
        Page<DwDaily> result = dailyMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    /** 统计某日事件数，可按事件名与渠道过滤。 */
    private long countEvents(LocalDate statDate, String eventName, String channel) {
        LambdaQueryWrapper<DwEvent> wrapper = new LambdaQueryWrapper<DwEvent>()
                .ge(DwEvent::getEventTime, statDate.atStartOfDay())
                .lt(DwEvent::getEventTime, statDate.plusDays(1))
                .eq(eventName != null && !eventName.isBlank(), DwEvent::getEventName, eventName)
                .eq(channel != null && !channel.isBlank(), DwEvent::getChannel, channel);
        Long count = eventMapper.selectCount(wrapper);
        return count == null ? 0 : count;
    }

    /** 同日 + 指标 + 维度 + 维度值 存在则覆盖，否则新增。 */
    private void upsertDaily(LocalDate statDate, String metricCode, String dimension,
                             String dimValue, double value) {
        DwDaily exist = dailyMapper.selectOne(new LambdaQueryWrapper<DwDaily>()
                .eq(DwDaily::getStatDate, statDate)
                .eq(DwDaily::getMetricCode, metricCode)
                .eq(DwDaily::getDimension, dimension)
                .eq(DwDaily::getDimValue, dimValue)
                , false);
        DwDaily daily = exist != null ? exist : new DwDaily();
        daily.setStatDate(statDate);
        daily.setMetricCode(metricCode);
        daily.setDimension(dimension);
        daily.setDimValue(dimValue);
        daily.setMetricValue(value);
        if (exist == null) {
            dailyMapper.insert(daily);
        } else {
            dailyMapper.updateById(daily);
        }
    }

    // ==================== 报表 ====================

    public PageResult<DwReport> reportPage(String keyword, String reportType, int page, int size) {
        LambdaQueryWrapper<DwReport> wrapper = new LambdaQueryWrapper<DwReport>()
                .like(keyword != null && !keyword.isBlank(), DwReport::getName, keyword)
                .eq(reportType != null && !reportType.isBlank(), DwReport::getReportType, reportType)
                .orderByDesc(DwReport::getId);
        Page<DwReport> result = reportMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public DwReport createReport(Map<String, Object> req) {
        DwReport report = new DwReport();
        report.setName(str(req.get("name")));
        report.setReportType(str(req.get("reportType")));
        report.setMetricCodes(normalizeCodes(req.get("metricCodes")));
        report.setChartType(str(req.get("chartType")));
        report.setConfigJson(str(req.get("configJson")));
        if (report.getName().isBlank()) {
            throw new BusinessException("报表名称不能为空");
        }
        reportMapper.insert(report);
        return report;
    }

    public DwReport updateReport(Long id, Map<String, Object> req) {
        DwReport report = reportMapper.selectById(id);
        if (report == null) {
            throw new BusinessException("报表不存在");
        }
        if (req.containsKey("name")) {
            report.setName(str(req.get("name")));
        }
        if (req.containsKey("reportType")) {
            report.setReportType(str(req.get("reportType")));
        }
        if (req.containsKey("metricCodes")) {
            report.setMetricCodes(normalizeCodes(req.get("metricCodes")));
        }
        if (req.containsKey("chartType")) {
            report.setChartType(str(req.get("chartType")));
        }
        if (req.containsKey("configJson")) {
            report.setConfigJson(str(req.get("configJson")));
        }
        reportMapper.updateById(report);
        return report;
    }

    @Transactional
    public void deleteReport(Long id) {
        if (reportMapper.selectById(id) == null) {
            throw new BusinessException("报表不存在");
        }
        reportMapper.deleteById(id);
    }

    /** 构建报表数据：body 可含 reportId 或 metricCodes，取近 30 天。 */
    public Map<String, Object> buildReport(Map<String, Object> req) {
        List<String> codes = new ArrayList<>();
        Long reportId = toLong(req.get("reportId"));
        if (reportId != null) {
            DwReport report = reportMapper.selectById(reportId);
            if (report == null) {
                throw new BusinessException("报表不存在");
            }
            codes.addAll(splitCodes(report.getMetricCodes()));
        }
        codes.addAll(splitCodes(req.get("metricCodes")));
        List<String> distinctCodes = codes.stream().filter(c -> !c.isBlank()).distinct().toList();

        LocalDate end = LocalDate.now();
        LocalDate start = end.minusDays(REPORT_DAYS - 1L);
        List<Map<String, Object>> items = new ArrayList<>();
        for (String code : distinctCodes) {
            DwMetric metric = metricMapper.selectOne(new LambdaQueryWrapper<DwMetric>()
                    .eq(DwMetric::getMetricCode, code)
                    , false);
            List<DwDaily> dailies = dailyMapper.selectList(new LambdaQueryWrapper<DwDaily>()
                    .eq(DwDaily::getMetricCode, code)
                    .ge(DwDaily::getStatDate, start)
                    .le(DwDaily::getStatDate, end));
            Map<LocalDate, Double> byDate = new TreeMap<>();
            for (DwDaily daily : dailies) {
                byDate.merge(daily.getStatDate(),
                        daily.getMetricValue() == null ? 0 : daily.getMetricValue(), Double::sum);
            }
            List<Map<String, Object>> points = new ArrayList<>();
            for (Map.Entry<LocalDate, Double> entry : byDate.entrySet()) {
                Map<String, Object> point = new LinkedHashMap<>();
                point.put("date", entry.getKey().toString());
                point.put("value", entry.getValue());
                points.add(point);
            }
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("metricCode", code);
            item.put("metricName", metric == null ? code : metric.getMetricName());
            item.put("points", points);
            items.add(item);
        }
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("items", items);
        return result;
    }

    // ==================== 导出 ====================

    /** 构建报表结果写 JSON 到 data/export/，回写 dw_export 记录。 */
    @Transactional
    public DwExport export(Map<String, Object> req) {
        Map<String, Object> report = buildReport(req);
        List<Map<String, Object>> items = castItems(report.get("items"));
        long rowCount = 0;
        for (Map<String, Object> item : items) {
            Object points = item.get("points");
            if (points instanceof List<?> list) {
                rowCount += list.size();
            }
        }
        String fileName = "export_" + System.currentTimeMillis() + ".json";
        Path dir = Paths.get("data", "export");
        try {
            Files.createDirectories(dir);
            Path target = dir.resolve(fileName);
            objectMapper.writerWithDefaultPrettyPrinter().writeValue(target.toFile(), report);

            DwExport export = new DwExport();
            export.setReportId(toLong(req.get("reportId")));
            export.setUserId(SecurityUtils.current().id());
            export.setFileName(fileName);
            export.setFilePath(target.toAbsolutePath().toString());
            export.setRowCount((int) rowCount);
            export.setStatus("SUCCESS");
            exportMapper.insert(export);
            return export;
        } catch (IOException e) {
            throw new BusinessException("导出文件写入失败：" + e.getMessage());
        }
    }

    public PageResult<DwExport> exportPage(Long reportId, int page, int size) {
        LambdaQueryWrapper<DwExport> wrapper = new LambdaQueryWrapper<DwExport>()
                .eq(reportId != null, DwExport::getReportId, reportId)
                .orderByDesc(DwExport::getId);
        Page<DwExport> result = exportMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    // ==================== 概览 ====================

    public Map<String, Object> overview() {
        LocalDate today = LocalDate.now();
        long todayEvents = countEvents(today, null, null);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("metricCount", safeCount(metricMapper.selectCount(null)));
        result.put("eventCount", safeCount(eventMapper.selectCount(null)));
        result.put("todayEventCount", todayEvents);
        result.put("dailyCount", safeCount(dailyMapper.selectCount(null)));
        result.put("reportCount", safeCount(reportMapper.selectCount(null)));
        return result;
    }

    // ==================== 工具 ====================

    private static long safeCount(Long count) {
        return count == null ? 0 : count;
    }

    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> castItems(Object items) {
        if (items instanceof List<?> list) {
            return (List<Map<String, Object>>) list;
        }
        return new ArrayList<>();
    }

    /** metricCodes 支持数组或逗号分隔字符串，统一为去空列表。 */
    private static List<String> splitCodes(Object o) {
        List<String> codes = new ArrayList<>();
        if (o == null) {
            return codes;
        }
        if (o instanceof List<?> list) {
            for (Object item : list) {
                String code = str(item).trim();
                if (!code.isBlank()) {
                    codes.add(code);
                }
            }
        } else {
            for (String part : str(o).split(",")) {
                String code = part.trim();
                if (!code.isBlank()) {
                    codes.add(code);
                }
            }
        }
        return codes;
    }

    private static String normalizeCodes(Object o) {
        return String.join(",", splitCodes(o));
    }

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }

    private static String blankToNull(String s) {
        return s == null || s.isBlank() ? null : s;
    }

    private static Long toLong(Object o) {
        if (o == null || str(o).isBlank()) {
            return null;
        }
        if (o instanceof Number n) {
            return n.longValue();
        }
        return Long.parseLong(str(o).trim());
    }

    private static int intVal(Object o, int def) {
        if (o == null || str(o).isBlank()) {
            return def;
        }
        if (o instanceof Boolean b) {
            return b ? 1 : 0;
        }
        if (o instanceof Number n) {
            return n.intValue();
        }
        return (int) Double.parseDouble(str(o).trim());
    }

    private static LocalDate parseDate(Object o) {
        if (o == null || str(o).isBlank()) {
            return null;
        }
        return LocalDate.parse(str(o).trim());
    }

    private static LocalDateTime parseDateTime(Object o, LocalDateTime def) {
        if (o == null || str(o).isBlank()) {
            return def;
        }
        String s = str(o).trim();
        try {
            return LocalDateTime.parse(s);
        } catch (Exception e) {
            try {
                return LocalDate.parse(s).atStartOfDay();
            } catch (Exception ex) {
                return def;
            }
        }
    }
}