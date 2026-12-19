"""Validate local, aggregate Blackboard discovery data. Standard library, no network."""
import json
from datetime import date
from pathlib import Path
import sys
import unicodedata


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def label(value):
    require(isinstance(value, str) and value.strip(), "缺少标识或标题")
    return " ".join(unicodedata.normalize("NFC", value).replace("\u3000", " ").split())


def pairs(entries):
    result = {}
    for key, val in entries:
        require(key not in result, "JSON 中出现重复字段")
        result[key] = val
    return result


def load(path):
    with Path(path).open(encoding="utf-8-sig") as fp:
        return json.load(fp, object_pairs_hook=pairs)


def scope(x):
    return tuple(label(x[k]) for k in ("site", "course_id", "term"))


def amount(x):
    require(type(x) is int and x >= 0, "条数必须为非负整数")
    return x


def check(doc):
    require(doc["schema"] == "bb-inventory/1", "清单版本不支持")
    q, cat = doc["queue"], doc["catalog"]
    ctx = scope(q)
    require(ctx == scope(cat), "两个页面的站点、课程或学期不一致")
    require(q["pages_complete"] is True and cat["complete"] is True, "盘点未完成，先补齐页面")
    require(q["counting_only"] is True, "先排除不计分尝试")
    require(isinstance(q["groups"], list) and isinstance(cat["items"], list), "分组或条目不是数组")
    declared = amount(q["reported_total"])
    policy = doc.get("policy", {})
    if policy:
        require(scope(policy) == ctx, "课程与例外规则的适用范围不一致")
    require(policy.get("default", "review_keep_raw") == "review_keep_raw", "只支持保留原分并单列复核")
    entries, by_title, used = {}, {}, set()
    for item in cat["items"]:
        key = label(item["content_id"])
        require(key not in entries, "内容标识重复，先核对抓取与分页")
        title = label(item["title"])
        require(item["kind"] in ("file", "assignment", "other"), "条目类型无法识别")
        require(type(item.get("hidden", False)) is bool, "隐藏状态有误")
        require(isinstance(item.get("files", []), list), "附件清单应为数组")
        for file in item.get("files", []):
            label(file)
        entries[key] = item
        if item["kind"] == "assignment":
            by_title.setdefault(title, []).append(key)

    exempt = set()
    for rule in policy.get("ignore_late", []):
        key = label(rule["content_id"])
        require(key not in exempt, "重复例外")
        require(key in entries and entries[key]["kind"] == "assignment", "例外找不到对应作业")
        require(label(rule["title"]) == label(entries[key]["title"]), "例外标题变化，重新确认")
        label(rule["reason"])
        exempt.add(key)

    totals = dict(attempts=0, matched=0, unresolved=0, flagged=0, ignored=0, review=0)
    rows, seen = [], set()
    for group in q["groups"]:
        title = label(group["title"])
        source = label(group["content_id"]) if "content_id" in group else ""
        require((title, source) not in seen, "重复分组，须排查重页、名称冲突或时间冲突")
        seen.add((title, source))
        count, late = amount(group["count"]), amount(group["late"])
        require(0 < count and late <= count, "分组数量或逾期条数不合理")
        if group.get("due") is not None:
            date.fromisoformat(group["due"])
        options = by_title.get(title, [])
        issue = ""
        if not options:
            issue = "未找到同名作业"
        elif source and source not in options:
            issue = "内容标识与题名不符"
        elif not source and len(options) != 1:
            issue = "同名作业不唯一"
        key = (source or options[0]) if not issue else None
        if key and entries[key].get("hidden", False):
            issue, key = "隐藏条目需核对", None
        if key:
            require(key not in used, "同一作业被多组认领，先复核")
            used.add(key)
        ignored = late if key in exempt else 0
        row = dict(title=title, content_id=key, count=count, flagged=late, ignored=ignored,
                   review=late-ignored, due=group.get("due"), issue=issue,
                   files=entries[key].get("files", []) if key else [])
        rows.append(row)
        totals["attempts"] += count
        totals["matched" if key else "unresolved"] += count
        for fld in ("flagged", "ignored", "review"):
            totals[fld] += row[fld]
    require(declared == totals["attempts"], "合计与平台总数不同，不能作为完整清单")
    return dict(totals=totals, groups=rows, other_items=[v["title"] for k,v in entries.items() if k not in used],
                status="resolve" if totals["unresolved"] else "matched", write_enabled=False)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -X utf8 check_queue.py inventory.json")
    try:
        output = check(load(sys.argv[1]))
        print(json.dumps(output, ensure_ascii=False, indent=2))
    except (KeyError, ValueError, TypeError, AttributeError, OSError) as exc:
        sys.exit("清单无法核对，未产生有效结果。 " + str(exc))
    sys.exit(2 if output["status"] != "matched" else 0)
