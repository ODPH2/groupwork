"""LINE 群組飲料訂單核心。只依 menu.json 中存在的品項建立訂單。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from contract import OrderLine, Reply


_MENU = json.loads((Path(__file__).resolve().parent / "menu.json").read_text(encoding="utf-8"))
_ITEMS = _MENU["items"]
_BY_ID = {item["id"]: item for item in _ITEMS}
_HOT_UNAVAILABLE_ITEMS = {
    item["id"] for item in _ITEMS if "冰淇淋" in item["name"]
}
_EDIT_RE = re.compile(
    r"(?:改成|更改|修改|換成|改為|調整為|調整到|調成|"
    r"改(?=(?:全糖|不要太甜|少糖|半糖|微糖|無糖|正常冰|少冰|微冰|去冰|"
    r"冰塊|甜度|常溫|溫|熱|大杯|中杯|小杯|大|中|小)))"
)


def new_state():
    return {"seen": set(), "orders": [], "closed": False, "last_order": None}


def _clean(text):
    return re.sub(r"[\s，,。.!！?？、：:]+", "", text).lower()


def _match_item(text):
    normalized = _clean(text)
    matches = []
    for item in _ITEMS:
        for name in (item["name"], *item.get("aliases", [])):
            if name and _clean(name) in normalized:
                matches.append((len(_clean(name)), item))
    if not matches:
        return None
    longest = max(length for length, _ in matches)
    found = {item["id"]: item for length, item in matches if length == longest}
    return next(iter(found.values())) if len(found) == 1 else None


def _mentioned_item_ids(text):
    normalized = _clean(text)
    return {
        item["id"]
        for item in _ITEMS
        if any(_clean(name) in normalized for name in (item["name"], *item.get("aliases", [])) if name)
    }


def _order_person(text, sender):
    """Return the named recipient for a proxy order, or the message sender."""
    match = re.search(
        r"(?:幫|替)\s*([\u3400-\u9fffA-Za-z0-9_]{1,12}?)\s*(?:點|訂|買|叫)",
        text,
    )
    if not match:
        return sender
    recipient = match.group(1).strip()
    return sender if recipient in ("我", "我自己", "自己") else recipient


def _looks_like_order_request(text):
    """Avoid replying to unrelated chat while catching unknown drink requests."""
    cues = (
        "我要", "我想喝", "想喝", "想點", "幫我點", "請幫我點", "點一杯",
        "來一杯", "要一杯", "訂一杯", "喝一杯", "飲料", "奶茶", "咖啡",
        "果汁", "可樂", "汽水", "杯",
    )
    return any(cue in text for cue in cues)


def _extract(text, item, person):
    raw = text.strip()
    cleaned = _clean(raw)
    size = None
    if any(x in raw for x in ("大杯", "大", "L", "l")):
        size = "L"
    elif any(x in raw for x in ("中杯", "小杯", "中", "小", "M", "m")):
        size = "M"
    sugar = None
    sugar_map = {
        "全糖": ("全糖", "正常糖", "正常甜", "正常甜度", "甜度正常", "糖正常", "標準甜度"),
        "不要太甜": ("不要太甜", "不太甜", "不要很甜"),
        "少糖": ("少糖", "少甜", "甜度少一點", "甜度少一些", "甜一點少", "三分糖", "3分糖", "3分甜"),
        "半糖": ("半糖", "一半糖", "五分糖", "5分糖", "5分甜"),
        "微糖": ("微糖", "一點點糖", "一分糖", "1分糖", "1分甜"),
        "無糖": ("無糖", "不加糖", "不要糖", "不加甜", "0分糖", "0分甜"),
    }
    for value, forms in sugar_map.items():
        if any(form in raw for form in forms):
            sugar = value
            break
    ice = None
    ice_map = {
        "正常冰": ("正常冰", "正常冰塊", "冰塊正常", "冰照常"),
        "少冰": ("少冰", "冰少一點", "冰少一些", "冰少", "冰塊少一點", "冰塊少一些", "冰塊少", "少一點冰", "少一些冰"),
        "微冰": ("微冰", "冰塊微量", "一點點冰"),
        "去冰": ("去冰", "不加冰", "不要冰", "完全不加冰"),
        "常溫": ("常溫", "常溫不要冰", "溫的", "溫"),
        "溫": ("溫",), "熱": ("熱", "熱飲"),
    }
    for value, forms in ice_map.items():
        if any(form in raw for form in forms):
            ice = value
            break
    qty = 1
    quantity = re.search(
        r"(?:x|×|\*)\s*(\d+)|(?:要|來)\s*(\d+)|(?<!\d)(\d+)\s*杯|"
        r"(一|二|兩|三|四|五|六|七|八|九|十)\s*杯", raw, re.I
    )
    if quantity:
        value = next(group for group in quantity.groups() if group)
        qty = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5,
               "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}.get(value, int(value) if value.isdigit() else 1)
    # Parse any toppings only when the menu declares them.
    toppings = [t for t in _MENU.get("toppings", []) if t and t in raw]
    return OrderLine(person=person, item_id=item["id"], size=size, sugar=sugar,
                     ice=ice, qty=qty, price=None, toppings=toppings,
                     status="待確認" if None in (size, sugar, ice) else "ok")


def _split_order_variants(text, item, person):
    """Parse comma-separated customizations for several cups of one drink."""
    parts = [part.strip() for part in re.split(r"[，,、;；\n]+", text) if part.strip()]
    if len(parts) < 2:
        return None

    item_names = (item["name"], *item.get("aliases", []))
    item_part_index = next(
        (i for i, part in enumerate(parts)
         if any(name and _clean(name) in _clean(part) for name in item_names)),
        None,
    )
    if item_part_index is None:
        return None

    # The first segment may only state the total (e.g. "兩杯多多綠").
    # Segments with actual customization values describe individual cups.
    variant_parts = []
    for part in parts[item_part_index:]:
        parsed = _extract(part, item, person)
        if any((parsed.size, parsed.sugar, parsed.ice)):
            variant_parts.append((part, parsed))
    if len(variant_parts) < 2:
        return None
    return [parsed for _, parsed in variant_parts]


def _price(order):
    if order.size not in ("M", "L"):
        return None
    return _BY_ID[order.item_id]["sizes"][order.size] * order.qty


def _unsupported_preparation(order):
    return order.item_id in _HOT_UNAVAILABLE_ITEMS and order.ice == "熱"


def _preparation_error(order):
    name = _BY_ID[order.item_id]["name"]
    return f"{name}不能做熱飲，請調整冰塊選項；本次訂單未登記。"


def _clarification(order):
    missing = []
    if order.size is None: missing.append("大小（中杯或大杯）")
    if order.sugar is None: missing.append("甜度")
    if order.ice is None: missing.append("冰塊")
    return f"@{order.person} {order.item_id} 還缺「{'、'.join(missing)}」，請回覆補充。"


def _summary(state):
    lines = export_table(state)
    if not lines:
        return "目前沒有有效訂單。"
    names = {item["id"]: item["name"] for item in _ITEMS}
    text = [f"【{_MENU['store']}】訂單總表"]
    total_cups = total_price = 0
    for order in lines:
        total_cups += order.qty
        if order.price is not None:
            total_price += order.price
        detail = "、".join(x for x in (order.size, order.sugar, order.ice) if x) or "待補資料"
        status = "（待確認）" if order.status == "待確認" else ""
        amount = f"NT${order.price}" if order.price is not None else "金額待確認"
        text.append(f"{names[order.item_id]} {detail} ×{order.qty}{status} → {order.person}，{amount}")
    text.append(f"共 {total_cups} 杯；已知金額 NT${total_price}" + ("（不含待確認訂單）" if any(x.price is None for x in lines) else ""))
    return "\n".join(text)


def _latest_order_index(state, person, item_ids=None):
    for index in range(len(state["orders"]) - 1, -1, -1):
        order = state["orders"][index]
        if order.person == person and (not item_ids or order.item_id in item_ids):
            return index
    return None


def _inherit_order_options(order, previous):
    """Use the user's previous order as defaults for an appended drink."""
    if previous is None:
        return order
    order.size = order.size or previous.size
    order.sugar = order.sugar or previous.sugar
    order.ice = order.ice or previous.ice
    order.status = "ok" if all((order.size, order.sugar, order.ice)) else "待確認"
    order.price = _price(order)
    return order


def handle(event, state):
    if event.id in state["seen"]:
        return state, []
    state["seen"].add(event.id)
    if event.type != "text" or not event.text:
        return state, []
    text = event.text.strip()
    if text in ("/結單", "結單", "/結帳"):
        state["closed"] = True
        return state, [Reply(event.id, event.user, _summary(state), "summary")]
    if state["closed"]:
        return state, [Reply(event.id, event.user, "這一團已結單，這則訊息沒有加入訂單。", "other")]

    # Apply cancellation and edits to this user's most recent order.
    cancel = any(word in text for word in ("取消", "不喝了", "不要了", "刪掉", "刪除"))
    edit_match = _EDIT_RE.search(text)
    edit = edit_match is not None
    if cancel or edit:
        source_text = text[:edit_match.start()] if edit_match else text
        mentioned_ids = _mentioned_item_ids(source_text)
        # Prefer the newest of this user's orders whose product is named in the
        # message; if none is named, fall back to their newest order overall.
        index = _latest_order_index(state, event.user, mentioned_ids)
        if index is None:
            index = _latest_order_index(state, event.user)
        if index is None:
            action = "取消" if cancel else "修改"
            return state, [Reply(event.id, event.user, f"找不到你的訂單，無法{action}。", "clarify")]
        target = state["orders"][index]
        if cancel:
            removed = state["orders"].pop(index)
            state["last_order"] = state["orders"][-1] if state["orders"] else None
            name = _BY_ID[removed.item_id]["name"]
            return state, [Reply(event.id, event.user, f"已取消你的{name}訂單。", "confirm")]

        replacement = _match_item(text[edit_match.end():]) if edit_match else None
        replacement = replacement or _match_item(text)
        parsed = _extract(text, replacement or _BY_ID[target.item_id], event.user)
        candidate = OrderLine(
            event.user, replacement["id"] if replacement else target.item_id,
            parsed.size or target.size, parsed.sugar or target.sugar,
            parsed.ice or target.ice,
        )
        if _unsupported_preparation(candidate):
            return state, [Reply(event.id, event.user, _preparation_error(candidate), "other")]
        if replacement:
            target.item_id = replacement["id"]
        target.size = parsed.size or target.size
        target.sugar = parsed.sugar or target.sugar
        target.ice = parsed.ice or target.ice
        if parsed.toppings:
            target.toppings = parsed.toppings
        # _extract defaults quantity to one, so only replace the count when the
        # edit message includes an explicit quantity marker.
        if re.search(r"(?:x|×|\*)\s*\d+|(?:要|來)\s*\d+|(?<!\d)\d+\s*杯", text, re.I):
            target.qty = parsed.qty
        target.status = "ok" if all((target.size, target.sugar, target.ice)) else "待確認"
        target.price = _price(target)
        state["last_order"] = target
        if target.status == "待確認":
            return state, [Reply(event.id, event.user, _clarification(target), "clarify")]
        name = _BY_ID[target.item_id]["name"]
        return state, [Reply(event.id, event.user, f"已將你的訂單修改為{name} {target.size} {target.sugar} {target.ice} ×{target.qty}。", "confirm")]

    # A reply to a clarification completes the user's most recent pending drink.
    pending = next((x for x in reversed(state["orders"])
                    if x.person == event.user and x.status == "待確認"), None)
    if pending and _match_item(text) is None:
        parsed = _extract(text, _BY_ID[pending.item_id], event.user)
        if _unsupported_preparation(parsed):
            return state, [Reply(event.id, event.user, _preparation_error(parsed), "other")]
        pending.size = parsed.size or pending.size
        pending.sugar = parsed.sugar or pending.sugar
        pending.ice = parsed.ice or pending.ice
        pending.status = "ok" if all((pending.size, pending.sugar, pending.ice)) else "待確認"
        pending.price = _price(pending)
        if pending.status == "待確認":
            return state, [Reply(event.id, event.user, _clarification(pending), "clarify")]
        return state, [Reply(event.id, event.user, f"已補上 {event.user} 的 {pending.item_id} 訂單。", "confirm")]

    if re.fullmatch(r"(?:\+\s*1|1\s*杯|我也要|跟一杯)", text, re.I):
        source = state["last_order"]
        if source is None:
            return state, [Reply(event.id, event.user, "目前沒有可跟單的飲料，請寫品名和客製條件。", "clarify")]
        follow = OrderLine(person=event.user, item_id=source.item_id, size=source.size,
                           sugar=source.sugar, ice=source.ice, qty=1,
                           price=None, toppings=list(source.toppings), status=source.status)
        follow.price = _price(follow)
        state["orders"].append(follow)
        state["last_order"] = follow
        return state, [Reply(event.id, event.user, f"{event.user} 跟單：{_BY_ID[follow.item_id]['name']} ×1，已記下。", "confirm")]

    item = _match_item(text)
    if item is None:
        if _looks_like_order_request(text):
            return state, [Reply(event.id, event.user, "此項不在菜單內，請更換", "other")]
        return state, []
    person = _order_person(text, event.user)
    variants = _split_order_variants(text, item, person)
    if variants:
        invalid = next((order for order in variants if _unsupported_preparation(order)), None)
        if invalid:
            return state, [Reply(event.id, event.user, _preparation_error(invalid), "other")]
        for order in variants:
            order.price = _price(order)
            state["orders"].append(order)
            state["last_order"] = order
        incomplete = [order for order in variants if order.status == "待確認"]
        if incomplete:
            questions = "\n".join(_clarification(order) for order in incomplete)
            return state, [Reply(event.id, event.user, questions, "clarify")]
        details = "；".join(f"{item['name']} {order.size} {order.sugar} {order.ice} ×{order.qty}"
                            for order in variants)
        prefix = f"已幫{person}記下" if person != event.user else f"{event.user}：已記下"
        return state, [Reply(event.id, event.user, f"{prefix} {details}。", "confirm")]
    order = _extract(text, item, person)
    if _unsupported_preparation(order):
        return state, [Reply(event.id, event.user, _preparation_error(order), "other")]
    previous_index = _latest_order_index(state, person)
    previous_order = state["orders"][previous_index] if previous_index is not None else None
    order = _inherit_order_options(order, previous_order)
    order.price = _price(order)
    state["orders"].append(order)
    state["last_order"] = order
    if order.status == "待確認":
        return state, [Reply(event.id, event.user, _clarification(order), "clarify")]
    return state, [Reply(event.id, event.user,
                         f"{person}：{item['name']} {order.size} {order.sugar} {order.ice} ×{order.qty}，已記下。",
                         "confirm")]


def export_table(state):
    """Return one row per person and drink, merging identical orders."""
    merged = {}
    for order in state["orders"]:
        key = (order.person, order.item_id, order.size, order.sugar, order.ice,
               tuple(order.toppings), order.status)
        if key not in merged:
            merged[key] = OrderLine(order.person, order.item_id, order.size, order.sugar,
                                    order.ice, order.qty, order.price,
                                    list(order.toppings), order.status)
        else:
            merged[key].qty += order.qty
            merged[key].price = _price(merged[key])
    return list(merged.values())
