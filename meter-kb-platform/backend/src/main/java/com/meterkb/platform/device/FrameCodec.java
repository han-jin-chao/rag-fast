package com.meterkb.platform.device;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.zip.CRC32;

/**
 * 报文组帧 / 解析引擎。
 *
 * <p>协议 spec 由设备说明书解析得到，描述一帧报文的字段布局：
 * <pre>
 * {
 *   "name": "Modbus RTU 读保持寄存器",
 *   "transport": "SERIAL",
 *   "endian": "big",
 *   "request": [
 *     {"name":"slave","label":"从站地址","offset":0,"length":1,"type":"uint8","defaultValue":1},
 *     {"name":"func","label":"功能码","offset":1,"length":1,"type":"uint8","defaultValue":3},
 *     {"name":"startAddr","label":"起始地址","offset":2,"length":2,"type":"uint16","defaultValue":0},
 *     {"name":"count","label":"寄存器数量","offset":4,"length":2,"type":"uint16","defaultValue":2},
 *     {"name":"crc","label":"CRC16","offset":6,"length":2,"type":"crc16_modbus"}
 *   ],
 *   "response": [ ... ]
 * }
 * </pre>
 *
 * <p>支持的字段类型：uint8/int8/uint16/int16/uint32/int32/uint64/int64/float32/float64、
 * hex/bytes（原始字节）、string/ascii、crc16_modbus/crc16_ccitt/crc32/sum8/sum16（校验，自动定位到帧尾）。
 * 动态长度用 {@code lengthFrom}（取另一字段的值作为长度）或 {@code toEnd}（取到帧尾）。
 */
public final class FrameCodec {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private FrameCodec() {
    }

    // ==================== 模型 ====================

    public static class Field {
        public String name;
        public String label;
        public Integer offset;
        public Integer length;
        public String type;
        public String lengthFrom;
        public Boolean toEnd;
        public Object defaultValue;
        public String unit;
        public String desc;
    }

    public static class Spec {
        public String name;
        public String transport;
        public String endian;
        public String description;
        public List<Field> request = new ArrayList<>();
        public List<Field> response = new ArrayList<>();

        public boolean littleEndian() {
            return "little".equalsIgnoreCase(endian) || "le".equalsIgnoreCase(endian);
        }
    }

    public static class FieldView {
        public String name;
        public String label;
        public int offset;
        public int length;
        public String type;
        public String valueHex;
        public String valueText;
        public Boolean checksum;
        public Boolean checksumValid;
        public String unit;
        public String desc;
    }

    public static class BuildResult {
        public String hex;
        public List<FieldView> fields = new ArrayList<>();
        public List<String> warnings = new ArrayList<>();
    }

    public static class ParseResult {
        public List<FieldView> fields = new ArrayList<>();
        public List<String> errors = new ArrayList<>();
        public List<String> warnings = new ArrayList<>();
        public boolean valid;
    }

    // ==================== spec 解析 ====================

    public static Spec parseSpec(String json) throws Exception {
        JsonNode root = MAPPER.readTree(json);
        Spec spec = new Spec();
        spec.name = text(root, "name");
        spec.transport = text(root, "transport");
        spec.endian = text(root, "endian");
        spec.description = text(root, "description");
        spec.request = parseFields(root.get("request"));
        spec.response = parseFields(root.get("response"));
        if (spec.transport == null) {
            spec.transport = "SERIAL";
        }
        if (spec.endian == null) {
            spec.endian = "big";
        }
        return spec;
    }

    private static List<Field> parseFields(JsonNode arr) {
        List<Field> list = new ArrayList<>();
        if (arr == null || !arr.isArray()) {
            return list;
        }
        for (JsonNode n : arr) {
            Field f = new Field();
            f.name = text(n, "name");
            f.label = text(n, "label");
            f.type = text(n, "type");
            f.lengthFrom = text(n, "lengthFrom");
            f.unit = text(n, "unit");
            f.desc = text(n, "desc");
            JsonNode off = n.get("offset");
            if (off != null && off.isNumber()) {
                f.offset = off.asInt();
            }
            JsonNode len = n.get("length");
            if (len != null && len.isNumber()) {
                f.length = len.asInt();
            }
            JsonNode te = n.get("toEnd");
            f.toEnd = te != null && te.asBoolean(false);
            JsonNode def = n.get("defaultValue");
            if (def != null && !def.isNull()) {
                f.defaultValue = MAPPER.convertValue(def, Object.class);
            }
            list.add(f);
        }
        return list;
    }

    private static String text(JsonNode n, String key) {
        if (n == null) {
            return null;
        }
        JsonNode v = n.get(key);
        return v == null || v.isNull() ? null : v.asText();
    }

    /** 校验 spec 是否可被引擎使用，返回错误列表（空表示可用） */
    public static List<String> validateSpec(Spec spec) {
        List<String> errors = new ArrayList<>();
        if (spec.name == null || spec.name.isBlank()) {
            errors.add("协议名称为空");
        }
        errors.addAll(validateFields(spec.request, "request"));
        errors.addAll(validateFields(spec.response, "response"));
        return errors;
    }

    private static List<String> validateFields(List<Field> fields, String section) {
        List<String> errors = new ArrayList<>();
        if (fields.isEmpty()) {
            errors.add(section + " 字段为空");
            return errors;
        }
        for (int i = 0; i < fields.size(); i++) {
            Field f = fields.get(i);
            String where = section + "[" + i + "](" + (f.name == null ? "?" : f.name) + ") ";
            if (f.name == null || f.name.isBlank()) {
                errors.add(where + "字段名为空");
            }
            if (f.type == null || f.type.isBlank()) {
                errors.add(where + "类型为空");
            } else if (!isKnownType(f.type)) {
                errors.add(where + "未知类型 " + f.type);
            }
            if (isChecksum(f.type)) {
                continue;
            }
            String ref = f.lengthFrom == null ? "" : f.lengthFrom.trim();
            boolean hasRef = !ref.isEmpty();
            if (!Boolean.TRUE.equals(f.toEnd) && !hasRef && (f.length == null || f.length <= 0)) {
                errors.add(where + "缺少长度（length / lengthFrom / toEnd）");
            }
            if (hasRef && fields.stream().noneMatch(x -> ref.equals(x.name))) {
                errors.add(where + "lengthFrom 引用了不存在的字段 " + ref);
            }
        }
        return errors;
    }

    // ==================== 组帧 ====================

    public static BuildResult build(Spec spec, String section, Map<String, Object> params) {
        BuildResult result = new BuildResult();
        List<Field> fields = "response".equalsIgnoreCase(section) ? spec.response : spec.request;
        ByteOrder order = spec.littleEndian() ? ByteOrder.LITTLE_ENDIAN : ByteOrder.BIG_ENDIAN;
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        Map<String, Object> values = new HashMap<>();
        if (params != null) {
            params.forEach((k, v) -> values.put(k, v == null ? null : v));
        }
        int pos = 0;
        for (Field f : fields) {
            int targetOffset = f.offset == null ? pos : f.offset;
            if (targetOffset < pos) {
                result.warnings.add("字段 " + f.name + " 的 offset(" + targetOffset + ") 与已写入位置(" + pos + ")重叠，按顺序写入");
                targetOffset = pos;
            }
            while (pos < targetOffset) {
                out.write(0);
                pos++;
            }
            if (isChecksum(f.type)) {
                byte[] crc = checksum(f.type, out.toByteArray());
                int start = pos;
                out.write(crc, 0, crc.length);
                pos += crc.length;
                FieldView v = baseView(f, start, crc.length);
                v.valueHex = hex(crc);
                v.valueText = hex(crc);
                v.checksum = true;
                v.checksumValid = true;
                result.fields.add(v);
                continue;
            }
            Object value = values.containsKey(f.name) ? values.get(f.name) : f.defaultValue;
            if (Boolean.TRUE.equals(f.toEnd)) {
                byte[] raw = toBytes(value);
                int start = pos;
                out.write(raw, 0, raw.length);
                pos += raw.length;
                FieldView v = baseView(f, start, raw.length);
                v.valueHex = hex(raw);
                v.valueText = hex(raw);
                result.fields.add(v);
                continue;
            }
            int len = resolveLength(f, values);
            if (len < 0) {
                result.warnings.add("字段 " + f.name + " 长度为负，按 1 处理");
                len = 1;
            }
            byte[] encoded = encode(f.type, value, len, order);
            int start = pos;
            out.write(encoded, 0, encoded.length);
            pos += encoded.length;
            values.put(f.name, value);
            FieldView v = baseView(f, start, encoded.length);
            v.valueHex = hex(encoded);
            v.valueText = describeValue(f.type, value);
            result.fields.add(v);
        }
        result.hex = hex(out.toByteArray());
        return result;
    }

    // ==================== 解析 ====================

    public static ParseResult parse(Spec spec, String section, String hex) {
        ParseResult result = new ParseResult();
        List<Field> fields = "response".equalsIgnoreCase(section) ? spec.response : spec.request;
        byte[] data;
        try {
            data = parseHex(hex);
        } catch (IllegalArgumentException e) {
            result.errors.add("报文十六进制格式非法：" + e.getMessage());
            return result;
        }
        if (data.length == 0) {
            result.errors.add("报文为空");
            return result;
        }
        ByteOrder order = spec.littleEndian() ? ByteOrder.LITTLE_ENDIAN : ByteOrder.BIG_ENDIAN;
        Map<String, Object> decoded = new LinkedHashMap<>();
        int pos = 0;
        boolean allChecksumOk = true;
        for (Field f : fields) {
            int targetOffset = f.offset == null ? pos : f.offset;
            if (targetOffset > data.length) {
                result.errors.add("字段 " + f.name + " 的 offset(" + targetOffset + ") 超出报文长度 " + data.length);
                break;
            }
            if (targetOffset < pos) {
                targetOffset = pos;
            }
            if (targetOffset > pos) {
                FieldView gap = new FieldView();
                gap.name = "_gap";
                gap.label = "保留字节";
                gap.offset = pos;
                gap.length = targetOffset - pos;
                gap.type = "hex";
                gap.valueHex = hex(slice(data, pos, targetOffset - pos));
                gap.valueText = gap.valueHex;
                result.fields.add(gap);
                pos = targetOffset;
            }
            if (isChecksum(f.type)) {
                int len = checksumLength(f.type);
                if (pos + len > data.length) {
                    result.errors.add("校验字段 " + f.name + " 需要 " + len + " 字节，报文仅剩 " + (data.length - pos));
                    break;
                }
                byte[] got = slice(data, pos, len);
                byte[] expected = checksum(f.type, slice(data, 0, pos));
                boolean ok = java.util.Arrays.equals(got, expected);
                allChecksumOk &= ok;
                FieldView v = baseView(f, pos, len);
                v.valueHex = hex(got);
                v.valueText = hex(got);
                v.checksum = true;
                v.checksumValid = ok;
                if (!ok) {
                    result.warnings.add("校验 " + f.name + " 不匹配：收到 " + hex(got) + "，应为 " + hex(expected));
                }
                result.fields.add(v);
                pos += len;
                continue;
            }
            int len;
            if (Boolean.TRUE.equals(f.toEnd)) {
                len = data.length - pos;
            } else if (f.lengthFrom != null && !f.lengthFrom.isBlank()) {
                Object ref = decoded.get(f.lengthFrom.trim());
                len = ref instanceof Number n ? n.intValue() : -1;
                if (len < 0) {
                    result.errors.add("无法从字段 " + f.lengthFrom + " 推导 " + f.name + " 的长度");
                    break;
                }
            } else {
                len = f.length == null ? 0 : f.length;
            }
            if (len < 0 || pos + len > data.length) {
                result.errors.add("字段 " + f.name + " 需要 " + len + " 字节，报文仅剩 " + (data.length - pos));
                break;
            }
            byte[] raw = slice(data, pos, len);
            Object value = decode(f.type, raw, order);
            decoded.put(f.name, value);
            FieldView v = baseView(f, pos, len);
            v.valueHex = hex(raw);
            v.valueText = describeValue(f.type, value);
            result.fields.add(v);
            pos += len;
        }
        if (pos < data.length && result.errors.isEmpty()) {
            result.warnings.add("报文尾部还有 " + (data.length - pos) + " 字节未被协议定义覆盖");
        }
        result.valid = result.errors.isEmpty() && allChecksumOk;
        return result;
    }

    // ==================== 字段视图（供前端渲染表单） ====================

    public static List<FieldView> fieldViews(Spec spec, String section) {
        List<Field> fields = "response".equalsIgnoreCase(section) ? spec.response : spec.request;
        List<FieldView> views = new ArrayList<>();
        // 累积前面字段的默认值，供 lengthFrom 推导动态长度（如 data 长度取自 byteCount）
        Map<String, Object> values = new HashMap<>();
        int pos = 0;
        for (Field f : fields) {
            int len;
            if (isChecksum(f.type)) {
                len = checksumLength(f.type);
            } else if (Boolean.TRUE.equals(f.toEnd)) {
                len = -1;
            } else if (f.lengthFrom != null && !f.lengthFrom.isBlank()) {
                Object ref = values.get(f.lengthFrom.trim());
                if (ref instanceof Number n) {
                    len = n.intValue();
                } else if (ref != null) {
                    try {
                        len = Integer.parseInt(String.valueOf(ref).trim());
                    } catch (NumberFormatException e) {
                        len = 0;
                    }
                } else {
                    len = 0;
                }
            } else {
                len = f.length == null ? -1 : f.length;
            }
            // 校验字段与 toEnd 字段必须落在累积位置末尾：历史协议数据里 crc 常写死 offset:0，
            // 直接采用会让字段视图的偏移整体归零，故这两类字段忽略显式 offset。
            if (f.offset != null && !isChecksum(f.type) && !Boolean.TRUE.equals(f.toEnd)) {
                pos = f.offset;
            }
            FieldView v = baseView(f, pos, len);
            v.valueText = f.defaultValue == null ? "" : String.valueOf(f.defaultValue);
            views.add(v);
            if (len > 0) {
                pos += len;
            }
            if (f.defaultValue != null) {
                values.put(f.name, f.defaultValue);
            }
        }
        return views;
    }

    private static FieldView baseView(Field f, int offset, int length) {
        FieldView v = new FieldView();
        v.name = f.name;
        v.label = f.label == null ? f.name : f.label;
        v.offset = offset;
        v.length = length;
        v.type = f.type;
        v.unit = f.unit;
        v.desc = f.desc;
        v.checksum = isChecksum(f.type);
        return v;
    }

    // ==================== 编解码基础 ====================

    private static int resolveLength(Field f, Map<String, Object> values) {
        if (Boolean.TRUE.equals(f.toEnd)) {
            return -1;
        }
        if (f.lengthFrom != null && !f.lengthFrom.isBlank()) {
            Object ref = values.get(f.lengthFrom.trim());
            if (ref instanceof Number n) {
                return n.intValue();
            }
            if (ref != null) {
                return Integer.parseInt(String.valueOf(ref).trim());
            }
            return 0;
        }
        if (f.length != null) {
            return f.length;
        }
        return 1;
    }

    private static boolean isKnownType(String type) {
        if (type == null) {
            return false;
        }
        return switch (type.toLowerCase()) {
            case "uint8", "int8", "uint16", "int16", "uint32", "int32", "uint64", "int64",
                 "float32", "float64", "hex", "bytes", "string", "ascii",
                 "crc16_modbus", "crc16_ccitt", "crc16_xmodem", "crc32", "sum8", "sum16" -> true;
            default -> false;
        };
    }

    private static boolean isChecksum(String type) {
        if (type == null) {
            return false;
        }
        String t = type.toLowerCase();
        return t.startsWith("crc") || t.startsWith("sum");
    }

    private static int checksumLength(String type) {
        return switch (type.toLowerCase()) {
            case "sum8" -> 1;
            case "crc32" -> 4;
            case "crc16_modbus", "crc16_ccitt", "crc16_xmodem", "sum16" -> 2;
            default -> 2;
        };
    }

    private static byte[] encode(String type, Object value, int length, ByteOrder order) {
        switch (type.toLowerCase()) {
            case "uint8", "int8" -> {
                return new byte[]{(byte) toLong(value)};
            }
            case "uint16", "int16" -> {
                return order(new byte[2], order).putShort((short) toLong(value)).array();
            }
            case "uint32", "int32" -> {
                return order(new byte[4], order).putInt((int) toLong(value)).array();
            }
            case "uint64", "int64" -> {
                return order(new byte[8], order).putLong(toLong(value)).array();
            }
            case "float32" -> {
                return order(new byte[4], order).putFloat(toFloat(value)).array();
            }
            case "float64" -> {
                return order(new byte[8], order).putDouble(toDouble(value)).array();
            }
            case "hex", "bytes" -> {
                byte[] raw = toBytes(value);
                return fit(raw, length);
            }
            case "string", "ascii" -> {
                String s = value == null ? "" : String.valueOf(value);
                return fit(s.getBytes(StandardCharsets.US_ASCII), length);
            }
            default -> {
                return new byte[length];
            }
        }
    }

    private static Object decode(String type, byte[] raw, ByteOrder order) {
        switch (type.toLowerCase()) {
            case "uint8" -> {
                return raw[0] & 0xFF;
            }
            case "int8" -> {
                return raw[0];
            }
            case "uint16" -> {
                return order(raw, order).getShort() & 0xFFFF;
            }
            case "int16" -> {
                return order(raw, order).getShort();
            }
            case "uint32" -> {
                return order(raw, order).getInt() & 0xFFFFFFFFL;
            }
            case "int32" -> {
                return order(raw, order).getInt();
            }
            case "uint64", "int64" -> {
                return order(raw, order).getLong();
            }
            case "float32" -> {
                return order(raw, order).getFloat();
            }
            case "float64" -> {
                return order(raw, order).getDouble();
            }
            case "hex", "bytes" -> {
                return hex(raw);
            }
            case "string", "ascii" -> {
                return new String(raw, StandardCharsets.US_ASCII).trim();
            }
            default -> {
                return hex(raw);
            }
        }
    }

    private static String describeValue(String type, Object value) {
        if (value == null) {
            return "";
        }
        if ("hex".equalsIgnoreCase(type) || "bytes".equalsIgnoreCase(type)) {
            return hex(parseHexQuiet(String.valueOf(value)));
        }
        if (value instanceof Float f) {
            return String.valueOf(f);
        }
        if (value instanceof Double d) {
            return String.valueOf(d);
        }
        return String.valueOf(value);
    }

    private static ByteBuffer order(byte[] buf, ByteOrder order) {
        return ByteBuffer.wrap(buf).order(order);
    }

    private static byte[] fit(byte[] raw, int length) {
        if (length <= 0) {
            return raw;
        }
        byte[] out = new byte[length];
        int n = Math.min(raw.length, length);
        System.arraycopy(raw, 0, out, 0, n);
        return out;
    }

    private static long toLong(Object value) {
        if (value == null) {
            return 0;
        }
        if (value instanceof Number n) {
            return n.longValue();
        }
        String s = String.valueOf(value).trim();
        if (s.isEmpty()) {
            return 0;
        }
        if (s.startsWith("0x") || s.startsWith("0X")) {
            return Long.parseUnsignedLong(s.substring(2), 16);
        }
        return Long.parseLong(s);
    }

    private static float toFloat(Object value) {
        if (value instanceof Number n) {
            return n.floatValue();
        }
        return Float.parseFloat(String.valueOf(value).trim());
    }

    private static double toDouble(Object value) {
        if (value instanceof Number n) {
            return n.doubleValue();
        }
        return Double.parseDouble(String.valueOf(value).trim());
    }

    private static byte[] toBytes(Object value) {
        if (value == null) {
            return new byte[0];
        }
        return parseHexQuiet(String.valueOf(value));
    }

    // ==================== 校验算法 ====================

    private static byte[] checksum(String type, byte[] data) {
        switch (type.toLowerCase()) {
            case "crc16_modbus" -> {
                int crc = crc16Modbus(data);
                // Modbus 低字节在前
                return new byte[]{(byte) (crc & 0xFF), (byte) ((crc >> 8) & 0xFF)};
            }
            case "crc16_ccitt", "crc16_xmodem" -> {
                int crc = crc16Ccitt(data);
                return new byte[]{(byte) ((crc >> 8) & 0xFF), (byte) (crc & 0xFF)};
            }
            case "crc32" -> {
                CRC32 c = new CRC32();
                c.update(data);
                long v = c.getValue();
                return new byte[]{(byte) ((v >> 24) & 0xFF), (byte) ((v >> 16) & 0xFF),
                        (byte) ((v >> 8) & 0xFF), (byte) (v & 0xFF)};
            }
            case "sum8" -> {
                int s = 0;
                for (byte b : data) {
                    s += b & 0xFF;
                }
                return new byte[]{(byte) (s & 0xFF)};
            }
            case "sum16" -> {
                int s = 0;
                for (byte b : data) {
                    s += b & 0xFF;
                }
                return new byte[]{(byte) ((s >> 8) & 0xFF), (byte) (s & 0xFF)};
            }
            default -> {
                return new byte[2];
            }
        }
    }

    static int crc16Modbus(byte[] data) {
        int crc = 0xFFFF;
        for (byte b : data) {
            crc ^= (b & 0xFF);
            for (int i = 0; i < 8; i++) {
                if ((crc & 0x0001) != 0) {
                    crc = (crc >> 1) ^ 0xA001;
                } else {
                    crc >>= 1;
                }
            }
        }
        return crc & 0xFFFF;
    }

    private static int crc16Ccitt(byte[] data) {
        int crc = 0x0000;
        for (byte b : data) {
            crc ^= ((b & 0xFF) << 8);
            for (int i = 0; i < 8; i++) {
                if ((crc & 0x8000) != 0) {
                    crc = ((crc << 1) ^ 0x1021) & 0xFFFF;
                } else {
                    crc = (crc << 1) & 0xFFFF;
                }
            }
        }
        return crc & 0xFFFF;
    }

    // ==================== 十六进制工具 ====================

    public static String hex(byte[] data) {
        StringBuilder sb = new StringBuilder(data.length * 2);
        for (byte b : data) {
            sb.append(Character.forDigit((b >> 4) & 0xF, 16));
            sb.append(Character.forDigit(b & 0xF, 16));
        }
        return sb.toString().toUpperCase();
    }

    public static byte[] parseHex(String s) {
        if (s == null) {
            throw new IllegalArgumentException("null");
        }
        String cleaned = s.replaceAll("\\s+", "").replace("0x", "").replace("0X", "");
        if (cleaned.length() % 2 != 0) {
            throw new IllegalArgumentException("长度不是偶数");
        }
        if (!cleaned.matches("[0-9a-fA-F]*")) {
            throw new IllegalArgumentException("包含非十六进制字符");
        }
        return parseHexQuiet(cleaned);
    }

    public static byte[] parseHexQuiet(String s) {
        String cleaned = s.replaceAll("\\s+", "").replace("0x", "").replace("0X", "");
        int len = cleaned.length() / 2;
        byte[] out = new byte[len];
        for (int i = 0; i < len; i++) {
            out[i] = (byte) Integer.parseInt(cleaned.substring(i * 2, i * 2 + 2), 16);
        }
        return out;
    }

    private static byte[] slice(byte[] data, int offset, int length) {
        byte[] out = new byte[length];
        System.arraycopy(data, offset, out, 0, Math.min(length, data.length - offset));
        return out;
    }
}
