#!/usr/bin/env python3
"""Zero-dependency helper for public official records lookup and webpage hash snapshotting."""
import argparse
import csv
import datetime as dt
import hashlib
from html.parser import HTMLParser
import io
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

WAYBACK_CDX_ENDPOINT = "https://web.archive.org/cdx/search/cdx"
SEC_EFTS_ENDPOINT = "https://efts.sec.gov/LATEST/search-index"
OFAC_SDN_CSV_URL = "https://www.treasury.gov/ofac/downloads/sdn.csv"
DEFAULT_TIMEOUT = 15
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


class TextExtractor(HTMLParser):
    """Minimal HTML-to-text extractor skipping scripts and styles."""

    def __init__(self):
        super().__init__()
        self._skip_depth = 0
        self._chunks = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        lower = tag.lower()
        if lower in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif lower == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        lower = tag.lower()
        if lower in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif lower == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._skip_depth > 0:
            return
        text = data.strip()
        if not text:
            return
        if self._in_title and not self.title:
            self.title = text
        self._chunks.append(text)

    def get_text(self):
        return re.sub(r"\s+", " ", " ".join(self._chunks)).strip()


def validate_public_url(url):
    parsed = urlsplit(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("仅支持有效的 http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("禁止传入包含账号密码的 URL")
    return url.strip()


def http_get(url, headers=None, timeout=DEFAULT_TIMEOUT, max_bytes=MAX_RESPONSE_BYTES):
    req = Request(url, headers=headers or {"User-Agent": "executive-due-diligence/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read(max_bytes + 1)
        truncated = len(raw) > max_bytes
        if truncated:
            raw = raw[:max_bytes]
        content_type = resp.headers.get("Content-Type", "")
        charset = resp.headers.get_content_charset() or "utf-8"
        return {
            "status": getattr(resp, "status", 200),
            "final_url": resp.geturl(),
            "content_type": content_type,
            "charset": charset,
            "raw": raw,
            "truncated": truncated,
        }


def parse_wayback_rows(payload):
    if not isinstance(payload, list) or len(payload) < 2:
        return []
    header = payload[0]
    items = []
    for row in payload[1:]:
        if len(row) != len(header):
            continue
        record = dict(zip(header, row))
        ts = record.get("timestamp", "")
        original = record.get("original", "")
        archive_url = f"https://web.archive.org/web/{ts}/{original}" if ts and original else ""
        items.append(
            {
                "timestamp": ts,
                "date": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if len(ts) >= 8 else "",
                "original": original,
                "status_code": record.get("statuscode", ""),
                "mime_type": record.get("mimetype", ""),
                "digest": record.get("digest", ""),
                "archive_url": archive_url,
            }
        )
    return items


def query_wayback(url, limit=10, date_from=None, date_to=None, fetcher=http_get):
    clean_url = validate_public_url(url)
    params = {
        "url": clean_url,
        "output": "json",
        "fl": "timestamp,original,mimetype,statuscode,digest",
        "filter": "statuscode:200",
        "collapse": "digest",
        "limit": str(limit),
    }
    if date_from:
        params["from"] = date_from
    if date_to:
        params["to"] = date_to
    request_url = f"{WAYBACK_CDX_ENDPOINT}?{urlencode(params)}"
    resp = fetcher(request_url)
    payload = json.loads(resp["raw"].decode("utf-8", errors="replace"))
    snapshots = parse_wayback_rows(payload)
    return {
        "source": "wayback_cdx_readonly",
        "queried_url": clean_url,
        "accessed": dt.date.today().isoformat(),
        "count": len(snapshots),
        "snapshots": snapshots,
        "note": "仅查询已有公开快照，未提交归档；无快照不能推断原文从未发表。",
    }


def parse_sec_hits(payload, limit=10):
    hits = payload.get("hits", {}).get("hits", []) if isinstance(payload, dict) else []
    results = []
    for hit in hits[:limit]:
        src = hit.get("_source", {}) if isinstance(hit, dict) else {}
        ciks = src.get("ciks") or []
        cik_raw = str(ciks[0]).lstrip("0") if ciks else ""
        adsh = str(src.get("adsh") or "")
        adsh_nodash = adsh.replace("-", "")
        hit_id = str(hit.get("_id") or "")
        filename = hit_id.split(":", 1)[1] if ":" in hit_id else ""
        if cik_raw and adsh_nodash and filename:
            doc_url = f"https://www.sec.gov/Archives/edgar/data/{cik_raw}/{adsh_nodash}/{filename}"
        elif cik_raw and adsh_nodash:
            doc_url = f"https://www.sec.gov/Archives/edgar/data/{cik_raw}/{adsh_nodash}/{adsh}-index.htm"
        else:
            doc_url = ""
        results.append(
            {
                "display_names": src.get("display_names") or [],
                "ciks": ciks,
                "form": src.get("form") or src.get("root_form") or "",
                "file_date": src.get("file_date") or "",
                "period_ending": src.get("period_ending") or "",
                "accession_no": adsh,
                "document_url": doc_url,
            }
        )
    return results


def query_sec(query, forms=None, date_from=None, date_to=None, limit=10, user_agent=None, fetcher=http_get):
    if not query or not query.strip():
        raise ValueError("query 不能为空")
    agent = (
        user_agent
        or os.environ.get("EDD_SEC_USER_AGENT")
        or "executive-due-diligence research@example.com"
    )
    params = {"q": query.strip()}
    if forms:
        params["forms"] = ",".join(item.strip() for item in forms.split(",") if item.strip())
    if date_from or date_to:
        params["dateRange"] = "custom"
        if date_from:
            params["startdt"] = date_from
        if date_to:
            params["enddt"] = date_to
    request_url = f"{SEC_EFTS_ENDPOINT}?{urlencode(params)}"
    resp = fetcher(request_url, headers={"User-Agent": agent, "Accept": "application/json"})
    payload = json.loads(resp["raw"].decode("utf-8", errors="replace"))
    filings = parse_sec_hits(payload, limit=limit)
    total = payload.get("hits", {}).get("total", {})
    total_val = total.get("value", len(filings)) if isinstance(total, dict) else len(filings)
    return {
        "source": "sec_edgar_efts",
        "query": query.strip(),
        "accessed": dt.date.today().isoformat(),
        "total_hits": total_val,
        "returned": len(filings),
        "filings": filings,
    }


def tokenize_name(text):
    return [tok for tok in re.findall(r"[a-z0-9\u4e00-\u9fff]+", text.casefold()) if len(tok) >= 2]


def match_ofac_csv(csv_text, query, limit=20):
    cleaned_query = query.strip()
    if not cleaned_query:
        raise ValueError("query 不能为空")
    q_lower = cleaned_query.casefold()
    q_tokens = set(tokenize_name(cleaned_query))
    matches = []
    reader = csv.reader(io.StringIO(csv_text))
    for row in reader:
        if len(row) < 4:
            continue
        ent_num = row[0].strip()
        name = row[1].strip()
        sdn_type = row[2].strip()
        program = row[3].strip()
        title = row[4].strip() if len(row) > 4 else ""
        remarks = row[11].strip() if len(row) > 11 else ""
        if not ent_num or not name or name == "-0-":
            continue
        name_lower = name.casefold()
        haystack_lower = f"{name_lower} {remarks.casefold()}"
        match_type = ""
        if q_lower == name_lower:
            match_type = "exact"
        elif q_lower in haystack_lower:
            match_type = "contains"
        elif len(q_tokens) >= 2:
            row_tokens = set(tokenize_name(f"{name} {remarks}"))
            if q_tokens.issubset(row_tokens):
                match_type = "token_overlap"
        if match_type:
            matches.append(
                {
                    "ent_num": ent_num,
                    "name": name,
                    "sdn_type": "" if sdn_type == "-0-" else sdn_type,
                    "program": "" if program == "-0-" else program,
                    "title": "" if title == "-0-" else title,
                    "remarks": "" if remarks == "-0-" else remarks,
                    "match_type": match_type,
                }
            )
    rank = {"exact": 0, "contains": 1, "token_overlap": 2}
    matches.sort(key=lambda item: (rank.get(item["match_type"], 9), item["name"]))
    return matches[:limit]


def query_ofac(query, csv_path=None, limit=20, fetcher=http_get):
    if csv_path:
        with open(csv_path, encoding="utf-8-sig", errors="replace") as handle:
            csv_text = handle.read()
        source_ref = f"local_csv:{csv_path}"
    else:
        resp = fetcher(OFAC_SDN_CSV_URL)
        csv_text = resp["raw"].decode("utf-8", errors="replace")
        source_ref = OFAC_SDN_CSV_URL
    matches = match_ofac_csv(csv_text, query, limit=limit)
    return {
        "source": "ofac_sdn",
        "source_ref": source_ref,
        "query": query.strip(),
        "accessed": dt.date.today().isoformat(),
        "count": len(matches),
        "matches": matches,
        "note": "字符串匹配仅产生候选名单，须回 OFAC 官方条目核对出生信息、国籍、实体关系及最新状态。",
    }


def snapshot_page(url, max_chars=600, fetcher=http_get):
    clean_url = validate_public_url(url)
    resp = fetcher(clean_url)
    raw = resp["raw"]
    digest = hashlib.sha256(raw).hexdigest()
    decoded = raw.decode(resp.get("charset") or "utf-8", errors="replace")
    content_type = resp.get("content_type", "").lower()
    title = ""
    if "html" in content_type or "<html" in decoded[:500].lower():
        extractor = TextExtractor()
        extractor.feed(decoded)
        title = extractor.title
        text = extractor.get_text()
    else:
        text = re.sub(r"\s+", " ", decoded).strip()
    excerpt = text[:max_chars]
    now_utc = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return {
        "requested_url": clean_url,
        "final_url": resp["final_url"],
        "status": resp["status"],
        "content_type": resp.get("content_type", ""),
        "accessed": dt.date.today().isoformat(),
        "accessed_utc": now_utc,
        "bytes": len(raw),
        "truncated": resp.get("truncated", False),
        "sha256": digest,
        "title": title,
        "excerpt": excerpt,
    }


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    wb = sub.add_parser("wayback", help="只读查询 Wayback Machine 已有公开快照")
    wb.add_argument("url", help="待查公开 URL")
    wb.add_argument("--limit", type=int, default=10)
    wb.add_argument("--from", dest="date_from", help="起始时间 YYYYMMDD")
    wb.add_argument("--to", dest="date_to", help="截止时间 YYYYMMDD")

    sec = sub.add_parser("sec", help="查询 SEC EDGAR 公开披露（EFTS）")
    sec.add_argument("query", help="检索词，如公司名或高管姓名")
    sec.add_argument("--forms", default="8-K,DEF 14A,10-K,20-F,4", help="逗号分隔表格类型")
    sec.add_argument("--from", dest="date_from", help="起始日期 YYYY-MM-DD")
    sec.add_argument("--to", dest="date_to", help="截止日期 YYYY-MM-DD")
    sec.add_argument("--limit", type=int, default=10)
    sec.add_argument("--user-agent", help="SEC 要求的联系标识，也可通过 EDD_SEC_USER_AGENT 设置")

    ofac = sub.add_parser("ofac", help="检索美国 OFAC SDN 官方名单（支持本地 CSV 离线比对）")
    ofac.add_argument("query", help="待检索个人或实体名称")
    ofac.add_argument("--file", dest="csv_path", help="本地 sdn.csv 路径（不传则联网拉取官方 CSV）")
    ofac.add_argument("--limit", type=int, default=20)

    snap = sub.add_parser("snapshot", help="抓取公开网页并生成 SHA-256 存证摘要（输出到 stdout）")
    snap.add_argument("url", help="待存证公开 URL")
    snap.add_argument("--max-chars", type=int, default=600)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "wayback":
            result = query_wayback(args.url, limit=args.limit, date_from=args.date_from, date_to=args.date_to)
        elif args.command == "sec":
            result = query_sec(
                args.query,
                forms=args.forms,
                date_from=args.date_from,
                date_to=args.date_to,
                limit=args.limit,
                user_agent=args.user_agent,
            )
        elif args.command == "ofac":
            result = query_ofac(args.query, csv_path=args.csv_path, limit=args.limit)
        elif args.command == "snapshot":
            result = snapshot_page(args.url, max_chars=args.max_chars)
        else:
            parser.error("未知子命令")
            return 2
    except (ValueError, OSError, HTTPError, URLError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
