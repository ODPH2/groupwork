"""LINE 接頭（adapter）雛形：照 contract/webhook.md 寫好的。只多用一個套件：python-dotenv。

放在 repo 最上層（和 bot.py 同一層）。你們**不用改這個檔案**，只要：
  1. 填 LINE_CHANNEL_SECRET、LINE_CHANNEL_ACCESS_TOKEN：
     筆電 → 複製 .env.example 成 .env 再填；Colab → 放 Secrets（啟動器會幫你放進環境變數）
  2. 接真的 LINE：     python -X utf8 server.py
     給 score.py 測：  python -X utf8 server.py --test      （回覆改送到 score.py 的模擬 LINE）

它做的事：驗簽章 → 把 LINE 的訊息變成契約的 Event → 呼叫 bot.handle() → 把 Reply 用 LINE 的
reply API 送回群組。點餐邏輯全部在 bot.py，這裡一行都沒有：這就是 ports and adapters。
"""
import argparse
import base64
import dataclasses
import datetime
import hashlib
import hmac
import http.server
import json
import os
import pathlib
import queue
import sys
import tempfile
import threading
import traceback
import urllib.parse
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(HERE / "tools"), str(REPO_ROOT)]
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)   # 每行馬上寫進 server.log

# ── 設定 ──────────────────────────────────────────────────────────────────
p = argparse.ArgumentParser(description="團購機器人的 LINE 接頭")
p.add_argument("--test", action="store_true", help="給 score.py 測：回覆、下載都改送到模擬 LINE")
p.add_argument("--port", type=int, help="不用 .env 的 PORT（例如同一台機器再開一個測試用的）")
p.add_argument("--mock", default="http://127.0.0.1:8766", help="模擬 LINE 的網址（score.py 的 --mock-port）")
args = p.parse_args()

# 金鑰兩種來源（和 L19 一樣）：
#   方法 1：Colab Secrets。Secrets 不會自己變成環境變數：啟動器第 2 格用 userdata.get() 讀出來、
#           放進 os.environ，之後開的 server.py 就讀得到。
#   方法 2：.env 檔（筆電）。load_dotenv 把它讀進環境變數；沒有 .env 也不會出錯。
#   兩邊都有時，環境變數優先：load_dotenv 預設不會蓋掉已經有的值。
try:
    from dotenv import load_dotenv
except ImportError:
    sys.exit("缺 python-dotenv：pip install python-dotenv（也寫進 requirements.txt）")
load_dotenv(HERE / ".env")

SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
if not SECRET or not TOKEN:
    sys.exit("缺 LINE_CHANNEL_SECRET 或 LINE_CHANNEL_ACCESS_TOKEN：\n"
             "  筆電：複製 .env.example 成 .env（和 server.py 同一層）再填\n"
             "  Colab：放進 Secrets，並先執行啟動器第 2 格（把 Secrets 放進環境變數）")
PORT = args.port or int(os.environ.get("PORT", "8000"))
PATH = urllib.parse.urlparse(os.environ.get("WEBHOOK_URL", "http://localhost:8000/callback")).path or "/callback"
if args.test:                                   # score.py 扮演 LINE：所有對 LINE 的呼叫都送給它
    API = DATA = args.mock
else:
    API = os.environ.get("LINE_API_BASE", "https://api.line.me")
    DATA = os.environ.get("LINE_API_DATA_BASE", "https://api-data.line.me")

import bot  # noqa: E402  你們的核心：new_state / handle / export_table
from contract import Event  # noqa: E402
from adapters.media import warmup as warmup_media  # noqa: E402

TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
states = {}                     # 每個群組一份 state：{groupId: state}
lock = threading.Lock()         # 一次只處理一則訊息：簡單、不會搶 state
names = {}                      # userId → 顯示名稱（查過就記住）
event_queue = queue.Queue()     # 先確認 webhook，再由單一 worker 依序下載媒體、處理和回覆


# ── LINE port：所有和 LINE 說話的地方都在這四個函式 ──────────────────────────
def call_line(url, body=None, headers=None):
    h = {"Authorization": f"Bearer {TOKEN}", **(headers or {})}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=8) as response:
        raw = response.read()
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return raw


def line_reply(reply_token, replies, destination=None):
    """把 bot 的 Reply 送回群組。一次最多 5 則；X-Order-Bot-Kind 告訴 score.py 每則是什麼。"""
    replies = list(replies or [])
    for start in range(0, len(replies), 5):
        batch = replies[start:start + 5]
        messages = [{"type": "text", "text": str(get(r, "text"))[:5000]} for r in batch]
        kinds = ",".join(str(get(r, "kind") or "other") for r in batch)
        headers = {"X-Order-Bot-Kind": kinds}
        if reply_token:
            body = {"replyToken": reply_token, "messages": messages}
            try:
                call_line(f"{API}/v2/bot/message/reply", body, headers)
            except urllib.error.HTTPError as exc:
                # Media recognition may outlive LINE's short-lived reply token.
                # Recover in the same group instead of silently losing the reply.
                if not destination:
                    raise
                print(f"LINE reply token 失效（HTTP {exc.code}），改用群組推送。")
                call_line(f"{API}/v2/bot/message/push",
                          {"to": destination, "messages": messages}, headers)
        else:
            # LINE replyToken 失效時也要送回來源群組，不能私訊使用者。
            body = {"to": str(destination or get(batch[0], "user")), "messages": messages}
            call_line(f"{API}/v2/bot/message/push", body, headers)

def line_name(source):
    """查這個人在群組裡的顯示名稱；查不到就用 userId。"""
    user_id = source.get("userId", "")
    if not user_id:
        return "匿名"
    if user_id in names:
        return names[user_id]
    group_id, room_id = source.get("groupId"), source.get("roomId")
    if group_id:
        url = f"{API}/v2/bot/group/{urllib.parse.quote(group_id)}/member/{urllib.parse.quote(user_id)}"
    elif room_id:
        url = f"{API}/v2/bot/room/{urllib.parse.quote(room_id)}/member/{urllib.parse.quote(user_id)}"
    else:
        url = f"{API}/v2/bot/profile/{urllib.parse.quote(user_id)}"
    try:
        profile = call_line(url)
        display = profile.get("displayName") if isinstance(profile, dict) else None
        names[user_id] = display or user_id
    except Exception:
        names[user_id] = user_id
    return names[user_id]


def line_content(message_id, suffix):
    """下載語音或照片，回傳檔案路徑（Event.file）。"""
    url = f"{DATA}/v2/bot/message/{urllib.parse.quote(str(message_id))}/content"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=20) as response:
        payload = response.read()
    with tempfile.NamedTemporaryFile(prefix="order-bot-", suffix=suffix, delete=False) as f:
        f.write(payload)
        return f.name

def to_row(x):
    """把 bot.export_table() 的一列轉成 dict，給 /table 回傳。"""
    if dataclasses.is_dataclass(x):
        return dataclasses.asdict(x)
    if isinstance(x, dict):
        return x
    raise TypeError(f"不支援的訂單列：{type(x).__name__}")

# ── 轉換：LINE 的格式 ⇄ 契約的格式 ─────────────────────────────────────────
def get(obj, name):
    """Reply／OrderLine 可以是 dataclass，也可以是 dict。"""
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)

def to_event(e):
    """把 LINE 的訊息事件轉成契約的 Event。"""
    message = e.get("message", {})
    kind = message.get("type", "text")
    source = e.get("source", {})
    ts_ms = e.get("timestamp")
    ts = datetime.datetime.fromtimestamp(ts_ms / 1000, tz=datetime.timezone.utc).astimezone(TAIPEI).strftime("%H:%M:%S") if ts_ms else "00:00:00"
    message_id = message.get("id", "")
    text = message.get("text") if kind == "text" else None
    file_path = None
    if kind in ("audio", "image") and message_id:
        try:
            file_path = line_content(message_id, ".m4a" if kind == "audio" else ".jpg")
        except Exception as exc:
            print(f"LINE 媒體下載失敗（{kind}）：{type(exc).__name__}: {exc}")
    return Event(
        id=e.get("webhookEventId") or message_id or f"{ts_ms}:{source.get('userId', '')}",
        ts=ts, user=line_name(source), type=kind, text=text, file=file_path)


def process_event(e):
    """Process one queued LINE event after the HTTP webhook is acknowledged."""
    if e.get("type") != "message" or e.get("message", {}).get("type") not in (
            "text", "audio", "image", "sticker"):
        return
    src = e.get("source", {})
    group = src.get("groupId") or src.get("roomId") or src.get("userId")
    if not group:
        print("✗ LINE 事件缺少群組或使用者識別碼，略過。")
        return
    try:
        ev = to_event(e)                                             # LINE → Event
        with lock:
            st = states[group] if group in states else bot.new_state()
            states[group], replies = bot.handle(ev, st)
        print(f"[{ev.ts}] {ev.user}：{ev.text or '（' + ev.type + '）'}")
        for r in replies or []:
            print(f"    → {get(r, 'kind')}：{get(r, 'text')}")
        line_reply(e.get("replyToken"), list(replies or []), group)
    except Exception:
        print("✗ 處理 LINE 訊息失敗：")
        traceback.print_exc()


def event_worker():
    while True:
        e = event_queue.get()
        try:
            process_event(e)
        finally:
            event_queue.task_done()

# ── HTTP 伺服器：三個網址（contract/webhook.md §2）──────────────────────────
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/health":
            return self.send_json(200, {"ok": True, "contract": "1.0"})
        if u.path == "/table":                  # 這個群組目前的表：bot.export_table()
            g = urllib.parse.parse_qs(u.query).get("group", [""])[0]
            with lock:
                st = states.get(g)
                rows = [to_row(x) for x in bot.export_table(st)] if st is not None else []
            return self.send_json(200, rows)
        self.send_json(404, {"message": "not found"})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if urllib.parse.urlparse(self.path).path != PATH:
            return self.send_json(404, {"message": "not found"})
        # 1. 驗簽章：對「原始的 body bytes」算，不對就拒絕（任何人都能對公開網址亂送）
        sig = base64.b64encode(hmac.new(SECRET.encode(), raw, hashlib.sha256).digest()).decode()
        if not hmac.compare_digest(sig, self.headers.get("X-Line-Signature", "")):
            print("✗ 簽章不對，拒絕（LINE_CHANNEL_SECRET 對嗎？）")
            return self.send_json(400, {"message": "bad signature"})
        try:
            events = json.loads(raw).get("events", [])
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self.send_json(400, {"message": "invalid JSON"})
        # LINE expects a quick 2xx response. Content download and AI recognition
        # can take longer, so acknowledge first and process in the ordered worker.
        for e in events:
            event_queue.put(e)
        self.send_json(200, {})


class SingleInstanceThreadingHTTPServer(http.server.ThreadingHTTPServer):
    # Avoid silently running multiple copies of the bot on the same Windows port.
    allow_reuse_address = False


if __name__ == "__main__":
    warmup_media()                 # ASR 模型下載／載入放在開機時，避免卡住 LINE 的 10 秒 webhook 時限
    threading.Thread(target=event_worker, daemon=True, name="line-event-worker").start()
    server = SingleInstanceThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    mode = "測試模式：回覆送到模擬 LINE " + API if args.test else "接真的 LINE：" + API
    print(f"團購機器人開著：http://localhost:{PORT}{PATH}（{mode}）")
    print("Ctrl+C 結束。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
