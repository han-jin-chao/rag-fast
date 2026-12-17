"""电表检定常用计算：相对误差与准确度等级合格判定（规则计算，不依赖模型）。"""

# 参比条件下基本误差限（%），依据 JJG 596 / GB/T 17215 系列简化整理
ACCURACY_LIMITS = {
    "0.2S": 0.2,
    "0.5S": 0.5,
    "0.2": 0.2,
    "0.5": 0.5,
    "1.0": 1.0,
    "1": 1.0,
    "2.0": 2.0,
    "2": 2.0,
}


def calc_meter_error(
    standard_value: float, tested_value: float, accuracy_class: str = "1.0"
) -> str:
    """计算相对误差并判定是否超差。

    standard_value: 标准表折算出的电量/示值
    tested_value:   被检表电量/示值
    accuracy_class: 准确度等级（0.2S / 0.5S / 0.2 / 0.5 / 1.0 / 2.0）
    """
    try:
        s = float(standard_value)
        t = float(tested_value)
    except (TypeError, ValueError):
        return "计算失败：standard_value 与 tested_value 必须是数字。"
    if s == 0:
        return "计算失败：标准表折算值不能为 0。"

    err = (t - s) / s * 100
    key = str(accuracy_class).strip().upper()
    limit = ACCURACY_LIMITS.get(key)
    lines = [
        "【电表相对误差计算】",
        f"- 标准表折算值 S = {s:g}，被检表示值 M = {t:g}",
        f"- 相对误差 γ = (M − S) / S × 100% = {err:+.3f}%",
    ]
    if limit is None:
        lines.append(
            f"- 未识别的准确度等级 {accuracy_class!r}，无法判定（支持 0.2S/0.5S/0.2/0.5/1.0/2.0）"
        )
    else:
        verdict = "合格" if abs(err) <= limit else "不合格（超差）"
        lines.append(f"- 准确度等级 {key} 基本误差限 ±{limit:g}%，判定：{verdict}")
        if key.endswith("S"):
            lines.append(
                "- 注：S 级表不同负载电流点的误差限不同，此处按参比条件基本误差限判定，"
                "现场检定请按对应负载点限值复核。"
            )
    return "\n".join(lines)
