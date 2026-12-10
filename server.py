"""LINE 接頭（adapter）雛形：照 contract/webhook.md 寫好的。只多用一個套件：python-dotenv。

放在 repo 最上層（和 bot.py 同一層）。這是**半成品**，你們要把它補完：
  已經寫好（不用動）：設定和金鑰、--test、HTTP 伺服器、/health、/table、驗簽章、
                      每個群組一份 state、呼叫 bot.handle()。
  要你們寫：只有說明、沒有程式的函式，照 contract/webhook.md 寫：
    call_line     對 LINE 送 HTTP 請求（帶 Authorization: Bearer 金鑰），回傳結果
    line_reply    用 reply API 送回覆：一次最多 5 則；X-Order-Bot-Kind 標頭（webhook.md 第 3 節）
    line_name     查顯示名稱（群組成員 API 或個人資料 API）；查過就記在 names
    line_content  下載語音、照片（{DATA}/v2/bot/message/{id}/content），存進 MEDIA，回傳路徑
    get           從 Reply／OrderLine 拿欄位：dataclass 和 dict 都要能用
    to_event      LINE 的訊息事件 → 契約的 Event（id、ts、user、type、text、file）
    to_row        /table 要回傳 OrderLine 的欄位（contract/types.py）：現在寫的是錯的，要改
  寫完的標準：server.py --test 開著，score.py --smoke 的「必過」全部 ✓。

怎麼開：
  1. 填 LINE_CHANNEL_SECRET、LINE_CHANNEL_ACCESS_TOKEN：
     筆電 → 複製 .env.example 成 .env 再填；Colab → 放 Secrets（啟動器會幫你放進環境變數）
  2. 給 score.py 測：  python -X utf8 server.py --test      （回覆改送到 score.py 的模擬 LINE）
     接真的 LINE：     python -X utf8 server.py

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
import sys
import tempfile
import threading
import traceback
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "tools")]      # bot.py 在這一層；contract/ 在 tools/ 裡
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
if args.test and not TOKEN:
    TOKEN = "score-smoke-test-token"  # 測試請求只會送到本機模擬 LINE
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

TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
MEDIA = pathlib.Path(tempfile.mkdtemp(prefix="orderbot_media_"))   # 下載的語音、照片放這裡
states = {}                     # 每個群組一份 state：{groupId: state}
lock = threading.Lock()         # 一次只處理一則訊息：簡單、不會搶 state
names = {}                      # userId → 顯示名稱（查過就記住）


# ── LINE port：所有和 LINE 說話的地方都在這四個函式 ──────────────────────────
def call_line(url, body=None, headers=None):
    h = {"Authorization": f"Bearer {TOKEN}", **(headers or {})}
    data = None
    method = "GET"
    if body is not None:
        method = "POST"
        if isinstance(body, bytes):
            data = body
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h.setdefault("Content-Type", "application/json; charset=utf-8")

    request = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.read(), response.headers
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LINE API 回傳 HTTP {exc.code}: {detail[:500]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"無法連線 LINE API：{exc.reason}") from exc


def line_reply(reply_token, replies):
    """把 bot 的 Reply 送回群組。一次最多 5 則；X-Order-Bot-Kind 告訴 score.py 每則是什麼。"""
    if not reply_token or not replies:
        return
    batch = list(replies)[:5]
    messages = [{"type": "text", "text": str(get(r, "text", ""))} for r in batch]
    kinds = [str(get(r, "kind", "other")) for r in batch]
    call_line(
        f"{API}/v2/bot/message/reply",
        {"replyToken": reply_token, "messages": messages},
        {"X-Order-Bot-Kind": ",".join(kinds)},
    )

def line_name(source):
    """查這個人在群組裡的顯示名稱；查不到就用 userId。"""
    user_id = source.get("userId", "")
    if not user_id:
        return "未知使用者"
    if user_id in names:
        return names[user_id]

    group_id = source.get("groupId")
    if group_id:
        url = f"{API}/v2/bot/group/{urllib.parse.quote(group_id, safe='')}/member/{urllib.parse.quote(user_id, safe='')}"
    elif source.get("roomId"):
        room_id = urllib.parse.quote(source["roomId"], safe="")
        url = f"{API}/v2/bot/room/{room_id}/member/{urllib.parse.quote(user_id, safe='')}"
    else:
        url = f"{API}/v2/bot/profile/{urllib.parse.quote(user_id, safe='')}"

    try:
        raw, _ = call_line(url)
        display_name = json.loads(raw.decode("utf-8")).get("displayName")
    except Exception as exc:
        print(f"查詢 LINE 顯示名稱失敗，改用 userId：{exc}")
        display_name = None
    names[user_id] = display_name or user_id
    return names[user_id]


def line_content(message_id, suffix):
    """下載語音或照片，回傳檔案路徑（Event.file）。"""
    safe_id = urllib.parse.quote(str(message_id), safe="")
    url = f"{DATA}/v2/bot/message/{safe_id}/content"
    raw, response_headers = call_line(url)
    suffix = suffix if suffix.startswith(".") else f".{suffix}"
    path = MEDIA / f"{safe_id}{suffix}"
    path.write_bytes(raw)
    return str(path)

def to_row(x):
    """把 bot.export_table() 的一列轉成 dict，給 /table 回傳。"""
    return {
        "person": get(x, "person"),
        "item_id": get(x, "item_id"),
        "size": get(x, "size"),
        "sugar": get(x, "sugar"),
        "ice": get(x, "ice"),
        "qty": get(x, "qty", 1),
        "price": get(x, "price", 0),
        "toppings": get(x, "toppings", []),
        "status": get(x, "status", "ok"),
    }

# ── 轉換：LINE 的格式 ⇄ 契約的格式 ─────────────────────────────────────────
def get(obj, name, default=None):
    """Reply／OrderLine 可以是 dataclass，也可以是 dict。"""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)

def to_event(e):
    """把 LINE 的訊息事件轉成契約的 Event。"""
    message = e.get("message", {})
    message_type = message.get("type", "text")
    source = e.get("source", {})
    user_id = source.get("userId", "")
    ts_ms = e.get("timestamp")
    if ts_ms is None:
        ts = datetime.datetime.now(TAIPEI).strftime("%H:%M:%S")
    else:
        ts = datetime.datetime.fromtimestamp(ts_ms / 1000, TAIPEI).strftime("%H:%M:%S")

    media_file = None
    if message_type == "audio":
        media_file = line_content(message["id"], ".m4a")
    elif message_type == "image":
        media_file = line_content(message["id"], ".jpg")

    return Event(
        id=str(e.get("webhookEventId") or message.get("id") or ""),
        ts=ts,
        user=line_name(source),
        type=message_type,
        text=message.get("text") if message_type == "text" else None,
        file=media_file,
    )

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
        for e in json.loads(raw).get("events", []):
            if e.get("type") != "message" or e["message"]["type"] not in ("text", "audio", "image", "sticker"):
                continue                        # 加入群組、已讀…這些不是訊息，略過
            src = e["source"]
            group = src.get("groupId") or src.get("roomId") or src.get("userId")
            try:
                ev = to_event(e)                                     # 2. LINE → Event
                with lock:                                           # 3. 呼叫你們的核心
                    st = states[group] if group in states else bot.new_state()
                    states[group], replies = bot.handle(ev, st)
                print(f"[{ev.ts}] {ev.user}：{ev.text or '（' + ev.type + '）'}")
                for r in replies or []:
                    print(f"    → {get(r, 'kind')}：{get(r, 'text')}")
                line_reply(e.get("replyToken"), list(replies or []))  # 4. Reply → LINE
            except Exception:
                print("✗ 處理這則訊息時出錯（下面是錯誤訊息；多半在 bot.py）：")
                traceback.print_exc()
        self.send_json(200, {})                 # 5. 回覆送出之後才回 200


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    mode = "測試模式：回覆送到模擬 LINE " + API if args.test else "接真的 LINE：" + API
    print(f"團購機器人開著：http://localhost:{PORT}{PATH}（{mode}）")
    print("Ctrl+C 結束。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
