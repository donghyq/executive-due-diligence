#!/usr/bin/env python3
"""Offline discovery helpers. Results are leads, never verified attribution."""
import argparse
import html
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET

CHANNELS = ("social", "podcast", "speech", "earnings")
TERMS = {
    "direct": """china|chinese|prc|p.r.c.|greater china|sino-|中国|中國|中华|中華|华人|華人|华裔|華裔|对华|對華|大陸市場|大陆市场|対中|중국|중화권|chine|chinois|chinoise|chinesisch|chinesischen|chinesische|chino|chinos|chinês|chineses|китай|китая|китае|китаем|китайский|الصين|الصينية|الصينيين|中国大陸|チャイナ|차이나""",
    "place": """beijing|peking|shanghai|shenzhen|guangzhou|hong kong|hongkong|macau|macao|taiwan|taipei|xinjiang|tibet|south china sea|cross-strait|北京|上海|深圳|广州|廣州|香港|澳门|澳門|台灣|台湾|臺灣|台北|南海|新疆|西藏|两岸|兩岸|중화인민공화국|베이징|상하이|대만|홍콩|pékin|pequim|pekin|пекин|تايوان|بكين""",
    "indirect": """export controls|export control|export license|export licence|entity list|decoupling|de-risking|derisking|tariff|tariffs|market access|data localization|apac|asia pacific|asia-pacific|mainland|renminbi|rmb|yuan|supply chain|出口管制|出口许可|實體清單|实体清单|关税|關稅|脱钩|脫鉤|去风险|供应链|供應鏈|亚太|亞太|人民币|人民幣|輸出規制|수출 규제|sanktionen|droits de douane|aranceles|tarifas|санкции|العقوبات"""
}
SPACED = re.compile(r"\s+")
CJK = r"\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
TIMING = re.compile(r"(?m)^[ \t]*((?:\d+:)?\d{1,2}:\d{2}[.,]\d+)\s*-->[ \t]*((?:\d+:)?\d{1,2}:\d{2}[.,]\d+)[^\n]*")


def normalize(s):
    s = unicodedata.normalize("NFKC", s).casefold()
    s = re.sub("[‐‑‒–—−]", "-", s)
    s = re.sub("(?<=[" + CJK + "])\\s+(?=[" + CJK + "])", "", s)
    return SPACED.sub(" ", s).strip()


def read_text(path):
    if path == "-":
        return sys.stdin.read().lstrip("\ufeff")
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def feed(s):
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", s, re.I):
        raise ValueError("不处理 DTD 或实体定义")
    root = ET.fromstring(s)
    if root.tag.split("}")[-1] not in ("rss", "feed", "RDF"):
        raise ValueError("需要 RSS 或 Atom 文档")
    rows = []
    for entry in root.iter():
        if entry.tag.split("}")[-1] not in ("item", "entry"):
            continue
        row = {"transcripts": [], "media": []}
        for el in entry:
            tag = el.tag.split("}")[-1].lower()
            body = "".join(el.itertext()).strip()
            url = el.get("href") or el.get("url") or ""
            if tag in ("guid", "id"):
                row["id"] = body
            elif tag in ("pubdate", "published", "updated"):
                row.setdefault("date", body)
                if tag != "updated":
                    row["date"] = body
            elif tag == "title":
                row["title"] = body
            elif tag in ("description", "summary", "encoded", "content") and body:
                desc = SPACED.sub(" ", re.sub("<[^>]+>", " ", html.unescape(body))).strip()
                if len(desc) > len(row.get("notes", "")):
                    row["notes"] = desc
            elif tag == "transcript" and url:
                row["transcripts"].append({"url": url, "language": el.get("language"), "type": el.get("type")})
            elif (tag == "enclosure" or el.get("rel") == "enclosure") and url:
                row["media"].append(url)
            elif tag == "link" and el.get("rel", "alternate") == "alternate":
                row["link"] = url or body
        row["id"] = row.get("id") or row.get("link") or None
        rows.append(row)
    return {"entries": rows, "count": len(rows), "complete_archive": None}


def segments(s):
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    if s.lstrip().startswith(("[", "{")):
        try:
            data = json.loads(s)
        except ValueError:
            data = None
        if isinstance(data, list):
            for i, row in enumerate(data, 1):
                if not isinstance(row, dict) or not isinstance(row.get("text"), str):
                    raise ValueError("每个段落需有 text 字符串")
                yield {"at": str(row.get("at") or i), "speaker": str(row.get("speaker") or "?"),
                       "text": row["text"]}
            return
        if isinstance(data, dict):
            raise ValueError("扫描 JSON 请提供段落数组")
    stamps = list(TIMING.finditer(s))
    if not stamps and s.lstrip().startswith("WEBVTT"):
        raise ValueError("未找到可解析的 VTT 字幕")
    if stamps:
        for i, m in enumerate(stamps):
            body = s[m.end():stamps[i+1].start() if i+1 < len(stamps) else None]
            body = re.split(r"\n[ \t]*\n", body.lstrip("\n"), maxsplit=1)[0]
            speaker = re.search(r"<v(?:\.\S+)?\s+([^>]+)>", body)
            yield {"at": m.group(1) + "–" + m.group(2),
                   "speaker": speaker.group(1) if speaker else "?",
                   "text": html.unescape(re.sub(r"<[^>]+>", "", body)).strip()}
        return
    for i, line in enumerate(s.splitlines(), 1):
        if line.strip():
            # Preserve long unbroken paragraphs with original character offsets.
            for j in range(0, len(line), 800):
                yield {"at": f"L{i}+{j}", "speaker": "?", "text": line[j:j+800]}


def scan(s, extra, radius):
    parts = list(segments(s))
    if not parts or not any(p["text"].strip() for p in parts):
        raise ValueError("没有可读正文")
    dictionary = {k: v.split("|") for k, v in TERMS.items()}
    dictionary["custom"] = extra
    patterns = {}
    for category, words in dictionary.items():
        for word in words:
            word = normalize(word)
            if not word:
                continue
            raw = re.escape(word).replace(r"\ ", r"\s+")
            if not re.search("[" + CJK + "]", word):
                raw = r"(?<![^\W_" + CJK + r"])" + raw
                if word[-1].isalnum():
                    raw += r"(?![^\W_" + CJK + r"])"
            patterns.setdefault(category, set()).add(raw)
    compiled = {k: re.compile("|".join(sorted(v, key=len, reverse=True))) for k, v in patterns.items()}
    hits = []
    for i, p in enumerate(parts):
        first = normalize(p["text"])
        second = normalize(parts[i+1]["text"]) if i+1 < len(parts) else ""
        both = normalize(first + " " + second)
        if re.fullmatch(r"L\d+\+\d+", p["at"]) and i+1 < len(parts) and (
                parts[i+1]["at"].split("+")[0] == p["at"].split("+")[0]):
            both = first + (" " if p["text"].endswith(" ") or parts[i+1]["text"].startswith(" ") else "") + second
        found = {}
        cross = False
        for category, pattern in compiled.items():
            matches = [m for m in pattern.finditer(both) if m.start() < len(first)]
            if matches:
                found[category] = sorted({m.group() for m in matches})
                cross |= any(m.end() > len(first) for m in matches)
        if found:
            hits.append({"index": i+1, "at": p["at"], "speaker": p["speaker"], "terms": found,
                         "cross_boundary": cross, "context": parts[max(0, i-radius):i+radius+1+int(cross)]})
    return {"segments": len(parts), "candidate_windows": len(hits), "hits": hits,
            "verified": False}


def coverage(data):
    if not isinstance(data, list):
        raise ValueError("请传入按渠道和时间分组的数组")
    seen, rows = set(), []
    for group in data:
        if not isinstance(group, dict) or group.get("channel") not in CHANNELS:
            raise ValueError("渠道必须为 social, podcast, speech 或 earnings")
        period, channel = group.get("period"), group["channel"]
        if not isinstance(period, str) or not period.strip() or (channel, period) in seen:
            raise ValueError("同一渠道与期间只保留一组，period 不可为空")
        seen.add((channel, period))
        items = group.get("items")
        if not isinstance(items, list):
            raise ValueError("items 应为数组")
        expected = group.get("expected")
        basis = group.get("basis")
        if expected is not None and (type(expected) is not int or expected < 0 or
                                     not isinstance(basis, str) or not basis.strip()):
            raise ValueError("已知分母需有明确非负整数及 basis 依据")
        counts = dict.fromkeys(("full", "partial", "blocked", "pending"), 0)
        ids, gaps = set(), []
        for row in items:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
                raise ValueError("材料需要 id")
            key = row["id"].strip()
            if key in ids:
                raise ValueError("请先合并同组重复材料 " + key)
            ids.add(key)
            status = row.get("status")
            if not isinstance(status, str) or status not in counts:
                raise ValueError("未知材料状态")
            if status == "full":
                if not isinstance(row.get("locator"), str) or not row["locator"].strip():
                    raise ValueError("完整核查需要 locator")
                if channel == "earnings" and not (row.get("remarks") == "checked" and
                        row.get("qa") in ("checked", "confirmed_absent")):
                    raise ValueError("缺少准备稿或问答核查，不能计为完整")
            else:
                if not isinstance(row.get("gap"), str) or not row["gap"].strip():
                    raise ValueError("未完整核查需要 gap")
                gaps.append({"id": key, "reason": row["gap"]})
            counts[status] += 1
        if expected is not None and expected < len(ids):
            raise ValueError("分母小于已列材料，检查去重和口径")
        rows.append({"channel": channel, "period": period, "expected": expected, "basis": basis,
                     "listed": len(ids), **counts, "gaps": gaps,
                     "unlisted": expected-len(ids) if expected is not None else None,
                     "review_pct": round(100*counts["full"]/expected, 1) if expected else None})
    return {"rows": rows, "missing_channels": [c for c in CHANNELS if not any(v[0] == c for v in seen)]}


def plan(data):
    """Build candidate searches without executing or marking them as coverage."""
    if not isinstance(data, dict):
        raise ValueError("plan 需要一个 JSON 对象")
    def values(field, required=False):
        items = data.get(field, [])
        if not isinstance(items, list) or (required and not items) or not all(
                isinstance(x, str) and x.strip() for x in items):
            raise ValueError(field + " 需要非空字符串数组")
        return list(dict.fromkeys(SPACED.sub(" ", x.strip()) for x in items))
    names = values("names", True)
    companies = values("companies", True)
    handles, terms = values("handles"), values("terms")
    start, end = data.get("start_year"), data.get("end_year")
    if not (type(start) is int and type(end) is int and 1900 <= start <= end <= 9998):
        raise ValueError("请提供有效的任期起止年")
    tasks = {}
    def add(channel, phase, query):
        window = None if phase == "fiscal" else year
        tasks[channel, window, phase, query] = dict(channel=channel, year=window, phase=phase, query=query)
    for year in range(start, end+1):
        for handle in handles:
            handle = handle.lstrip("@")
            if not re.fullmatch("[A-Za-z0-9_]+", handle):
                raise ValueError("handles 只接受已核实的 X 账号名")
            base = f"from:{handle} since:{year}-01-01 until:{year+1}-01-01"
            add("social", "catalog", base)
            add("social", "catalog", base + " filter:replies")
            for term in terms:
                add("social", "topic", base + " " + term)
        for name in names:
            who = f'"{name}"'
            for site in ("linkedin.com", "x.com", "bsky.app", "reddit.com", "substack.com"):
                add("social", "catalog", f"site:{site} {who} {year}")
            for site in ("podcasts.apple.com", "open.spotify.com", "youtube.com"):
                add("podcast", "catalog", f"site:{site} {who} {year}")
            for event in ("keynote", "panel", "fireside chat", "hearing testimony", "Q&A"):
                add("speech", "catalog", f"{who} {year} {event}")
            for company in companies:
                key = f'{who} "{company}" {year}'
                add("podcast", "catalog", key + " podcast guest interview")
                add("speech", "catalog", key + " conference agenda")
                add("earnings", "catalog", key + " earnings call transcript")
                for term in terms:
                    for channel, kind in (("social", "post"), ("podcast", "podcast"),
                                          ("speech", "remarks"), ("earnings", "earnings call")):
                        add(channel, "topic", f"{key} {kind} {term}")
        for company in companies:
            for words in ("investor relations quarterly results", "earnings webcast Q&A",
                          "half year results presentation", "capital markets day"):
                add("earnings", "catalog", f'"{company}" {year} {words}')
    for period in values("fiscal_periods"):
        for company in companies:
            for kind in ("prepared remarks", "questions and answers", "webcast replay"):
                add("earnings", "fiscal", f'"{company}" "{period}" {kind}')
    result = list(tasks.values())
    for task in result:
        if task["phase"] == "fiscal":
            task.pop("year")
    return {"executed": False, "tasks": result}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    for mode in ("plan", "feed", "coverage", "scan"):
        sp = sub.add_parser(mode)
        sp.add_argument("path", help="UTF-8 input path or - for stdin")
        if mode == "scan":
            sp.add_argument("--term", action="append", default=[], help="extra literal term, repeatable")
            sp.add_argument("--radius", type=int, default=2, help="context in adjacent cues/turns")
    args = p.parse_args()
    try:
        s = read_text(args.path)
        if args.mode == "plan":
            result = plan(json.loads(s))
        elif args.mode == "feed":
            result = feed(s)
        elif args.mode == "coverage":
            result = coverage(json.loads(s))
        else:
            if args.radius < 0:
                raise ValueError("radius 应非负")
            result = scan(s, args.term, args.radius)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
