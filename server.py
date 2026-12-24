"""网页 + 评分接口。电脑用 http://localhost，手机用局域网 HTTPS。录音只在内存中评分，不落盘、不传到互联网。"""
import json, os, re, socket, sys, threading, traceback, webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
import numpy as np
import lan
import scorer

ROOT = scorer.ROOT / "app"
PORT = int(os.environ.get("PORT", 8765))
LAN_PORT = int(os.environ.get("LAN_PORT", 8768))
phone = {"url": None, "svg": None}  # 手机访问地址与二维码
_items, _stamp = {}, None


def items():
    """句库更新后自动重新加载,不必重启。"""
    global _items, _stamp
    f = ROOT / "data.json"
    m = f.stat().st_mtime_ns
    if m != _stamp:
        _items, _stamp = {i["id"]: i for i in json.loads(f.read_text())}, m
    return _items


MAX_BODY = 16000 * 4 * 20  # 20 秒 float32
lock = threading.Lock()


class LanServer(ThreadingHTTPServer):
    """TLS 握手放到各连接自己的线程里，一台手机卡住不影响别人。"""

    def __init__(self, addr, handler, ctx):
        self.ctx = ctx
        super().__init__(addr, handler)

    def finish_request(self, request, client):
        request.settimeout(30)
        if request.recv(1, socket.MSG_PEEK) not in (b"\x16", b""):  # 不是 TLS:地址漏写了 https，跳转过去
            request.recv(65536)
            return request.sendall(f"HTTP/1.1 302 Found\r\nLocation: {phone['url']}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        with self.ctx.wrap_socket(request, server_side=True) as s:
            super().finish_request(s, client)

    def handle_error(self, request, client):
        if not isinstance(sys.exc_info()[1], OSError):  # 手机断网、未信任证书等属正常情况
            super().handle_error(request, client)


class H(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        """音频支持 Range 请求:Safari 播放和点词跳播都需要。"""
        if self.path == "/api/phone":
            return self.reply(200, phone)
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        name = re.fullmatch(r"/audio/(\d{3,4}-[fm]\.mp3)", urlparse(self.path).path)
        f = ROOT / "audio" / name[1] if name else None
        if not (m and f and f.is_file()):
            return super().do_GET()
        data = f.read_bytes()
        a, b = int(m[1]), min(int(m[2] or len(data) - 1), len(data) - 1)
        if a > b:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{len(data)}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(206)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        self.wfile.write(data[a:b + 1])

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        u = urlparse(self.path)
        if u.path != "/api/score" or not 0 < n <= MAX_BODY or n % 4:
            self.close_connection = True
            return self.reply(400, dict(ok=False, error="请求无效或录音过长。"))
        pcm = np.frombuffer(self.rfile.read(n), "<f4")
        q = parse_qs(u.query)
        try:
            item = items()[int(q["id"][0])]
            m = item["marks"].get(q.get("voice", ["f"])[0]) or next(iter(item["marks"].values()), None)
            with lock:
                r = scorer.score(np.nan_to_num(pcm), item, m[-1][1] - m[0][0] if m else None)
            self.reply(200, r)
        except (KeyError, ValueError):
            self.reply(400, dict(ok=False, error="找不到这句话。"))
        except Exception:
            traceback.print_exc()
            self.reply(500, dict(ok=False, error="评分出错，请看终端里的报错信息。"))


def serve_lan():
    ip = lan.address()
    if not ip:
        return print("没有检测到局域网，手机暂时无法访问。连上 Wi-Fi 后重新启动即可。", flush=True)
    try:
        s = LanServer(("0.0.0.0", LAN_PORT), H, lan.context(ip))
        url = f"https://{ip}:{LAN_PORT}"
        phone.update(url=url, svg=lan.qr_svg(url))
    except Exception as e:
        return print(f"手机访问没有开启:{e}", flush=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    print(f"手机访问(同一 Wi-Fi):{url}\n  首次打开会提示证书不受信任，选择继续访问即可。", flush=True)


if __name__ == "__main__":
    url = f"http://localhost:{PORT}"
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:
        print(f"端口 {PORT} 已被占用，可能软件已经在运行:{url}")
        webbrowser.open(url)
        sys.exit()
    threading.Thread(target=scorer.session, daemon=True).start()  # 预热模型
    print(f"开口 1000 句 已启动:{url}", flush=True)
    serve_lan()
    print("关闭此窗口即退出。", flush=True)
    if "--no-open" not in sys.argv:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
