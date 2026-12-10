"""check_contract.py：先檢查你的 bot.py 格式對不對，再跑 score.py。

    python -X utf8 check_contract.py --bot 你的bot.py                 # 第 1 階段
    python -X utf8 check_contract.py --phase 2 --bot bot.py         # 第 2 階段（跑 contract/examples 的 5 則）
    python -X utf8 check_contract.py --phase 2 --bot bot.py --cache replay   # CI：不呼叫模型

它只檢查「介面」：函式在不在、回傳的型別對不對、值是不是 menu.json 裡的寫法。
答得對不對，是 score.py 的事。
"""
import argparse
import inspect
import json
import os
import pathlib
import sys
import types

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from contract import CONTRACT_VERSION  # noqa: E402
from score import load_bot, read_jsonl, run_direct  # noqa: E402

EXAMPLES = ["我要一杯四季春青茶 大杯 半糖少冰", "珍奶中杯 微糖去冰", "美式咖啡 大杯 無糖 去冰"]


def check_line(line, menu, problems, text):
    if line is None:
        return
    if not all(hasattr(line, f) for f in ("person", "item_id", "size", "sugar", "ice", "qty", "price")):
        problems.append(f"「{text}」回傳的是 {type(line).__name__}，要回傳 contract.OrderLine 或 None")
        return
    items = {i["id"]: i for i in menu["items"]}
    pending = getattr(line, "status", "ok") == "待確認"     # 第 2 階段：沒回答的追問，不知道的欄位留 None
    if getattr(line, "status", "ok") not in ("ok", "待確認"):
        problems.append(f"「{text}」status='{line.status}' 要是 'ok' 或 '待確認'")
    if not isinstance(getattr(line, "person", None), str) or not line.person.strip():
        problems.append(f"「{text}」person 要是名字（字串）")
    if line.item_id not in items:
        problems.append(f"「{text}」item_id='{line.item_id}' 不在 menu.json 的 items[].id 裡（要寫 id，例如 TE03，不是品名）")
    for f, ok, where in (("size", ("M", "L"), "'M' 或 'L'"), ("sugar", menu["sugar_levels"], "menu.json 的 sugar_levels"),
                         ("ice", menu["ice_levels"], "menu.json 的 ice_levels")):
        v = getattr(line, f)
        if v is None and pending:
            continue
        if v not in ok:
            problems.append(f"「{text}」{f}={v!r} 要是 {where} 裡的寫法" + ("" if pending else "（不知道的話：status='待確認'，留 None）"))
    if not isinstance(line.qty, int) or line.qty < 1:
        problems.append(f"「{text}」qty={line.qty!r} 要是 1 以上的整數")
    if line.price is None and pending and line.size is None:
        return
    if not isinstance(line.price, int):
        problems.append(f"「{text}」price={line.price!r} 要是整數（元）")
    elif line.item_id in items and line.size in ("M", "L") and isinstance(line.qty, int):
        want = items[line.item_id]["sizes"][line.size] * line.qty
        if line.price != want:
            problems.append(f"「{text}」price={line.price}，照 menu.json 算應該是 {want}（單價 × 數量，交給程式算）")


def check_phase2(bot, menu, problems):
    need = {"new_state": 0, "handle": 2, "export_table": 1}
    for name, n in need.items():
        fn = getattr(bot, name, None)
        if fn is None:
            problems.append(f"找不到 {name}()")
        elif len(inspect.signature(fn).parameters) < n:
            problems.append(f"{name} 的參數是 {list(inspect.signature(fn).parameters)}，要能接 {n} 個")
    if problems:
        return
    ex = HERE / "contract" / "examples" / "example.jsonl"
    try:
        trace, table, extra = run_direct(bot, read_jsonl(ex), ex.parent)
    except Exception as e:
        problems.append(f"new_state() 執行時出錯：{type(e).__name__}: {e}")
        return
    problems += extra
    for t in trace:
        eid = t["event"]["id"]
        if t["status"] == "error":
            problems.append(f"handle() 處理 {eid}「{t['event'].get('text') or t['event']['type']}」出錯：{t['error']}")
        elif t["status"] == "skipped":
            print(f"  （{eid} 的模型呼叫沒錄到，跳過；--cache record 重錄）")
    for line in table:
        o = types.SimpleNamespace(**{k: (v or None) for k, v in line.items()})   # 空字串 → None
        o.qty = int(line["qty"]) if line["qty"].isdigit() else line["qty"]
        o.price = int(line["price"]) if line["price"].isdigit() else o.price
        check_line(o, menu, problems, f"export_table 的 {line['person']} 那一列")
    kinds = [r["kind"] for t in trace for r in t["replies"]]
    if "summary" not in kinds:
        print("  提醒：/結單 沒有回 kind='summary' 的訊息（不是契約錯誤，但 score.py 會記「沒有結單摘要」）")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--bot", required=True)
    p.add_argument("--phase", type=int, default=1, choices=[1, 2])
    p.add_argument("--menu", default=str(HERE / "menu.json"))
    p.add_argument("--cache", default="off", choices=["off", "record", "replay"])
    p.add_argument("--cache-file", default="llm_cache.jsonl")
    args = p.parse_args()
    if args.cache != "off":
        os.environ["ORDER_BOT_LLM_CACHE"] = args.cache
        os.environ["ORDER_BOT_LLM_CACHE_FILE"] = str(pathlib.Path(args.cache_file).resolve())
    menu = json.loads(pathlib.Path(args.menu).read_text(encoding="utf-8"))
    problems = []
    try:
        bot = load_bot(args.bot)
    except Exception as e:
        sys.exit(f"載入 {args.bot} 就失敗了：{type(e).__name__}: {e}")
    fn = getattr(bot, "parse_order", None)
    if args.phase == 2:
        check_phase2(bot, menu, problems)
    elif fn is None:
        problems.append("找不到 parse_order(text, user)")
    else:
        params = list(inspect.signature(fn).parameters)
        if len(params) < 2:
            problems.append(f"parse_order 的參數是 {params}，要能接 (text, user)")
        else:
            for text in EXAMPLES:
                try:
                    check_line(fn(text, "測試"), menu, problems, text)
                except Exception as e:
                    problems.append(f"「{text}」執行時出錯：{type(e).__name__}: {e}")
    print(f"契約版本 {CONTRACT_VERSION}")
    if problems:
        print(f"有 {len(problems)} 個地方不符合契約：")
        for x in problems:
            print("  ✗", x)
        sys.exit(1)
    print("✓ 符合契約，可以跑 score.py 了")


if __name__ == "__main__":
    main()
