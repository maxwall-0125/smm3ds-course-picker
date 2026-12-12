# -*- coding: utf-8 -*-
"""
3DS Course Picker - local server (ASCII filename for the .bat launcher)
- Serves 选关器.html / 选关数据.json / 封面/*.jpg
- POST /api/copy  copy selected .3ds into a target folder (E0001.3ds or keep name) + 选中清单.txt
- POST /api/open  open target folder in Explorer
Binds 127.0.0.1 only. Python standard library only.

All paths are derived from this file's own location, so the whole
"3DS关卡库" folder can be moved / renamed / copied to another drive or PC
as long as its internal structure is kept:
    3DS关卡库/
      选关器/picker_server.py  (this file)
      选关器/选关器.html
      选关器/选关数据.json
      封面/<id>.jpg
      01_简单/ ... 05_未评级/*.3ds
"""
import sys, io, os, json, re, shutil, threading, webbrowser, socket, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote

# Robust console output (Chinese prints). Never fatal if the console codepage is odd.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))          # directory of this script

def _is_lib_root(d):
    """A course-library root contains 封面/ or one of the 01_简单..05_未评级 folders."""
    if not d or not os.path.isdir(d):
        return False
    if os.path.isdir(os.path.join(d, "封面")) or os.path.isdir(os.path.join(d, "thumbs")):
        return True
    return any(os.path.isdir(os.path.join(d, x)) for x in
               ("01_简单", "02_普通", "03_困难", "04_极难", "05_未评级"))

def _detect_lib():
    """Locate the library root.

    Priority:
      1. env SMM_LIB_DIR
      2. <BASE>/3DS关卡库            (library unpacked inside the repo folder)
      3. <BASE parent>/3DS关卡库     (library unpacked next to the repo folder)
      4. BASE itself                 (script placed directly in the library root)
      5. BASE parent                 (legacy layout: 3DS关卡库/选关器/picker_server.py)
    """
    env = os.environ.get("SMM_LIB_DIR", "").strip()
    cands = []
    if env:
        cands.append(os.path.abspath(os.path.expandvars(os.path.expanduser(env))))
    cands += [
        os.path.join(BASE, "3DS关卡库"),
        os.path.join(os.path.dirname(BASE), "3DS关卡库"),
        BASE,
        os.path.dirname(BASE),
    ]
    for c in cands:
        if _is_lib_root(c):
            return os.path.normpath(c)
    return os.path.normpath(os.path.dirname(BASE))  # legacy fallback

LIB = _detect_lib()

def _detect_thumb_dir():
    for d in ("封面", "thumbs", "covers"):
        p = os.path.join(LIB, d)
        if os.path.isdir(p):
            return p
    return os.path.join(LIB, "封面")

THUMB_DIR = _detect_thumb_dir()

def _detect_data():
    for p in (os.path.join(BASE, "选关数据.json"),
              os.path.join(BASE, "data", "courses.json"),
              os.path.join(BASE, "courses.json"),
              os.path.join(LIB, "选关器", "选关数据.json")):
        if os.path.isfile(p):
            return p
    return os.path.join(BASE, "选关数据.json")

def _detect_html():
    for p in (os.path.join(BASE, "选关器.html"),
              os.path.join(BASE, "web", "index.html"),
              os.path.join(BASE, "index.html"),
              os.path.join(LIB, "选关器", "选关器.html")):
        if os.path.isfile(p):
            return p
    return os.path.join(BASE, "选关器.html")

DATA_JSON = _detect_data()
HTML_FILE = _detect_html()
DEFAULT_TARGET = os.path.normpath(os.path.join(LIB, "..", "交付包", "待导入_选中关卡"))
LOG_FILE = os.path.join(BASE, "启动日志.txt")

# Mirror every console line to 启动日志.txt so a double-click failure can be diagnosed.
class _Tee:
    def __init__(self, *streams):
        self.streams = streams
    def write(self, data):
        for s in self.streams:
            try:
                s.write(data); s.flush()
            except Exception:
                pass
    def flush(self):
        for s in self.streams:
            try:
                s.flush()
            except Exception:
                pass

try:
    _logf = open(LOG_FILE, "w", encoding="utf-8")
    sys.stdout = _Tee(sys.stdout, _logf)
    sys.stderr = _Tee(sys.stderr, _logf)
    import datetime
    print("=" * 60)
    print("启动时间:", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("Python  :", sys.executable, "|", sys.version.split()[0])
    print("BASE    :", BASE)
    print("LIB     :", LIB)
    print("日志文件:", LOG_FILE)
except Exception as _e:
    _logf = None
    print("[警告] 无法写启动日志:", repr(_e))

ID_RE = re.compile(r"^[0-9a-f]{24}$")
SAFE_REL_RE = re.compile(r"^(0[1-5]_[^\\/]+)[\\/](SMB1|SMB3|SMW|NSMBU)[\\/].+\.3ds$", re.I)

def safe_join_lib(rel):
    """Normalize a relative path and ensure it stays inside LIB and is a valid course path."""
    if not rel or not isinstance(rel, str):
        return None
    rel = rel.replace("/", "\\")
    if not SAFE_REL_RE.match(rel):
        return None
    abs_p = os.path.normpath(os.path.join(LIB, rel))
    if os.path.commonpath([abs_p, LIB]) != LIB:
        return None
    return abs_p

def ensure_target(target):
    t = (target or "").strip() or DEFAULT_TARGET
    t = os.path.normpath(os.path.expandvars(os.path.expanduser(t)))
    if not os.path.isabs(t):
        t = os.path.normpath(os.path.join(LIB, t))
    os.makedirs(t, exist_ok=True)
    return t

class Handler(BaseHTTPRequestHandler):
    server_version = "SMMPicker/1.1"

    def log_message(self, fmt, *args):
        pass  # quiet; enable for debugging

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        if path in ("/", "/index.html"):
            try:
                with open(HTML_FILE, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            except FileNotFoundError:
                self._send(500, "选关器.html 缺失", "text/plain; charset=utf-8")
            return
        if path == "/data":
            try:
                with open(DATA_JSON, "rb") as f:
                    self._send(200, f.read(), "application/json; charset=utf-8")
            except FileNotFoundError:
                self._json({"error": "选关数据.json 尚未生成"}, 503)
            return
        m = re.match(r"^/thumb/([0-9a-f]{24})\.jpg$", path)
        if m:
            fp = os.path.join(THUMB_DIR, m.group(1) + ".jpg")
            if os.path.isfile(fp):
                with open(fp, "rb") as f:
                    self._send(200, f.read(), "image/jpeg",
                               {"Cache-Control": "max-age=86400"})
            else:
                self._send(404, b"", "image/jpeg")
            return
        self._send(404, "not found", "text/plain; charset=utf-8")

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/copy":
            self.handle_copy()
        elif u.path == "/api/open":
            self.handle_open()
        else:
            self._json({"error": "not found"}, 404)

    def _read_json_body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        if n <= 0 or n > 64 * 1024 * 1024:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def handle_copy(self):
        body = self._read_json_body()
        items = body.get("items") or []
        if not isinstance(items, list) or not items:
            self._json({"ok": False, "error": "没有选中任何关卡"}, 400); return
        mode = body.get("mode", "number")  # number | keep
        clean = bool(body.get("clean", False))
        target = ensure_target(body.get("target", ""))

        if clean:
            for fn in os.listdir(target):
                if fn.lower().endswith(".3ds"):
                    try: os.remove(os.path.join(target, fn))
                    except Exception: pass

        copied, failed, used_names = [], [], set()
        for idx, it in enumerate(items, 1):
            rel = it.get("rel", "") if isinstance(it, dict) else ""
            src = safe_join_lib(rel)
            title = (it.get("title", "") if isinstance(it, dict) else "") or ""
            if not src or not os.path.isfile(src):
                failed.append({"rel": rel, "title": title, "error": "源文件不存在或路径非法"})
                continue
            if mode == "number":
                dst_name = f"E{idx:04d}.3ds"
            else:
                base = os.path.basename(src)
                dst_name = base
                stem, ext = os.path.splitext(base)
                k = 2
                while dst_name.lower() in used_names or os.path.exists(os.path.join(target, dst_name)):
                    dst_name = f"{stem}_{k}{ext}"; k += 1
            used_names.add(dst_name.lower())
            dst = os.path.join(target, dst_name)
            try:
                shutil.copy2(src, dst)
                copied.append({"from": rel, "to": dst_name, "title": title,
                               "maker": it.get("maker", "") if isinstance(it, dict) else "",
                               "stars": it.get("stars", "") if isinstance(it, dict) else "",
                               "style": it.get("style", "") if isinstance(it, dict) else "",
                               "theme": it.get("theme", "") if isinstance(it, dict) else ""})
            except Exception as e:
                failed.append({"rel": rel, "title": title, "error": repr(e)})

        # manifest
        try:
            lines = ["# 选中关卡导入清单（由封面选关器生成）",
                     f"# 共 {len(copied)} 关，命名模式：{'连续编号 E0001…' if mode=='number' else '保留原文件名'}",
                     ""]
            for c in copied:
                lines.append(f'{c["to"]}\t{c["title"]}\t{c["maker"]}\t★{c["stars"] or "-"}\t{c["style"]}\t{c["theme"]}\t{c["from"]}')
            with open(os.path.join(target, "选中清单.txt"), "w", encoding="utf-8-sig") as f:
                f.write("\n".join(lines))
        except Exception as e:
            failed.append({"rel": "(清单)", "title": "", "error": "清单写入失败: " + repr(e)})

        self._json({"ok": True, "target": target, "copied": copied, "failed": failed,
                    "count": len(copied), "failCount": len(failed)})

    def handle_open(self):
        body = self._read_json_body()
        target = ensure_target(body.get("path", ""))
        try:
            if sys.platform.startswith("win"):
                os.startfile(target)  # noqa
            elif sys.platform == "darwin":
                subprocess.Popen(["open", target])
            else:
                subprocess.Popen(["xdg-open", target])
            self._json({"ok": True, "target": target})
        except Exception as e:
            self._json({"ok": False, "error": repr(e), "target": target}, 500)

def free_port(start=None):
    # SMM_PORT lets users / tests pin a port; otherwise auto-pick from 8765.
    if start is None:
        env_port = os.environ.get("SMM_PORT", "").strip()
        if env_port.isdigit():
            start = int(env_port)
        else:
            start = 8765
    for p in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p)); return p
            except OSError:
                continue
    raise RuntimeError("找不到可用端口 8765-8814")

def open_browser(url):
    # webbrowser module first; fall back to the OS shell association (os.startfile)
    try:
        if webbrowser.open(url):
            return
    except Exception as e:
        print("[提示] webbrowser.open 失败:", repr(e))
    try:
        if sys.platform.startswith("win"):
            os.startfile(url)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", url])
        else:
            subprocess.Popen(["xdg-open", url])
    except Exception as e:
        print("[警告] 无法自动打开浏览器，请手动复制地址到浏览器：", url, "| 原因:", repr(e))

def _run():
    if not os.path.isfile(DATA_JSON):
        print("[警告] 选关数据.json 还没生成。")
        print("       网页能打开，但列表会为空；生成完成后刷新即可。")
    port = free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print("=" * 64)
    print("  3DS Course Picker is running")
    print("  URL :", url)
    print("  LIB :", LIB)
    print("  DATA:", DATA_JSON, "(exists)" if os.path.isfile(DATA_JSON) else "(MISSING)")
    print("  THUMBS:", THUMB_DIR, "(exists)" if os.path.isdir(THUMB_DIR) else "(MISSING)")
    print("  Target(default):", DEFAULT_TARGET)
    print("  浏览器若没自动弹出，请手动复制上面的 URL 到 Edge/Chrome。")
    print("  Close this window to stop the server.")
    print("=" * 64)
    if not os.environ.get("SMM_NO_BROWSER", "").strip():
        threading.Timer(0.8, lambda: open_browser(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()

def main():
    try:
        _run()
    except Exception:
        import traceback
        traceback.print_exc()
        print("\n[严重错误] 服务启动失败，完整信息已写入 启动日志.txt")
        try:
            input("按回车键关闭窗口...")
        except Exception:
            pass

if __name__ == "__main__":
    main()
