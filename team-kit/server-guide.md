# LINE 接頭雛形：`server.py`＋`bot.py` 使用說明

這兩個檔案是「接上 LINE」這一段的骨架：

| 檔案 | 是什麼 | 要不要改 |
|---|---|---|
| `server.py` | LINE 接頭（adapter）：驗簽章、把 LINE 訊息變成契約的 `Event`、呼叫 `bot.handle()`、把回覆送回群組、提供 `/health` 和 `/table` | **要補完**：伺服器、驗簽章、`/health`、`/table` 已經寫好；和 LINE 說話的函式（`call_line`、`line_reply`、`line_name`、`line_content`、`get`、`to_event`）只有說明，`to_row` 是錯的。照 `contract/webhook.md` 寫，寫完 `score.py --smoke` 必過全部 ✓ |
| `bot.py` | 假的核心：每則訊息回「收到：…」，表是空的 | **要改**：換成你們真正的核心 |

兩個都複製到 repo **最上層**（和 `tools/`、`.env` 同一層，見 `team-guide.md` 的 repo 結構）。`server.py` 只多用一個套件 **python-dotenv**（L19 用過的 `load_dotenv`）：已經寫在 `team-kit/requirements.txt`（和 `requirements-ci.txt`），一起複製到 repo 最上層；筆電上 `pip install -r requirements.txt`，Colab 啟動器會自己裝。

```
order-bot/
├─ server.py      ← 複製過來，補完 LINE 的函式
├─ bot.py         ← 先照抄，之後換成你們的核心
├─ requirements.txt、requirements-ci.txt ← 照抄，之後加你們自己的套件
├─ tests/test_contract.py ← 照抄：bot.py 有沒有照契約（CI 會跑）
├─ .env           ← 從 .env.example 複製，填兩個金鑰（不 commit）
└─ tools/         ← score.py、contract/、menu.json、phase2/
```

**要填的設定只有兩個值**：`LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`。其他設定都有預設值。放哪裡和 L19 一樣有兩種方法：

| | 放哪裡 | 怎麼變成環境變數 |
|---|---|---|
| 方法 1：Colab | 左邊 🔑 Secrets | Secrets **不會自己**變成環境變數：啟動器第 2 格用 `userdata.get()` 讀出來、放進 `os.environ`，之後開的 `server.py` 才讀得到 |
| 方法 2：筆電 | repo 最上層的 `.env`（從 `.env.example` 複製） | `server.py` 一開始呼叫 `load_dotenv()` 讀進來 |

兩種都有時，**環境變數優先**（`load_dotenv` 預設不會蓋掉已經有的值）。`score.py` 也用同樣的規則讀 `.env`，所以兩邊拿到的 secret 一定一樣。

---

## 1. 接真的 LINE

### 1-1. 申請 LINE 官方帳號、拿兩個金鑰（第一次做，一個人做就好）

2024-09-04 起，不能直接在 LINE Developers 後台建 Messaging API channel，要先有「LINE 官方帳號」：

1. 到 LINE Official Account Manager 建一個官方帳號（免費方案就夠）。
2. 帳號的「設定 → Messaging API」→ **啟用 Messaging API**，選一個 provider（選了不能改，用全組共用的名字）。
3. 用同一個 LINE 帳號登入 **LINE Developers Console**，會看到這個 channel：
   - **Basic settings** 分頁 → **Channel secret** → 填進 `.env` 的 `LINE_CHANNEL_SECRET`
   - **Messaging API** 分頁 → **Channel access token (long-lived)** → 按 Issue → 填進 `LINE_CHANNEL_ACCESS_TOKEN`
4. 同一個 **Messaging API** 分頁：
   - **Use webhook** 打開
   - **Allow bot to join group chats** 打開（機器人才能被拉進群組）
   - **Auto-reply messages**、**Greeting messages** 關掉（不然官方帳號會自己亂回）

（LINE 的選單名稱偶爾會改；找不到就問 AI：「LINE 官方帳號怎麼打開 webhook、允許加入群組」。）

> 兩個金鑰等於這個機器人的密碼：只放 `.env` 和 Colab Secrets，**不要貼進程式、不要 commit、不要貼到群組**。外洩了就到後台重發。

### 1-2. 開伺服器、給 LINE 一個公開網址

LINE 只會把訊息送到 **https 的公開網址**，所以需要 tunnel。

**用 Colab（建議）**：打開 `colab_launcher.ipynb`，Secrets 放好金鑰，從上到下執行。它會開 `server.py`、開 tunnel、自動把網址設成 LINE 的 webhook。

**用自己的電腦**：先安裝 cloudflared（Cloudflare 的免費 tunnel 工具，不用帳號；不會裝就問 AI「Windows／Mac 怎麼安裝 cloudflared」），再開兩個終端機：

```
python -X utf8 server.py
cloudflared tunnel --url http://localhost:8000
```

cloudflared 會印出一個 `https://….trycloudflare.com`。到 Developers Console 的 **Messaging API → Webhook URL** 填 `https://….trycloudflare.com/callback`，按 **Verify**，看到 Success 就通了。（tunnel 網址每次開都不一樣，重開要重填。）

### 1-3. 在群組試試看

把官方帳號加進你們的 LINE 群組，打「我要四季春」。機器人應該回「收到：我要四季春」，`server.py` 的視窗也會印出：

```
[12:03:11] Amy：我要四季春
    → other：收到：我要四季春
```

---

## 2. 用 score.py 測（不用真的 LINE、不用 tunnel）

score.py 會**扮演 LINE**：它自己開一個模擬的 LINE（port 8766），照真的 LINE 的格式把訊息送給你們的伺服器，再收你們的回覆。

### 要改什麼？只有一個地方：開伺服器時加 `--test`

| | 接真的 LINE | 給 score.py 測 |
|---|---|---|
| 誰送訊息來 | 真的 LINE（經過 tunnel） | score.py（直接連 `localhost`） |
| 開伺服器 | `python -X utf8 server.py` | `python -X utf8 server.py --test` |
| 回覆送到哪 | `https://api.line.me` | score.py 的模擬 LINE `http://127.0.0.1:8766` |
| 簽章用的 secret | `.env` 的 `LINE_CHANNEL_SECRET` | 一樣：score.py 也讀同一個 `.env` |
| 送到哪個網址 | Webhook URL（tunnel） | `.env` 的 `WEBHOOK_URL`（預設 `http://localhost:8000/callback`） |

**為什麼要 `--test`？** 沒加的話，你們的伺服器會把回覆送去真的 `api.line.me`；score.py 給的是假的 replyToken，真的 LINE 會拒絕，score.py 也收不到任何回覆（`--smoke` 會顯示「回覆送到模擬 LINE：0 則」）。

**score.py 本身不用改**，`.env` 也不用改。score.py 會自己從 `.env` 讀 `WEBHOOK_URL` 和 `LINE_CHANNEL_SECRET`，所以簽章一定對得上。

### 步驟（兩個終端機，都在 repo 最上層）

終端機 1：開伺服器（測試模式）

```
python -X utf8 server.py --test
```

終端機 2：

```
python -X utf8 tools/score.py --smoke                    # ① 接頭檢查：每項 ✓／✗，不打分數
python -X utf8 tools/score.py --phase 2 --mode webhook   # ② 整份開發集走一遍、打分數
```

- ①：`server.py` 補完、配上假的 `bot.py`，應該是「必過 7/7、之後要過 2/2」。還沒補完的函式會讓對應的項目 ✗，正好告訴你們還差哪裡。
- ②：跑的時候打開 `http://localhost:8765`，會看到模擬的 LINE 群組一則一則跑。跑完的報告在 `report.html`。假的 `bot.py` 只會回「收到」，所以分數接近 0，這是正常的。

### 同時開著真的 LINE，又想測？

真的那個佔了 port 8000，測試的換一個 port，再告訴 score.py：

```
python -X utf8 server.py --test --port 8001
python -X utf8 tools/score.py --smoke --webhook-url http://localhost:8001/callback
```

（Colab 啟動器第 8 格就是這樣做的。）

### 不用伺服器的測法：direct 模式

`python -X utf8 tools/score.py --phase 2 --bot bot.py` 直接呼叫 `bot.py`，完全不經過 `server.py`。平常寫核心用這個最快；CI 也是跑這個。webhook 模式是用來確認「接頭沒有把資料弄壞」：**同一個 `bot.py`，webhook 模式和 direct 模式的分數要一樣**（用 `--cache replay` 時會完全一樣）。

---

## 3. 接上你們的核心

`server.py` 只會呼叫 `bot.py` 的三個函式（契約，見 `tools/contract/bot_api.py`）：

```python
new_state()              # 一個群組的初始狀態（格式你們自己定）
handle(event, state)     # → (新的 state, [Reply, ...])
export_table(state)      # → [OrderLine, ...]
```

把 `bot.py` 裡這三個函式換成你們真正的核心，`server.py` 補完之後就不用再動。換完照順序檢查：

1. `python -X utf8 tools/check_contract.py --phase 2 --bot bot.py`
2. `python -X utf8 tools/score.py --phase 2 --bot bot.py`（direct）
3. `server.py --test`＋`score.py --phase 2 --mode webhook`：分數要和第 2 步一樣
4. 真的 LINE 群組手打幾則

`server.py` 負責的事（寫在 server.py，不用在 `bot.py` 再做）：

- 每個群組一份 state（用 `groupId` 分開）
- `Event.user` 是 LINE 上的顯示名稱（不是 userId）
- 語音、照片已經下載好，`Event.file` 是檔案路徑
- `Reply.kind` 會變成 `X-Order-Bot-Kind` 標頭；一次最多回 5 則
- `bot.py` 出錯時，伺服器不會掛掉：錯誤訊息印在視窗（Colab 是 `server.log`），那則訊息不回覆

`bot.py` 要自己做的事：

- **LINE 重送的訊息只算一次**：同一則訊息的 `Event.id` 會一樣（假的 `bot.py` 已經示範）。
- **10 秒內回完**：LLM 太慢，LINE 會當成失敗。慢的話在 L5 備忘錄裡討論。
- **state 只存在記憶體**：伺服器重開，訂單就不見了。要不要存檔（例如 CSV、Google Sheet），是你們架構的決定，寫進 `ARCHITECTURE.md`。

---

## 4. 出問題時

| 看到什麼 | 多半是 | 怎麼辦 |
|---|---|---|
| `缺 LINE_CHANNEL_SECRET 或 LINE_CHANNEL_ACCESS_TOKEN` | `.env` 沒建、放錯資料夾；Colab：Secrets 沒開「筆記本存取權」或沒先執行啟動器第 2 格 | `.env` 要和 `server.py` 同一層 |
| `缺 python-dotenv` | 沒安裝 | `pip install -r requirements.txt` |
| 伺服器印 `✗ 簽章不對，拒絕` | secret 填錯（多了空白、貼成 access token） | 到 Basic settings 重新複製 Channel secret |
| `--smoke`：回覆送到模擬 LINE 0 則 | 伺服器沒加 `--test` | 重開：`python -X utf8 server.py --test` |
| `--smoke`：連不到 `/health` | 伺服器沒開、port 不一樣 | 看伺服器視窗印的網址；port 不同就加 `--webhook-url` |
| LINE 後台按 Verify 失敗 | 網址少了 `/callback`、tunnel 關了、伺服器沒開 | 三個都檢查；tunnel 重開網址會變 |
| 群組裡機器人不回 | Use webhook 沒開、Auto-reply 沒關、機器人不在群組 | 看 1-1 的第 4 步；伺服器視窗有沒有印出訊息？沒有 → LINE 沒送來 |
| 伺服器印 `✗ 處理這則訊息時出錯` | `bot.py` 的錯 | 看下面印的錯誤訊息，先用 direct 模式重現 |
| 伺服器重開後表是空的 | state 只在記憶體 | 正常；見第 3 節最後一點 |
