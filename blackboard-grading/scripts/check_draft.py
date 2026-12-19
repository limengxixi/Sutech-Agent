"""Check the structure and arithmetic of an advisory, de-identified local example."""
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from check_queue import require, label, pairs, scope


def get_doc(path):
    with Path(path).open(encoding="utf-8-sig") as f:
        return json.load(f, parse_float=Decimal, object_pairs_hook=pairs)


def points(x):
    require(type(x) in (int, Decimal), "分数应为 JSON 数值")
    value = Decimal(x)
    require(value.is_finite() and 0 <= value < 10**12 and value.as_tuple().exponent >= -8,
            "分值为负、非有限数或超出脚本精度范围")
    return value


def indexed(rows):
    require(isinstance(rows, list) and rows, "未提供评分点")
    data = {}
    for row in rows:
        key = label(row["id"])
        require(key not in data, "评分点重复")
        data[key] = row
    return data


def validate(rubric, draft):
    require(rubric["schema"] == "bb-rubric/1" and draft["schema"] == "bb-draft/1", "文件版本不符")
    require(scope(rubric) == scope(draft), "非同一站点、课程或学期")
    for field in ("content_id", "task_version", "rubric_version"):
        require(label(rubric[field]) == label(draft[field]), "题面或评分表版本不匹配")
    require(rubric["confirmed"] is True, "尚未确认评分表")
    label(draft["sample_key"])
    require(type(draft["materials_complete"]) is bool, "未核实材料完整性")
    maximum = points(rubric["max_points"])
    rules = indexed(rubric["criteria"])
    marks = indexed(draft["marks"])
    require(marks.keys() == rules.keys(), "评分点有遗漏或多余")
    require(maximum > 0 and sum(points(rule["max"]) for rule in rules.values()) == maximum,
            "分项上限之和与题目满分不符")
    review = [] if draft["materials_complete"] else ["材料未齐"]
    partial = Decimal(0)
    scheme = rubric.get("scheme", "points")
    require(scheme in ("points", "report_80_20"), "不支持该换算方式")
    caps = {"work": Decimal(0), "care": Decimal(0)}
    earned = caps.copy()
    for key, rule in rules.items():
        label(rule["condition"])
        upper = points(rule["max"])
        require(upper > 0, "分项上限必须为正")
        if scheme == "report_80_20":
            require(rule["group"] in caps, "请区分有效工作量和完成细致程度")
            caps[rule["group"]] += upper
        mark = marks[key]
        label(mark["location"])
        label(mark["reason"])
        if mark["points"] is None:
            review.append(key)
            continue
        value = points(mark["points"])
        require(value <= upper, "单项越界 " + key)
        partial += value
        if scheme == "report_80_20":
            earned[rule["group"]] += value
    raw = None if review else str(partial)
    if draft.get("reported_raw") is not None:
        require(raw is not None and points(draft["reported_raw"]) == partial, "草稿总分有误或材料待复核")
    late = draft["late_status"]
    require(late in ("clear", "review", "ignored", "unknown"), "未知的逾期状态")
    if late in ("review", "unknown"):
        review.append("单列时限复核，保留内容原分")
    scaled = None
    group_points = None
    if scheme == "report_80_20":
        require(caps == {"work": 80, "care": 20}, "报告权重应为 80 和 20，不能重复加权")
        group_points = {k: str(v) for k,v in earned.items()}
        if rubric.get("platform_max") is None:
            review.append("待核平台满分")
        else:
            platform_max = points(rubric["platform_max"])
            require(platform_max > 0, "平台满分应大于零")
            if raw is not None:
                scaled = format(partial * platform_max / Decimal(100), "f")
    return {"sample_key": draft["sample_key"], "known_subtotal": str(partial),
            "raw_draft": raw, "max_points": str(maximum), "review": review,
            "known_by_group": group_points, "scaled_unrounded": scaled,
            "late_status": late, "requires_teacher": True, "write_enabled": False}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python -X utf8 check_draft.py rubric.json draft.json")
    try:
        output = validate(get_doc(sys.argv[1]), get_doc(sys.argv[2]))
        print(json.dumps(output, ensure_ascii=False, indent=2))
    except (KeyError, TypeError, ValueError, InvalidOperation, AttributeError, OSError) as exc:
        sys.exit("未产生有效草稿。 " + str(exc))
    sys.exit(2 if output["review"] else 0)
