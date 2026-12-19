#!/usr/bin/env python3
"""Offline structural checks for a claim-level evidence ledger. No network or writes."""
import argparse
import datetime as dt
import json
import sys
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def normalized(url):
    try:
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
            return None
        params = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                        if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid"))
        return urlunsplit(("https", p.netloc.lower(), p.path.rstrip("/"), urlencode(params), ""))
    except ValueError:
        return None


def audit(data):
    errors, warnings, summary = [], [], []
    if not isinstance(data, dict):
        return {"errors": ["台账根节点应为对象"], "warnings": [], "claims": []}

    def rows(field):
        values = data.get(field)
        table = {}
        if not isinstance(values, list) or not values:
            errors.append(field + " 必须是非空数组")
            return table
        for n, row in enumerate(values):
            if not isinstance(row, dict) or not filled(row.get("id")):
                errors.append(f"{field}[{n}] 缺少有效 id")
                continue
            key = row["id"]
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
        v = row.get(key)
        if not filled(v) or v not in options.split():
            errors.append(f"{row['id']} 的 {key} 无效")
            return ""
        return v

    src = rows("sources")
    claims = rows("claims")
    groups, seen = {}, {}
    for sid, s in src.items():
        need(s, "publisher locator origin accessed")
        choice(s, "kind", "original report lead")
        try:
            dt.date.fromisoformat(s.get("accessed", ""))
        except (ValueError, TypeError):
            errors.append(sid + " 查阅日无效")
        g = s.get("origin")
        if not filled(g) or g.strip().lower() in ("unknown", "不明", "未知", "?"):
            g = None
        else:
            g = g.strip().casefold()
        groups[sid] = g
        url = s.get("url")
        if not url and filled(s.get("artifact")):
            warnings.append(sid + " 仅本地材料，请复核原件")
        else:
            key = normalized(url) if filled(url) else None
            if not key:
                errors.append(sid + " 需要有效 http(s) URL 或材料编号 artifact")
            elif key in seen and seen[key] != g:
                errors.append(sid + " 同一 URL 被拆为不同来源组，请核查")
            else:
                seen[key] = g
    for cid, c in claims.items():
        need(c, "text countercheck")
        status = choice(c, "status", "verified corroborated disputed insufficient excluded")
        identity = choice(c, "identity", "confirmed unresolved mismatch")
        if identity != "confirmed" and status not in ("excluded", "insufficient"):
            errors.append(cid + " 身份未确认，不能归入本人")
        if identity == "mismatch" and status != "excluded":
            errors.append(cid + " 身份不符应排除")
        role_sets = {}
        used = set()
        for role in ("support", "against", "context"):
            ids = c.get(role, [])
            if not isinstance(ids, list) or not all(filled(x) for x in ids):
                errors.append(f"{cid} {role} 应为来源 ID 数组")
                ids = []
            if len(ids) != len(set(ids)) or used.intersection(ids):
                errors.append(cid + " 重复或冲突的来源角色，请按片段拆分")
            used.update(ids)
            for sid in ids:
                if sid not in src:
                    errors.append(f"{cid} 引用未知来源 {sid}")
            role_sets[role] = {x for x in ids if x in src}
        if not used:
            errors.append(cid + " 缺少证据，未检出请记入覆盖表")
        supports, against = role_sets["support"], role_sets["against"]
        strong = {s for s in supports if src[s].get("kind") in ("original", "report") and groups.get(s)}
        originals = {s for s in strong if src[s]["kind"] == "original"}
        count = len({groups[s] for s in strong})
        if len(supports) > count:
            warnings.append(cid + " 支持材料存在同源、未知上游或线索项")
        counter_groups = {groups[s] for s in against
                          if src[s].get("kind") in ("original", "report") and groups.get(s)}
        if {groups[s] for s in strong} & counter_groups:
            warnings.append(cid + " 正反材料共享上游，请核查引述是否失真")
        if status == "verified" and not originals:
            errors.append(cid + " 核实需有可归源的直接原件")
        if status == "corroborated" and count < 2:
            errors.append(cid + " 多源支持不足两组")
        if status == "disputed" and not (supports and against):
            errors.append(cid + " 争议须列双方材料")
        if status == "excluded" and not any(src[s].get("kind") == "original" and groups[s] for s in against):
            errors.append(cid + " 排除须有直接反证")
        if against and status in ("verified", "corroborated", "excluded"):
            need(c, "resolution")
        if "quote" in c or "quote_source" in c:
            need(c, "quote quote_source translation language context_note mode")
            q = c.get("quote_source")
            if not filled(q) or q not in originals or identity != "confirmed":
                errors.append(cid + " 本人直接引语须对应已确认身份的支持原件")
            choice(c, "mode", "audio transcript text subtitles")
            if c.get("mode") == "audio":
                need(c, "time_range")
        summary.append({"id": cid, "status": status, "support_items": len(supports),
                        "eligible_groups": count, "originals": sorted(originals),
                        "against": sorted(against), "counter_groups": len(counter_groups)})
    return {"errors": errors, "warnings": warnings, "claims": summary}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger", help="JSON 文件路径，或 - 从标准输入读取")
    args = p.parse_args()
    try:
        if args.ledger == "-":
            data = json.load(sys.stdin)
        else:
            with open(args.ledger, encoding="utf-8-sig") as handle:
                data = json.load(handle)
        result = audit(data)
    except (OSError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["errors"]))


if __name__ == "__main__":
    sys.exit(main())
