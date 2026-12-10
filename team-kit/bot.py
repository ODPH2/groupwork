"""假的核心（stub）：還沒有點餐邏輯，只會回「收到」。

和 server.py 一起放在 repo 最上層，就能先把 LINE 接通、讓 `score.py --smoke` 全部 ✓。
之後把這三個函式換成你們真正的核心；server.py 補完之後就不用為了 bot.py 再改。

契約（contract/bot_api.py）：
    new_state()                    -> 一個群組的狀態（格式你們自己定）
    handle(event, state)           -> (新的 state, [Reply, ...])
    export_table(state)            -> [OrderLine, ...]：結單後的表
"""
from contract import Reply


def new_state():
    return {"seen": set()}


def handle(event, state):
    if event.id in state["seen"]:              # LINE 重送同一則：只算一次
        return state, []
    state["seen"].add(event.id)
    if event.type == "text":
        text = f"收到：{event.text}"
    elif event.type in ("audio", "image"):
        kind = "語音" if event.type == "audio" else "照片"
        text = f"收到{kind}（存在 {event.file}）"
    else:                                      # 貼圖：不用回
        return state, []
    return state, [Reply(to_event=event.id, user=event.user, text=text, kind="other")]


def export_table(state):
    return []                                  # 還沒有點餐邏輯：表是空的
