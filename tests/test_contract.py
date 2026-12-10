"""契約測試：bot.py 有沒有照 contract 的規定（new_state／handle／export_table）。

複製到你們 repo 的 tests/。CI（check.yml）每次 push 到 dev 都跑：python -m pytest -q tests

- 用 tools/contract/examples/example.jsonl 的 5 則訊息，只檢查「格式對不對」，不檢查點得對不對
  （點得對不對交給 score.py）。所以假的 bot.py 和你們真正的核心都要通過。
- 不呼叫模型：預設重播 llm_cache.jsonl（和 CI 的 --cache replay 一樣）。沒錄到的就跳過（skip），
  不算失敗；要錄就跑一次 check_contract.py --phase 2 --bot bot.py --cache record。
- 你們自己的零件（port）測試也放 tests/，一個 port 一個檔案，例如 tests/test_menu_match.py。
"""
import json
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]          # bot.py 在最上層；contract/ 在 tools/ 裡
os.environ.setdefault("ORDER_BOT_LLM_CACHE", "replay")
os.environ.setdefault("ORDER_BOT_LLM_CACHE_FILE", str(ROOT / "llm_cache.jsonl"))

import bot  # noqa: E402
from contract import Event  # noqa: E402

MENU = json.loads((ROOT / "tools" / "menu.json").read_text(encoding="utf-8"))
ITEM_IDS = {i["id"] for i in MENU["items"]}
KINDS = {"confirm", "clarify", "summary", "other"}
EXAMPLE = [Event(**json.loads(line)) for line in
           (ROOT / "tools" / "contract" / "examples" / "example.jsonl").read_text(encoding="utf-8").splitlines()
           if line.strip()]


def get(obj, name):
    """Reply／OrderLine 可以是 dataclass，也可以是 dict。"""
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def run(events):
    """從空的 state 開始，一則一則丟給 handle()。回傳最後的 state 和每則的回覆。"""
    state, out = bot.new_state(), []
    for ev in events:
        try:
            result = bot.handle(ev, state)
        except Exception as ex:
            if type(ex).__name__ == "CacheMiss":
                pytest.skip("模型的回答沒錄到：先跑 check_contract.py --phase 2 --bot bot.py --cache record")
            raise
        assert isinstance(result, tuple) and len(result) == 2, f"{ev.id}：handle() 要回傳 (state, replies)"
        state, replies = result
        assert isinstance(replies, list), f"{ev.id}：replies 要是 list（沒有要回就回 []）"
        out.append((ev, replies))
    return state, out


def test_三個函式都在():
    for name in ("new_state", "handle", "export_table"):
        assert callable(getattr(bot, name, None)), f"bot.py 少了 {name}()"


def test_每則回覆都有文字和kind():
    _, out = run(EXAMPLE)
    for ev, replies in out:
        for r in replies:
            assert isinstance(get(r, "text"), str) and get(r, "text").strip(), f"{ev.id}：回覆的 text 是空的"
            assert get(r, "kind") in KINDS, f"{ev.id}：kind={get(r, 'kind')!r} 要是 {sorted(KINDS)} 之一"


def test_表格的值都照菜單的寫法():
    state, _ = run(EXAMPLE)
    rows = bot.export_table(state)
    assert isinstance(rows, list), "export_table() 要回傳 list（還沒有訂單就回 []）"
    for row in rows:
        who = get(row, "person")
        assert isinstance(who, str) and who.strip(), f"person={who!r} 要是名字"
        status = get(row, "status") or "ok"
        assert status in ("ok", "待確認"), f"{who}：status={status!r} 要是 'ok' 或 '待確認'"
        assert get(row, "item_id") in ITEM_IDS, f"{who}：item_id={get(row, 'item_id')!r} 要是 menu.json 的 id（例如 TE03）"
        for field, allowed in (("size", ("M", "L")), ("sugar", MENU["sugar_levels"]), ("ice", MENU["ice_levels"])):
            value = get(row, field)
            if value is None and status == "待確認":       # 沒回答的追問：不知道的欄位留 None
                continue
            assert value in allowed, f"{who}：{field}={value!r} 要是 menu.json 裡的寫法"
        qty = get(row, "qty")
        assert isinstance(qty, int) and qty >= 1, f"{who}：qty={qty!r} 要是 1 以上的整數"


def test_重送的訊息只算一次():
    once, _ = run(EXAMPLE)
    twice, _ = run([EXAMPLE[0], *EXAMPLE])                  # LINE 重送：同一個 id 來兩次
    assert len(bot.export_table(twice)) == len(bot.export_table(once)), "同一個 Event.id 來兩次，表不能多一列"
