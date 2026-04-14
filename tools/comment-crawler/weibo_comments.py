import argparse
import os
import random
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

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


def strip_html(text: str) -> str:
    t = normalize_str(text)
    if not t:
        return ""
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.IGNORECASE)
    t = re.sub(r"<[^>]+>", "", t)
    return t.strip()


def cookie_get(cookie: str, key: str) -> str:
    if not cookie:
        return ""
    m = re.search(rf"(?:^|;\s*){re.escape(key)}=([^;]+)", cookie)
    return m.group(1) if m else ""


@dataclass(frozen=True)
class Comment:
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


class WeiboClient:
    def __init__(
        self,
        cookie: str,
        referer: str,
        delay_min: float = 0.8,
        delay_max: float = 2.0,
        timeout_seconds: float = 20.0,
        max_retries: int = 3,
    ) -> None:
        self.session = requests.Session()
        self.cookie = cookie
        self.referer = referer
        self.delay_min = delay_min
        self.delay_max = max(delay_max, delay_min)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.ua = None
        try:
            self.ua = UserAgent()
        except Exception:
            self.ua = None

    def _headers(self) -> Dict[str, str]:
        xsrf = cookie_get(self.cookie, "XSRF-TOKEN")
        h = {
            "accept": "application/json, text/plain, */*",
            "accept-language": "zh-CN,zh;q=0.9,en;q=0.8",
            "user-agent": self.ua.random if self.ua else "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "referer": self.referer,
            "x-requested-with": "XMLHttpRequest",
        }
        if xsrf:
            h["x-xsrf-token"] = xsrf
        if self.cookie:
            h["cookie"] = self.cookie
        return h

    def _sleep(self) -> None:
        time.sleep(random.uniform(self.delay_min, self.delay_max))

    def get_json(self, url: str, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            self._sleep()
            try:
                resp = self.session.get(
                    url,
                    params=params,
                    headers=self._headers(),
                    timeout=self.timeout_seconds,
                )
                if resp.status_code in (401, 403):
                    log(f"HTTP {resp.status_code}. Cookie/权限不足或登录失效。")
                    return None
                if resp.status_code == 429:
                    wait_s = (attempt + 1) * 2
                    log(f"HTTP 429 限速，等待 {wait_s}s 重试...")
                    time.sleep(wait_s)
                    continue
                resp.raise_for_status()
                return resp.json()
            except Exception as e:
                last_exc = e
                wait_s = (attempt + 1) * 1.5
                log(f"请求失败: {e}，等待 {wait_s:.1f}s 重试... ({attempt + 1}/{self.max_retries + 1})")
                time.sleep(wait_s)
        log(f"请求多次失败，last_error={last_exc}")
        return None

    def resolve_post(self, weibo_url: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Try to resolve numeric mblog id from a weibo URL.
        If the URL contains a base62 "mid" segment, call statuses/show to get numeric id.
        """
        m = re.search(r"weibo\.com/\d+/([0-9A-Za-z]+)", weibo_url)
        if not m:
            return None, None
        mid = m.group(1)
        show_api = "https://weibo.com/ajax/statuses/show"
        payload = self.get_json(
            show_api,
            {
                "id": mid,
                "locale": "zh-CN",
                "isGetLongText": "true",
            },
        )
        if not payload:
            return None, None
        resolved = normalize_str(payload.get("id") or payload.get("idstr") or "")
        uid = normalize_str(deep_get(payload, "user.id", "")) or normalize_str(deep_get(payload, "user.idstr", ""))
        return (resolved or None), (uid or None)


def extract_comment_items(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    # Try common shapes
    for path in ("data.data", "data", "comments", "data.list"):
        v = deep_get(payload, path, default=None)
        if isinstance(v, list):
            return v
    return []


def next_max_id(payload: Dict[str, Any]) -> str:
    v = payload.get("max_id")
    if v is None:
        v = deep_get(payload, "data.max_id", default="")
    return normalize_str(v)


def next_max_id_type(payload: Dict[str, Any]) -> str:
    v = payload.get("max_id_type")
    if v is None:
        v = deep_get(payload, "data.max_id_type", default="")
    return normalize_str(v)


def total_number(payload: Dict[str, Any]) -> str:
    v = payload.get("total_number")
    if v is None:
        v = deep_get(payload, "data.total_number", default="")
    return normalize_str(v)


def crawl_weibo_comments(
    client: WeiboClient,
    mblog_id: str,
    uid: Optional[str],
    page_size: int,
    max_pages: int,
    max_items: int,
    flow: str,
    fetch_level: str,
    is_mix: str,
    start_max_id: str,
) -> List[Comment]:
    api = "https://weibo.com/ajax/statuses/buildComments"
    dedup = set()
    out: List[Comment] = []
    dup_skipped = 0

    max_id = normalize_str(start_max_id)
    max_id_type = ""
    for page in range(1, max_pages + 1):
        is_reload = "1" if page == 1 else "0"
        params = {
            "flow": flow,
            "is_reload": is_reload,
            "id": mblog_id,
            "is_show_bulletin": "2",
            "is_mix": is_mix,
            "max_id": max_id if max_id != "" else "0",
            "count": str(page_size),
            "fetch_level": fetch_level,
            "locale": "zh-CN",
        }
        if uid:
            params["uid"] = uid
        if max_id_type:
            params["max_id_type"] = max_id_type
        payload = client.get_json(api, params=params)
        if not payload:
            break

        items = extract_comment_items(payload)
        if not items:
            total = total_number(payload)
            if total and normalize_str(total).isdigit() and int(total) > len(out):
                log(
                    f"无更多评论（接口返回空列表），停止。page={page} total_number={total} fetched={len(out)}"
                )
                log(
                    "提示：该接口在你当前账号/风控/可见范围下只返回部分评论；"
                    "想拿到更多通常需要切换页面筛选（按时间/按热度）、更换接口或获取更高权限。"
                )
            else:
                log(f"无更多评论，停止。page={page}")
            break

        for it in items:
            comment_id = normalize_str(it.get("id") or it.get("idstr") or "")
            username = normalize_str(deep_get(it, "user.screen_name", "")) or normalize_str(deep_get(it, "user.name", ""))
            content = normalize_str(it.get("text_raw") or strip_html(normalize_str(it.get("text", ""))))
            publish_time = normalize_str(it.get("created_at") or "")
            like_count = normalize_str(it.get("like_counts") or it.get("like_count") or "")
            rating = ""
            source_url = client.referer
            comment_url = f"https://weibo.com/comment/{comment_id}" if comment_id else ""

            key = comment_id or f"{username}|{publish_time}|{content}"
            if key in dedup:
                dup_skipped += 1
                continue
            dedup.add(key)
            out.append(
                Comment(
                    username=username,
                    content=content,
                    publish_time=publish_time,
                    like_count=like_count,
                    rating=rating,
                    comment_id=comment_id,
                    source_url=source_url,
                    comment_url=comment_url,
                )
            )
            if len(out) >= max_items:
                log(f"达到 max_items={max_items}，停止。")
                return out

        new_max_id = next_max_id(payload)
        new_max_id_type = next_max_id_type(payload)
        total = total_number(payload)
        total_hint = f" total_number={total}" if total else ""
        log(
            f"page={page} items={len(items)} total={len(out)} dup_skipped={dup_skipped}{total_hint} "
            f"next_max_id={new_max_id} next_max_id_type={new_max_id_type}"
        )
        if not new_max_id or new_max_id == "0" or new_max_id == max_id:
            if total and normalize_str(total).isdigit() and int(total) > len(out):
                log(
                    "提示：接口返回的 total_number 大于已抓取数量，但 max_id 已结束。"
                    "这通常表示该接口当前只返回部分评论（例如仅热评/部分可见评论），不是脚本分页问题。"
                )
            break
        max_id = new_max_id
        max_id_type = new_max_id_type

    return out


def ensure_out_path(out_path: str) -> str:
    out_path = os.path.abspath(out_path)
    out_dir = os.path.dirname(out_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    return out_path


def save_xlsx(comments: List[Comment], out_path: str) -> str:
    df = pd.DataFrame([c.to_row() for c in comments])
    out_path = ensure_out_path(out_path)
    try:
        df.to_excel(out_path, index=False, engine="openpyxl")
        return out_path
    except PermissionError:
        base, ext = os.path.splitext(out_path)
        fallback = f"{base}_{time.strftime('%Y%m%d_%H%M%S')}{ext or '.xlsx'}"
        log(f"无法写入文件（可能被 Excel 打开占用）：{out_path}")
        log(f"改为写入：{fallback}")
        df.to_excel(fallback, index=False, engine="openpyxl")
        return fallback


def main() -> None:
    parser = argparse.ArgumentParser(description="Weibo comment crawler (requires your own valid cookie).")
    parser.add_argument("--url", help="Weibo post URL. Example: https://weibo.com/3625607515/QAtxJhYXt")
    parser.add_argument("--id", help="Weibo numeric mblog id. Example: 5286933754285903")
    parser.add_argument("--uid", help="Weibo author uid (optional, from buildComments uid=).", default="")
    parser.add_argument("--cookie", help="Weibo cookie string. Prefer env WEIBO_COOKIE.", default="")
    parser.add_argument("--out", help="Output xlsx path.", default="weibo_comments.xlsx")
    parser.add_argument("--out-dir", help="Output directory (optional). If set, --out can be a filename.", default="")
    parser.add_argument("--page-size", type=int, default=20)
    parser.add_argument("--max-pages", type=int, default=50)
    parser.add_argument("--max-items", type=int, default=5000)
    parser.add_argument("--flow", default="0", help="buildComments flow param. Try 1 if results are limited.")
    parser.add_argument("--fetch-level", default="0", help="buildComments fetch_level param.")
    parser.add_argument("--is-mix", default="0", help="buildComments is_mix param. Try 1 if results are limited.")
    parser.add_argument("--start-max-id", default="", help="Start max_id. Usually empty/0; keep default unless testing.")
    args = parser.parse_args()

    cookie = args.cookie or os.environ.get("WEIBO_COOKIE", "")
    if not cookie:
        raise SystemExit("Missing cookie. Provide --cookie or set env WEIBO_COOKIE.")

    referer = args.url or os.environ.get("WEIBO_REFERER", "")
    if not referer and args.id:
        referer = f"https://weibo.com/detail/{args.id}"
    if not referer:
        raise SystemExit("Missing --url (as referer) or env WEIBO_REFERER.")

    client = WeiboClient(cookie=cookie, referer=referer)

    out_path = args.out
    if args.out_dir:
        out_path = os.path.join(args.out_dir, out_path)

    mblog_id = args.id
    uid: Optional[str] = None
    if args.uid:
        uid = normalize_str(args.uid) or None
    if not mblog_id and args.url:
        resolved_id, resolved_uid = client.resolve_post(args.url)
        if resolved_id:
            mblog_id = resolved_id
            uid = uid or resolved_uid
            log(f"Resolved mblog id: {mblog_id} uid: {uid or ''}".strip())
        else:
            raise SystemExit("无法从 URL 解析出 numeric id。请用 --id 传入 Network 里 buildComments 的 id 参数。")

    if not mblog_id:
        raise SystemExit("Missing --id or --url.")

    log(f"Target url={referer}")
    log(f"mblog_id={mblog_id} uid={uid or ''}".strip())
    log(f"out={os.path.abspath(out_path)} page_size={args.page_size} max_pages={args.max_pages} max_items={args.max_items}")
    log(f"flow={args.flow} fetch_level={args.fetch_level} is_mix={args.is_mix} start_max_id={args.start_max_id}")

    comments = crawl_weibo_comments(
        client=client,
        mblog_id=mblog_id,
        uid=uid,
        page_size=args.page_size,
        max_pages=args.max_pages,
        max_items=args.max_items,
        flow=normalize_str(args.flow) or "0",
        fetch_level=normalize_str(args.fetch_level) or "0",
        is_mix=normalize_str(args.is_mix) or "0",
        start_max_id=normalize_str(args.start_max_id),
    )
    saved_path = save_xlsx(comments, out_path)
    log(f"Saved: {saved_path} rows={len(comments)}")


if __name__ == "__main__":
    main()
