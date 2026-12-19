#!/usr/bin/env python3
"""Offline structural checks for a claim-level evidence list. No network or writes."""
import argparse
import datetime as dt
import json
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CHINESE_LANGS = {
    "zh",
    "zh-cn",
    "zh-hans",
    "zh-hant",
    "zh-tw",
    "zh-hk",
    "zh-mo",
    "zh-sg",
    "chinese",
    "中文",
    "汉语",
    "国语",
    "國語",
}

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "si",
    "spm",
    "from",
    "isappinstalled",
    "ref_src",
    "ref_url",
}

COVERAGE_STATUS_MAP = {
    "found": "found",
    "已查有记录": "found",
    "not_found": "not_found",
    "范围内未检出": "not_found",
    "partial": "partial",
    "部分可查": "partial",
    "restricted": "restricted",
    "受限": "restricted",
    "not_checked": "not_checked",
    "未查": "not_checked",
    "not_applicable": "not_applicable",
    "不适用": "not_applicable",
}

UNKNOWN_ORIGINS = {"unknown", "不明", "未知", "?"}


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def parse_iso_date(value):
    if not filled(value):
        return None
    text = value.strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return None


def normalized(url):
    try:
        parsed = urlsplit(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            return None
        host = parsed.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        port = parsed.port
        if port and not ((parsed.scheme == "http" and port == 80) or (parsed.scheme == "https" and port == 443)):
            netloc = f"{host}:{port}"
        else:
            netloc = host
        params = sorted(
            (key, val)
            for key, val in parse_qsl(parsed.query, keep_blank_values=True)
            if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
        )
        return urlunsplit(("https", netloc, parsed.path.rstrip("/"), urlencode(params), ""))
    except ValueError:
        return None


def audit(data):
    errors, warnings, summary = [], [], []
    if not isinstance(data, dict):
        return {"errors": ["证据清单根节点应为对象"], "warnings": [], "claims": []}

    def rows(field):
        values = data.get(field)
        table = {}
        if not isinstance(values, list) or not values:
            errors.append(field + " 必须是非空数组")
            return table
        for index, row in enumerate(values):
            if not isinstance(row, dict) or not filled(row.get("id")):
                errors.append(f"{field}[{index}] 缺少有效 id")
                continue
            key = row["id"].strip()
            if key in table:
                errors.append(key + " ID 重复")
            else:
                table[key] = row
        return table

    def need(row, names):
        for key in names.split():
            if not filled(row.get(key)):
                errors.append(f"{row['id']} 缺少 {key}")

    def choice(row, key, options):
        value = row.get(key)
        if not filled(value) or value not in options.split():
            errors.append(f"{row['id']} 的 {key} 无效")
            return ""
        return value

    if "cutoff_date" in data and parse_iso_date(data.get("cutoff_date")) is None:
        errors.append("cutoff_date 无效，应为 YYYY-MM-DD")

    subject_table = {}
    has_subject = "subject" in data
    has_subjects = "subjects" in data
    if has_subject and has_subjects:
        errors.append("subject 与 subjects 不能同时存在")
    elif has_subject or has_subjects:
        raw_subjects = [data.get("subject")] if has_subject else data.get("subjects")
        if not isinstance(raw_subjects, list) or not raw_subjects:
            errors.append("subject/subjects 必须是非空对象或数组")
        else:
            for index, item in enumerate(raw_subjects):
                if not isinstance(item, dict) or not filled(item.get("id")):
                    errors.append(f"subject[{index}] 缺少有效 id")
                    continue
                pid = item["id"].strip()
                if pid in subject_table:
                    errors.append(pid + " 人物 ID 重复")
                    continue
                if not filled(item.get("name")):
                    errors.append(f"{pid} 缺少 name")
                anchors = item.get("anchors")
                if not isinstance(anchors, list) or not all(filled(anchor) for anchor in anchors):
                    errors.append(f"{pid} 的 anchors 应为非空字符串数组")
                    valid_anchors = []
                else:
                    valid_anchors = [anchor.strip() for anchor in anchors]
                if "cutoff_date" in item and parse_iso_date(item.get("cutoff_date")) is None:
                    errors.append(f"{pid} 的 cutoff_date 无效，应为 YYYY-MM-DD")
                subject_table[pid] = {"row": item, "anchors": valid_anchors}
    else:
        warnings.append("未提供 subject 身份锚点记录，建议补充人物编号与至少两条职业锚点")

    coverage_count = 0
    if "coverage" in data:
        coverage_items = data.get("coverage")
        if not isinstance(coverage_items, list) or not coverage_items:
            errors.append("coverage 必须是非空数组")
        else:
            coverage_count = len(coverage_items)
            if "cutoff_date" not in data:
                warnings.append("已填写 coverage 但缺少顶层 cutoff_date（核查截止日期）")
            for index, item in enumerate(coverage_items):
                if not isinstance(item, dict):
                    errors.append(f"coverage[{index}] 应为对象")
                    continue
                if not filled(item.get("dimension")):
                    errors.append(f"coverage[{index}] 缺少 dimension")
                if not filled(item.get("scope")):
                    errors.append(f"coverage[{index}] 缺少 scope")
                raw_status = item.get("status")
                norm_status = COVERAGE_STATUS_MAP.get(raw_status.strip()) if filled(raw_status) else None
                if not norm_status:
                    errors.append(f"coverage[{index}] 的 status 无效")
                elif norm_status in ("restricted", "not_checked") and not (
                    filled(item.get("note")) or filled(item.get("reason"))
                ):
                    warnings.append(f"coverage[{index}] 标记为受限或未查，建议在 note 中写明原因")
    else:
        warnings.append("未提供 coverage 覆盖范围记录，请确认报告中已单列检索范围与缺口")

    src = rows("sources")
    claims = rows("claims")
    groups, seen = {}, {}
    for sid, source in src.items():
        need(source, "publisher locator origin accessed")
        choice(source, "kind", "original report lead")
        accessed_dt = parse_iso_date(source.get("accessed"))
        if accessed_dt is None:
            errors.append(sid + " 查阅日无效")
        published_dt = None
        if "published" in source and source.get("published") is not None:
            published_dt = parse_iso_date(source.get("published"))
            if published_dt is None:
                errors.append(sid + " 发表日 published 无效，应为 YYYY-MM-DD")
            elif accessed_dt and published_dt > accessed_dt:
                errors.append(sid + " 发表日晚于查阅日")
        if "event_date" in source and source.get("event_date") is not None:
            event_dt = parse_iso_date(source.get("event_date"))
            if event_dt is None:
                errors.append(sid + " 事件日 event_date 无效，应为 YYYY-MM-DD")
            else:
                if accessed_dt and event_dt > accessed_dt:
                    errors.append(sid + " 事件日晚于查阅日")
                if published_dt and event_dt > published_dt:
                    warnings.append(sid + " 事件日晚于发表日，请核实是否为预告或日期误录")
        origin_val = source.get("origin")
        if not filled(origin_val) or origin_val.strip().lower() in UNKNOWN_ORIGINS:
            group = None
        else:
            group = origin_val.strip().casefold()
        groups[sid] = group
        url = source.get("url")
        if not url and filled(source.get("artifact")):
            warnings.append(sid + " 仅本地材料，请复核原件")
        else:
            key = normalized(url) if filled(url) else None
            if not key:
                errors.append(sid + " 需要有效 http(s) URL 或材料编号 artifact")
            elif key in seen and seen[key] != group:
                errors.append(sid + " 同一 URL 被拆为不同来源组，请核查")
            else:
                seen[key] = group

    for sid, source in src.items():
        upstream = source.get("upstream")
        if not filled(upstream):
            continue
        upstream_id = upstream.strip()
        if upstream_id not in src:
            continue
        if upstream_id == sid:
            errors.append(sid + " 的 upstream 不能指向自身")
            continue
        if groups.get(sid) != groups.get(upstream_id):
            errors.append(f"{sid} 上游指向 {upstream_id}，但 origin 分组不一致")
        visited = {sid}
        cursor = upstream_id
        while cursor in src:
            if cursor in visited:
                errors.append(sid + " 的 upstream 存在循环引用")
                break
            visited.add(cursor)
            next_up = src[cursor].get("upstream")
            cursor = next_up.strip() if filled(next_up) else ""

    attributed_subjects = set()
    for cid, claim in claims.items():
        need(claim, "text countercheck")
        status = choice(claim, "status", "verified corroborated disputed insufficient excluded")
        identity = choice(claim, "identity", "confirmed unresolved mismatch")
        if "event_id" in claim and not filled(claim.get("event_id")):
            errors.append(cid + " 的 event_id 应为非空字符串")
        subject_id = claim.get("subject_id")
        if "subject_id" in claim:
            if not filled(subject_id):
                errors.append(cid + " 的 subject_id 应为非空字符串")
            elif subject_table and subject_id.strip() not in subject_table:
                errors.append(f"{cid} 引用未知人物 {subject_id}")
        if identity != "confirmed" and status not in ("excluded", "insufficient"):
            errors.append(cid + " 身份未确认，不能归入本人")
        if identity == "mismatch" and status != "excluded":
            errors.append(cid + " 身份不符应排除")
        if identity == "confirmed" and status in ("verified", "corroborated", "disputed"):
            if filled(subject_id) and subject_id.strip() in subject_table:
                attributed_subjects.add(subject_id.strip())
            elif len(subject_table) == 1:
                attributed_subjects.add(next(iter(subject_table)))
        role_sets = {}
        used = set()
        for role in ("support", "against", "context"):
            ids = claim.get(role, [])
            if not isinstance(ids, list) or not all(filled(item) for item in ids):
                errors.append(f"{cid} {role} 应为来源 ID 数组")
                ids = []
            ids = [item.strip() for item in ids]
            if len(ids) != len(set(ids)) or used.intersection(ids):
                errors.append(cid + " 重复或冲突的来源角色，请按片段拆分")
            used.update(ids)
            for sid in ids:
                if sid not in src:
                    errors.append(f"{cid} 引用未知来源 {sid}")
            role_sets[role] = {item for item in ids if item in src}
        if not used:
            errors.append(cid + " 缺少证据，未检出请记入覆盖表")
        supports, against = role_sets["support"], role_sets["against"]
        strong = {
            sid for sid in supports if src[sid].get("kind") in ("original", "report") and groups.get(sid)
        }
        originals = {sid for sid in strong if src[sid]["kind"] == "original"}
        count = len({groups[sid] for sid in strong})
        if len(supports) > count:
            warnings.append(cid + " 支持材料存在同源、未知上游或线索项")
        counter_strong = {
            sid for sid in against if src[sid].get("kind") in ("original", "report") and groups.get(sid)
        }
        counter_originals = {sid for sid in counter_strong if src[sid]["kind"] == "original"}
        counter_groups = {groups[sid] for sid in counter_strong}
        if {groups[sid] for sid in strong} & counter_groups:
            warnings.append(cid + " 正反材料共享上游，请核查引述是否失真")
        if status == "verified" and not originals:
            errors.append(cid + " 核实需有可归源的直接原件")
        if status == "corroborated" and count < 2:
            errors.append(cid + " 多源支持不足两组")
        if status == "disputed" and not (supports and against):
            errors.append(cid + " 争议须列双方材料")
        if status == "excluded":
            if not counter_originals:
                if identity == "mismatch" and len(counter_groups) >= 2:
                    warnings.append(cid + " 依赖多组报道排除同名，建议有条件时补充一手官方记录")
                else:
                    errors.append(cid + " 排除须有直接反证（同名排除也可由至少两组独立可靠来源交叉证伪）")
        if against and status in ("verified", "corroborated", "excluded"):
            need(claim, "resolution")
        if "quote" in claim or "quote_source" in claim:
            need(claim, "quote quote_source language context_note mode")
            lang = claim.get("language", "").strip().casefold() if filled(claim.get("language")) else ""
            if lang and lang not in CHINESE_LANGS and not filled(claim.get("translation")):
                errors.append(f"{cid} 缺少 translation")
            quote_src = claim.get("quote_source").strip() if filled(claim.get("quote_source")) else ""
            valid_quote_sources = originals | (counter_originals if status == "excluded" else set())
            if not quote_src or quote_src not in valid_quote_sources or identity != "confirmed":
                errors.append(cid + " 本人直接引语须对应已确认身份的直接原件")
            mode = choice(claim, "mode", "audio video transcript text subtitles")
            if mode in ("audio", "video"):
                need(claim, "time_range")
            elif mode == "subtitles" and not filled(claim.get("time_range")):
                warnings.append(cid + " 字幕引语建议补充 time_range 便于复核")
        entry = {
            "id": cid,
            "status": status,
            "support_items": len(supports),
            "eligible_groups": count,
            "originals": sorted(originals),
            "against": sorted(against),
            "counter_groups": len(counter_groups),
        }
        if filled(claim.get("event_id")):
            entry["event_id"] = claim["event_id"].strip()
        if filled(subject_id):
            entry["subject_id"] = subject_id.strip()
        summary.append(entry)

    for pid in sorted(attributed_subjects):
        if len(subject_table[pid]["anchors"]) < 2:
            errors.append(f"{pid} 已归属有效主张，但身份锚点不足 2 条")

    return {
        "errors": errors,
        "warnings": warnings,
        "subjects": len(subject_table),
        "coverage_items": coverage_count,
        "claims": summary,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", help="JSON 文件路径，或 - 从标准输入读取")
    args = parser.parse_args()
    try:
        if args.ledger == "-":
            data = json.load(sys.stdin)
        else:
            with open(args.ledger, encoding="utf-8-sig") as handle:
                data = json.load(handle)
        result = audit(data)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["errors"]))


if __name__ == "__main__":
    sys.exit(main())
