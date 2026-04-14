import json
import os
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
import socketserver
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse


ROOT_DIR = os.path.abspath(os.path.dirname(__file__))
PY_EXE = os.path.join(ROOT_DIR, ".runtime", "python", "python.exe")
WEIBO_SCRIPT = os.path.join(ROOT_DIR, "weibo_comments.py")


def html_page() -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Weibo Comment Crawler UI</title>
  <style>
    body {{ font-family: -apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica,Arial; margin: 24px; }}
    .row {{ display: flex; gap: 16px; flex-wrap: wrap; }}
    label {{ display: block; font-size: 12px; color: #333; margin-bottom: 6px; }}
    input, textarea, select {{ width: 360px; max-width: 100%; padding: 8px; border: 1px solid #ccc; border-radius: 6px; }}
    textarea {{ height: 100px; }}
    .card {{ border: 1px solid #e5e5e5; border-radius: 10px; padding: 16px; margin-bottom: 16px; }}
    button {{ padding: 10px 14px; border: 0; border-radius: 8px; background: #1677ff; color: #fff; cursor: pointer; }}
    button:disabled {{ background: #9dbdfc; cursor: not-allowed; }}
    pre {{ background: #0b1020; color: #e7e7e7; padding: 12px; border-radius: 10px; overflow: auto; max-height: 420px; }}
    .hint {{ font-size: 12px; color: #666; }}
    .ok {{ color: #1677ff; }}
    .warn {{ color: #b35c00; }}
  </style>
</head>
<body>
  <h2>微博评论爬虫（本地 UI）</h2>
  <div class="hint">说明：本工具只是在本机调用 <code>{os.path.basename(WEIBO_SCRIPT)}</code>，需要你有权限并提供有效 Cookie。不要把 Cookie 发给别人。</div>

  <div class="card">
    <div class="row">
      <div>
        <label>微博 URL（推荐填写）</label>
        <input id="url" placeholder="https://weibo.com/7191533806/Qzljh5OVS?from=feed"/>
      </div>
      <div>
        <label>mblog id（Network buildComments 里的 id=）</label>
        <input id="id" placeholder="5286933754285903"/>
      </div>
      <div>
        <label>uid（Network buildComments 里的 uid=，可选但建议填）</label>
        <input id="uid" placeholder="3625607515"/>
      </div>
    </div>
    <div class="row" style="margin-top:12px;">
      <div>
        <label>最大条数（max-items）</label>
        <input id="max_items" value="5000"/>
      </div>
      <div>
        <label>最大页数（max-pages）</label>
        <input id="max_pages" value="200"/>
      </div>
      <div>
        <label>每页条数（page-size）</label>
        <input id="page_size" value="50"/>
      </div>
    </div>
    <div class="row" style="margin-top:12px;">
      <div>
        <label>flow</label>
        <select id="flow">
          <option value="0" selected>0</option>
          <option value="1">1（有时能拿到更多）</option>
        </select>
      </div>
      <div>
        <label>is_mix</label>
        <select id="is_mix">
          <option value="0" selected>0</option>
          <option value="1">1（有时能拿到更多）</option>
        </select>
      </div>
      <div>
        <label>输出目录（可选，留空则保存到项目目录）</label>
        <input id="out_dir" placeholder="D:\\data\\weibo"/>
      </div>
      <div>
        <label>输出文件名</label>
        <input id="out" value="weibo_comments.xlsx"/>
      </div>
    </div>
    <div style="margin-top:12px;">
      <label>Cookie（可选：不填则使用环境变量 WEIBO_COOKIE；建议只在本机使用）</label>
      <textarea id="cookie" placeholder="XSRF-TOKEN=...; SUB=...; WBPSESS=..."></textarea>
      <div class="hint">如果你不想在网页里填 Cookie，可以在启动 UI 的终端里先设置环境变量：<code>WEIBO_COOKIE</code>。</div>
    </div>

    <div style="margin-top:12px;">
      <button id="startBtn" onclick="startJob()">开始爬取</button>
      <span id="status" class="hint"></span>
    </div>
  </div>

  <div class="card">
    <div class="hint">运行日志</div>
    <pre id="log"></pre>
  </div>

<script>
let jobId = null;
let lastLine = 0;

function val(id) {{ return document.getElementById(id).value; }}

function appendLog(lines) {{
  const el = document.getElementById('log');
  for (const line of lines) el.textContent += line + "\\n";
  el.scrollTop = el.scrollHeight;
}}

async function startJob() {{
  document.getElementById('startBtn').disabled = true;
  document.getElementById('log').textContent = '';
  document.getElementById('status').textContent = '启动中...';
  lastLine = 0;

  const payload = {{
    url: val('url'),
    id: val('id'),
    uid: val('uid'),
    max_items: val('max_items'),
    max_pages: val('max_pages'),
    page_size: val('page_size'),
    flow: val('flow'),
    is_mix: val('is_mix'),
    out_dir: val('out_dir'),
    out: val('out'),
    cookie: val('cookie')
  }};

  const resp = await fetch('/start', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify(payload)
  }});
  const data = await resp.json();
  if (!data.ok) {{
    document.getElementById('status').textContent = '启动失败：' + data.error;
    document.getElementById('startBtn').disabled = false;
    return;
  }}

  jobId = data.job_id;
  document.getElementById('status').textContent = '运行中... job=' + jobId;
  poll();
}}

async function poll() {{
  if (!jobId) return;
  const resp = await fetch('/logs?job=' + encodeURIComponent(jobId) + '&from=' + lastLine);
  const data = await resp.json();
  if (data.lines && data.lines.length) {{
    appendLog(data.lines);
    lastLine = data.next_from;
  }}
  if (data.done) {{
    const statusEl = document.getElementById('status');
    if (data.exit_code === 0) {{
      statusEl.innerHTML = '<span class="ok">完成</span> 输出：<code>' + (data.saved_path || '') + '</code>';
    }} else {{
      statusEl.innerHTML = '<span class="warn">失败</span> exit_code=' + data.exit_code;
    }}
    document.getElementById('startBtn').disabled = false;
    return;
  }}
  setTimeout(poll, 800);
}}
</script>
</body>
</html>
"""


class Job:
    def __init__(self, cmd: List[str], env: Dict[str, str]) -> None:
        self.id = str(uuid.uuid4())
        self.cmd = cmd
        self.env = env
        self.lines: List[str] = []
        self.done = False
        self.exit_code: Optional[int] = None
        self.saved_path: str = ""

        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _push(self, line: str) -> None:
        with self._lock:
            self.lines.append(line)

    def _run(self) -> None:
        self._push("CMD: " + " ".join(self.cmd))
        try:
            proc = subprocess.Popen(
                self.cmd,
                cwd=ROOT_DIR,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.stdout is not None
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                self._push(line)
                if "Saved:" in line:
                    # best-effort parse: "Saved: <path> rows=..."
                    parts = line.split("Saved:", 1)
                    if len(parts) == 2:
                        self.saved_path = parts[1].strip().split(" rows=", 1)[0].strip()
            proc.wait()
            self.exit_code = proc.returncode
        except Exception as e:
            self._push(f"ERROR: {e}")
            self.exit_code = 1
        finally:
            self.done = True

    def get_lines(self, from_idx: int) -> Tuple[List[str], int]:
        with self._lock:
            if from_idx < 0:
                from_idx = 0
            return self.lines[from_idx:], len(self.lines)


JOBS: Dict[str, Job] = {}


class ReuseHTTPServer(HTTPServer):
    allow_reuse_address = True


def build_cmd(payload: Dict[str, str]) -> List[str]:
    cmd = [PY_EXE, WEIBO_SCRIPT]

    url = (payload.get("url") or "").strip()
    mid = (payload.get("id") or "").strip()
    uid = (payload.get("uid") or "").strip()

    if url:
        cmd += ["--url", url]
    if mid:
        cmd += ["--id", mid]
    if uid:
        cmd += ["--uid", uid]

    out = (payload.get("out") or "weibo_comments.xlsx").strip()
    out_dir = (payload.get("out_dir") or "").strip()
    if out_dir:
        cmd += ["--out-dir", out_dir]
    cmd += ["--out", out]

    for k, arg in (
        ("max_items", "--max-items"),
        ("max_pages", "--max-pages"),
        ("page_size", "--page-size"),
        ("flow", "--flow"),
        ("is_mix", "--is-mix"),
    ):
        v = (payload.get(k) or "").strip()
        if v:
            cmd += [arg, v]

    start_max_id = (payload.get("start_max_id") or "").strip()
    if start_max_id:
        cmd += ["--start-max-id", start_max_id]

    return cmd


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: Dict[str, object]) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _text(self, code: int, text: str, ctype: str = "text/html; charset=utf-8") -> None:
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._text(200, html_page())
            return
        if parsed.path == "/logs":
            q = parse_qs(parsed.query)
            job_id = (q.get("job") or [""])[0]
            from_idx = int((q.get("from") or ["0"])[0])
            job = JOBS.get(job_id)
            if not job:
                self._json(404, {"ok": False, "error": "job not found"})
                return
            lines, next_from = job.get_lines(from_idx)
            self._json(
                200,
                {
                    "ok": True,
                    "lines": lines,
                    "next_from": next_from,
                    "done": job.done,
                    "exit_code": job.exit_code,
                    "saved_path": job.saved_path,
                },
            )
            return
        self._text(404, "Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/start":
            self._json(404, {"ok": False, "error": "not found"})
            return

        length = int(self.headers.get("Content-Length") or "0")
        body = self.rfile.read(length) if length > 0 else b""
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception:
            payload = {k: v[0] for k, v in parse_qs(body.decode("utf-8", errors="ignore")).items()}

        if not os.path.exists(PY_EXE):
            self._json(500, {"ok": False, "error": f"python runtime not found: {PY_EXE}. Run setup.ps1 first."})
            return

        cmd = build_cmd(payload)
        if "--id" not in cmd and "--url" not in cmd:
            self._json(400, {"ok": False, "error": "Please provide url or id."})
            return

        env = dict(os.environ)
        cookie = (payload.get("cookie") or "").strip()
        if cookie:
            env["WEIBO_COOKIE"] = cookie

        job = Job(cmd=cmd, env=env)
        JOBS[job.id] = job
        self._json(200, {"ok": True, "job_id": job.id})


def main() -> None:
    host = os.environ.get("UI_HOST", "127.0.0.1")
    port = int(os.environ.get("UI_PORT", "8787"))
    last_err: Optional[Exception] = None
    for p in range(port, port + 10):
        try:
            httpd = ReuseHTTPServer((host, p), Handler)
            print(f"UI server: http://{host}:{p}", flush=True)
            httpd.serve_forever()
            return
        except OSError as e:
            last_err = e
            continue
    raise SystemExit(f"Failed to bind UI server on {host}:{port}-{port+9}. last_error={last_err}")


if __name__ == "__main__":
    main()
