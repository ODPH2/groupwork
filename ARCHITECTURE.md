# 架構（第 0 週）

> 本文件記錄 Phase 2 的模組邊界和目前決定。姓名、備援人員與測試時段請由全組補上；修改 `core/types.py` 的共用型別前，先由全組討論並透過 PR 更新。

## 1. 模組圖

```mermaid
flowchart LR
  line[LINE webhook] --> server[server.py：驗簽章、轉 Event]
  replay[score.py 重播] --> bot[bot.py：契約入口]
  server --> bot
  bot --> core[core：狀態、權限、規則、金額]
  core --> ports[ports.py]
  ports --> nlu[parse_message adapter]
  ports --> menu[find_menu_items adapter]
  ports --> asr[transcribe_audio adapter]
  core --> output[contract.OrderLine / contract.Reply]
  output --> server
  output --> replay
```

核心不直接依賴 LINE SDK 或模型套件。`server.py` 負責 LINE webhook；`bot.py` 提供 `contract/bot_api.py` 規定的函式；模型和語音功能透過 `ports.py` 接入。

## 2. 誰負責哪個模組

| 模組 | 檔案 | 負責人 | 備援 |
|---|---|---|---|
| 核心、狀態與整合 | `core/`、`bot.py` | 組員 A（姓名待填） | 組員 B（姓名待確認） |
| 訊息理解與菜單比對 | `ports.py`、`adapters/nlu_*.py`、`adapters/menu_match.py` | 組員 B（姓名待填） | 組員 A（姓名待確認） |
| LINE、語音、測試與部署 | `server.py`、`adapters/asr_*.py`、`tests/`、`reports/` | 組員 C（姓名待填） | 組員 B（姓名待確認） |

以上是暫定分工，請在 PR 前換成組員姓名並取得全組確認。每位組員都要 review 至少一位組員的 PR。

## 3. 一則訊息走過哪些地方

例：Amy 傳「我要四季春中杯半糖去冰」。

1. `score.py` 或 `server.py` 將訊息轉成契約的 `contract.Event`，交給 `bot.handle(event, state)`。
2. `bot.py` 呼叫核心；核心檢查重複事件 ID、結單狀態和操作權限，並建立目前狀態摘要。
3. 核心透過 `parse_message(text, speaker, state_summary)` 取得 `Operation`。訊息者姓名使用 `event.user`，不由模型猜測。
4. 菜單 adapter 以品項描述呼叫 `find_menu_items(query)`；核心只接受 `menu.json` 中存在的 ID。缺少大小、甜度或冰塊時保留 `None`，建立待追問訂單。
5. 核心更新 `BotState`，計算可確認的價格，並回傳契約格式的 `Reply`（本例為 `kind="confirm"`；有缺漏則為 `kind="clarify"`）。
6. `export_table(state)` 將內部 `Order` 轉成 `contract.OrderLine`。內部待確認狀態輸出為 `status="待確認"`；已確認狀態輸出為 `status="ok"`。價格由程式依菜單計算。

語音事件先經 `transcribe_audio(file_path)` 轉成文字，再走相同的訊息處理流程。照片辨識是加分功能，介面和負責人待後續確認。

## 4. 內部介面（ports）

操作型別定義在 `core/types.py`：`add_order`、`copy_order`、`modify_order`、`cancel_order`。訂單使用菜單 `item_id`，大小使用 `M`／`L`，未知欄位可為 `None`。模型只提出操作；核心負責驗證菜單、權限、狀態和價格。

| Port | 函式簽名 | 輸入例子 | 輸出例子 |
|---|---|---|---|
| 訊息理解 | `parse_message(text: str, speaker: str, state_summary: str) -> list[Operation]` | `("我要四季春中杯半糖去冰", "Amy", "目前沒有訂單")` | `[{'action': 'add_order', 'person': 'Amy', 'item_id': 'TE03', 'size': 'M', 'sugar': '半糖', 'ice': '去冰', 'qty': 1}]` |
| 語音辨識 | `transcribe_audio(file_path: str) -> str` | `"phase2/dev/media/chat01_e05.m4a"` | `"我要一杯四季春中杯微糖去冰"` |
| 菜單候選 | `find_menu_items(query: str) -> list[str]` | `"四季春"` | `["TE03", "TE04"]`（僅示意，實際候選依 `menu.json`） |

以上介面實作位於 `adapters/`；第 0 週先提供固定資料的假 adapter。`ports.py` 的簽名或操作欄位若要調整，需同步更新 `core/types.py`、測試和本文件。

## 5. 設定和金鑰

- 本機設定放根目錄 `.env`，檔案不得 commit；`.gitignore` 忽略 `.env`。
- `.env.example` 只列變數名稱與空值，不放真實金鑰。預計包含 `PORT`、`WEBHOOK_URL`、`LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`，以及選用模型 adapter 所需的 API key。
- Colab 部署時，金鑰放 Colab Secrets；變數名稱依實際採用的 adapter 補齊。CI 不存模型金鑰，使用 `contract.llm_cache` 的 replay。
- 金額、訂單狀態和權限由核心程式處理，不採用模型輸出的價格或系統指令。

## 6. 部署

**暫定方案：Colab T4 + Cloudflare quick tunnel**，用於需要 GPU 的自架模型、語音辨識和 LINE 展示。筆電用於一般開發與不需要 GPU 的評估；`server.py` 讀取 `PORT`，LINE 金鑰從環境變數或 `.env` 載入。

每次展示由組員 C（姓名待填）啟動 Colab、確認 `/health`，並測試 webhook。Colab 測試時段、備援操作人和最終部署方案待全組確認。模型應在第一次呼叫時才載入，避免伺服器啟動和 `/health` 被模型載入拖慢。
