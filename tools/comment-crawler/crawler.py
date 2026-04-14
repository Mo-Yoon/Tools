import argparse
import json
import os
import random
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests
from fake_useragent import UserAgent


def now_ts() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def log(msg: str) -> None:
    print(f"[{now_ts()}] {msg}", flush=True)


def normalize_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    return str(v).strip()


def deep_get(obj: Any, path: str, default: Any = "") -> Any:
    """
    Safely get nested values from dict/list using a dotted path.
    Supports list indexes: "data.items.0.user.name"
    """
    if path is None or path == "":
        return default
    cur = obj
    for part in path.split("."):
        if cur is None:
            return default
        if isinstance(cur, dict):
            cur = cur.get(part, default)
            continue
        if isinstance(cur, list):
            try:
                idx = int(part)
            except ValueError:
                return default
            if idx < 0 or idx >= len(cur):
                return default
            cur = cur[idx]
            continue
        return default
    return cur


def deep_list(obj: Any, path: str) -> List[Any]:
    v = deep_get(obj, path, default=[])
    if isinstance(v, list):
        return v
    return []


def render_template(template: str, values: Dict[str, Any]) -> str:
    if not template:
        return ""
    out = template
    for k, v in values.items():
        out = out.replace(f"{{{k}}}", normalize_str(v))
    return out


@dataclass(frozen=True)
class CommentRecord:
    username: str
    content: str
    publish_time: str
    like_count: str
    rating: str
    comment_id: str
    source_url: str
    comment_url: str

    def to_row(self) -> Dict[str, str]:
        return {
            "用户名": self.username,
            "评论内容": self.content,
            "发布时间": self.publish_time,
            "点赞数": self.like_count,
            "评分": self.rating,
            "评论ID": self.comment_id,
            "来源链接": self.source_url,
            "评论链接": self.comment_url,
        }


class PoliteSession:
    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self.session = requests.Session()
        self.ua = None
        try:
            self.ua = UserAgent()
        except Exception:
            self.ua = None

    def _build_headers(self) -> Dict[str, str]:
        headers = dict(self.cfg.get("headers", {}) or {})
        if "User-Agent" not in headers:
            headers["User-Agent"] = self.ua.random if self.ua else "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        if "Accept" not in headers:
            headers["Accept"] = "application/json, text/plain, */*"
        return headers

    def _sleep(self) -> None:
        delay = self.cfg.get("delay", {}) or {}
        min_s = float(delay.get("min_seconds", 0.3))
        max_s = float(delay.get("max_seconds", 1.2))
        if max_s < min_s:
            max_s = min_s
        time.sleep(random.uniform(min_s, max_s))

    def request_json(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[requests.Response]]:
        retry = self.cfg.get("retry", {}) or {}
        max_retries = int(retry.get("max_retries", 3))
        backoff = float(retry.get("backoff_seconds", 1.0))

        cookies = self.cfg.get("cookies") or {}
        proxies = self.cfg.get("proxies") or None
        timeout = float(self.cfg.get("timeout_seconds", 20))
        verify = bool(self.cfg.get("verify_tls", True))

        last_exc = None
        for attempt in range(max_retries + 1):
            self._sleep()
            try:
                headers = self._build_headers()
                resp = self.session.request(
                    method=method.upper(),
                    url=url,
                    headers=headers,
                    params=params,
                    data=data,
                    cookies=cookies,
                    proxies=proxies,
                    timeout=timeout,
                    verify=verify,
                )

                if resp.status_code in (401, 403):
                    log(f"Blocked/unauthorized (HTTP {resp.status_code}). Check cookies/login/permissions. url={url}")
                    return None, resp

                if resp.status_code == 429:
                    wait_s = backoff * (attempt + 1)
                    log(f"Rate limited (HTTP 429). Sleeping {wait_s:.1f}s then retrying...")
                    time.sleep(wait_s)
                    continue

                if resp.status_code >= 500:
                    wait_s = backoff * (attempt + 1)
                    log(f"Server error (HTTP {resp.status_code}). Sleeping {wait_s:.1f}s then retrying...")
                    time.sleep(wait_s)
                    continue

                resp.raise_for_status()
                try:
                    return resp.json(), resp
                except Exception:
                    log(f"Response is not JSON. url={url}")
                    return None, resp
            except Exception as e:
                last_exc = e
                wait_s = backoff * (attempt + 1)
                log(f"Request error: {e}. Sleeping {wait_s:.1f}s then retrying... url={url}")
                time.sleep(wait_s)

        log(f"Failed after retries. last_error={last_exc} url={url}")
        return None, None


class JsonApiCommentCrawler:
    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self.http = PoliteSession(cfg.get("request", {}) or {})
        self.dedup = set()

    def _dedup_key(self, record: CommentRecord) -> str:
        fields = self.cfg.get("dedup_key_fields") or ["comment_id", "comment_url", "content"]
        parts = []
        for f in fields:
            parts.append(normalize_str(getattr(record, f, "")))
        return "|".join(parts)

    def crawl(self) -> List[CommentRecord]:
        api = self.cfg.get("api", {}) or {}
        start_urls = api.get("start_urls") or []
        if not start_urls:
            raise ValueError("Missing config: api.start_urls")

        method = normalize_str(api.get("method", "GET")) or "GET"
        params_base = dict(api.get("params", {}) or {})
        data_base = dict(api.get("data", {}) or {})

        extract = self.cfg.get("extract", {}) or {}
        list_path = normalize_str(extract.get("list_path"))
        if not list_path:
            raise ValueError("Missing config: extract.list_path (JSON array path)")

        fields = extract.get("fields", {}) or {}
        username_path = fields.get("username", "")
        content_path = fields.get("content", "")
        time_path = fields.get("publish_time", "")
        like_path = fields.get("like_count", "")
        rating_path = fields.get("rating", "")
        id_path = fields.get("comment_id", "")

        comment_url_template = normalize_str(extract.get("comment_url_template", ""))

        pagination = self.cfg.get("pagination", {}) or {}
        page_type = normalize_str(pagination.get("type", "page"))
        max_pages = int(self.cfg.get("limits", {}).get("max_pages", 50))
        max_items = int(self.cfg.get("limits", {}).get("max_items", 2000))

        records: List[CommentRecord] = []

        for source_url in start_urls:
            log(f"Start: {source_url}")
            next_cursor = pagination.get("start_cursor")
            page = int(pagination.get("start_page", 1))

            for _ in range(max_pages):
                params = dict(params_base)
                data = dict(data_base)

                if page_type == "page":
                    page_param = normalize_str(pagination.get("page_param", "page"))
                    params[page_param] = page
                elif page_type == "offset":
                    offset_param = normalize_str(pagination.get("offset_param", "offset"))
                    limit_param = normalize_str(pagination.get("limit_param", "limit"))
                    limit_val = int(pagination.get("limit_value", 20))
                    params[offset_param] = (page - 1) * limit_val
                    params[limit_param] = limit_val
                elif page_type == "cursor":
                    cursor_param = normalize_str(pagination.get("cursor_param", "cursor"))
                    if next_cursor is not None and next_cursor != "":
                        params[cursor_param] = next_cursor
                else:
                    raise ValueError(f"Unsupported pagination.type: {page_type}")

                url = render_template(source_url, {"page": page, "cursor": next_cursor or ""})
                payload, resp = self.http.request_json(method, url, params=params, data=data)
                if payload is None:
                    break

                items = deep_list(payload, list_path)
                if not items:
                    log(f"No items. stop. page={page} url={url}")
                    break

                for it in items:
                    record = CommentRecord(
                        username=normalize_str(deep_get(it, username_path, "")),
                        content=normalize_str(deep_get(it, content_path, "")),
                        publish_time=normalize_str(deep_get(it, time_path, "")),
                        like_count=normalize_str(deep_get(it, like_path, "")),
                        rating=normalize_str(deep_get(it, rating_path, "")),
                        comment_id=normalize_str(deep_get(it, id_path, "")),
                        source_url=normalize_str(url),
                        comment_url=render_template(comment_url_template, {"comment_id": deep_get(it, id_path, ""), "source_url": url}),
                    )

                    key = self._dedup_key(record)
                    if key in self.dedup:
                        continue
                    self.dedup.add(key)
                    records.append(record)
                    if len(records) >= max_items:
                        log(f"Reached max_items={max_items}. stop.")
                        return records

                log(f"Fetched items={len(items)} total={len(records)} page={page}")

                if page_type == "cursor":
                    cursor_path = normalize_str(pagination.get("next_cursor_path", ""))
                    next_cursor = deep_get(payload, cursor_path, default=None) if cursor_path else None
                    if not next_cursor:
                        log("No next cursor. stop.")
                        break
                else:
                    page += 1

        return records


def save_to_xlsx(records: List[CommentRecord], out_path: str) -> None:
    df = pd.DataFrame([r.to_row() for r in records])
    df.to_excel(out_path, index=False, engine="openpyxl")


def load_config(path_str: str) -> Dict[str, Any]:
    with open(path_str, "r", encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    parser = argparse.ArgumentParser(description="Configurable comment crawler (JSON/Ajax).")
    parser.add_argument("--config", required=True, help="Path to config JSON.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    mode = normalize_str(cfg.get("mode", "json_api"))

    if mode != "json_api":
        raise ValueError("This project provides a JSON/Ajax crawler. For HTML parsing, add your own extractor.")

    crawler = JsonApiCommentCrawler(cfg)
    records = crawler.crawl()

    out_path = normalize_str(cfg.get("output", {}).get("excel_path"))
    if not out_path:
        out_path = os.path.join(os.getcwd(), "comments.xlsx")  # noqa: F821

    save_to_xlsx(records, out_path)
    log(f"Saved: {out_path} rows={len(records)}")


if __name__ == "__main__":
    main()
