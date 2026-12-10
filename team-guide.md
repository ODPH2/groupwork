# 第 2 階段團隊指南：先定架構，再用 GitHub 分工

> 4 個人各寫各的，最後一定合不起來。這份講三件事：**怎麼先把介面定好**、**怎麼用 GitHub 一起改同一份程式**、**伺服器和 score.py 在哪裡跑**。
> 要做到什麼看 `phase2-requirements.md`；外面的介面看 `contract/`。

## 1. Ports and adapters：核心不認識 LINE

```
 輸入接頭（adapter）             核心（core）                    零件（adapter）
 ─────────────────            ─────────────────             ─────────────────
 LINE webhook  ─┐                                       ┌─ 雲端 LLM（Gemini…）
 score.py 重播 ─┼──→  handle(event, state) ──→ port ──┼─ 自架 LLM（T4）
 Gradio 頁面   ─┘     狀態、規則、權限、金額             ├─ ASR（語音轉文字）
                                                        └─ CSV／Google Sheet
```

- **核心**只做一件事：收到一個 `Event`，更新狀態、決定要回什麼。它不知道訊息是從 LINE 來的還是從 score.py 來的，也不知道背後是哪一個模型。
- **port（介面）**是核心呼叫零件的函式，例如 `nlu.parse(text, 狀態摘要) -> list[操作]`、`asr.transcribe(音檔) -> str`。**名稱和格式你們自己定**，寫在 `ports.py`。
- **adapter（接頭、零件）**是 port 的實作。同一個 port 可以有好幾個：雲端 NLU、自架 NLU。

好處：
- score.py 和 LINE 呼叫**同一個** `handle()`：score.py 的分數就是 LINE 上的表現。
- L5 比雲端和自架，只要**換一個 NLU 零件**，其他都一樣，比較才公平（和 L19 一樣）。
- 四個人可以同時做：介面定好了，每個人做自己的零件，用**假零件**先頂著別人還沒做好的部分。

## 2. 第 0 週：架構 PR（先交這個，才開始寫功能）

開一個 branch `architecture`，PR 裡要有：

| 檔案 | 內容 |
|---|---|
| `ARCHITECTURE.md` | 照 `team-kit/ARCHITECTURE.md` 填：模組圖、誰負責哪個、一則訊息走過哪些地方、你們的 port、設定、部署 |
| `core/types.py` | 你們**自己的**型別：狀態、LLM 回的「操作」（新增／複製／修改／取消…）。和 `contract/` 的不一樣：contract 是外面的，這個是裡面的 |
| `ports.py` | 每個 port 一個函式簽名＋docstring＋一個輸入輸出的例子 |
| 假零件 | 每個 port 先放一個回傳固定假資料的版本，讓 `score.py` **第一天就跑得完**（分數很低沒關係） |
| `server.py` | LINE 接頭：直接用 `team-kit/server.py`（見下面的檢查點），`score.py --smoke` 的「必過」全部 ✓ |
| `tests/` | 先放 `team-kit/tests/test_contract.py`（`bot.py` 有沒有照契約；假的 `bot.py` 就會通過）。再每個 port 一個小測試：任何零件都要通過同一個測試（換零件不會壞） |
| `tools/` | 原封不動複製 starter kit 的 `score.py`、`check_contract.py`、`contract/`、`menu.json`、`phase2/` |
| 其他 | `requirements.txt`、`requirements-ci.txt`（從 `team-kit/` 複製，版本寫死，之後加你們自己的套件）、`.env.example`、`.gitignore`（要有 `.env`）、`.github/workflows/check.yml` |

講師看過、全組都 approve 才合併。**之後要改 `core/types.py`，要開 PR、全組同意。**這就是契約：別人的程式靠它。

建議的 repo 結構：

```
order-bot/
├─ bot.py                 # new_state / handle / export_table：只把核心接出來
├─ server.py              # LINE 接頭：照抄 team-kit/server.py，不用改
├─ core/                  # 狀態、規則、金額；不 import 任何模型或 LINE 的套件
├─ adapters/              # nlu_cloud.py、nlu_local.py、asr_whisper.py、menu_match.py…
├─ ports.py
├─ tests/
├─ tools/                 # starter kit，不要改
├─ reports/               # Colab 實跑的 report.json／report.html（備忘錄引用）
├─ llm_cache.jsonl        # CI 重播用（第 5 節）
├─ ARCHITECTURE.md  requirements.txt  requirements-ci.txt  .env.example  .gitignore
└─ .github/workflows/check.yml   .github/PULL_REQUEST_TEMPLATE.md
```

### 檢查點：LINE 接頭先通（`score.py --smoke`）

**LINE 接頭已經幫你們寫好了**：`team-kit/server.py`（接頭）和 `team-kit/bot.py`（只會回「收到」的假核心），複製到 repo 最上層，`.env` 填 `LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN` 兩個值就能接真的 LINE。怎麼申請金鑰、怎麼接、怎麼測，看 **`team-kit/server-guide.md`**。

點餐邏輯還沒寫，也能先確認 LINE 這一段接好了。`--smoke` 不打分數，只扮演 LINE 送幾則訊息給你們的伺服器，逐項打 ✓／✗，打 ✗ 的會告訴你怎麼修：

1. 開伺服器，**加 `--test`**：`python -X utf8 server.py --test`（回覆改送到 score.py 的模擬 LINE；`.env` 不用改）
2. 另開一個終端機：

```
python -X utf8 tools/score.py --smoke
```

（網址和 secret 從 `.env` 的 `WEBHOOK_URL`、`LINE_CHANNEL_SECRET` 讀，和伺服器讀同一份，所以簽章一定對得上。）

| 檢查什麼 | 必過？ | 為什麼 |
|---|---|---|
| `GET /health` 回 `{"ok": true, "contract": "1.0"}` | 必過 | 講師的程式先用它確認你們開著 |
| 簽章正確的訊息：10 秒內回 200 | 必過 | LINE 等不到 200 會重送 |
| 回覆送到模擬 LINE | 必過 | 伺服器有加 `--test`（自己寫的接頭：有讀 `LINE_API_BASE`） |
| 呼叫 LINE API 帶 `Authorization: Bearer …` | 必過 | 真的 LINE 沒帶會拒絕 |
| 回覆帶 `X-Order-Bot-Kind` 標頭 | 必過 | score.py 靠它算追問 |
| 簽章錯誤的訊息：回 400、不回覆 | 必過 | 你們的網址是公開的，任何人都能送假訊息進來 |
| `GET /table?group=…` 回 JSON list | 必過 | 還沒有點餐邏輯就先回 `[]` |
| 語音、照片訊息：有從 `LINE_API_DATA_BASE` 下載 | 之後要過（L4） | 第 0 週打 △ 沒關係 |

`team-kit` 的兩個檔案原封不動，就是「必過 7/7、之後要過 2/2」。之後只要把 `bot.py` 換成你們的核心，`server.py` 不用再動：這就是 ports and adapters 的好處。（想自己寫接頭也可以，照 `contract/webhook.md`，一樣要讓 `--smoke` 全過。）

全部 ✓ 之後，改跑 webhook 模式（第 5 節），看你們的機器人整個走一遍開發集。`--smoke` 要開伺服器，所以 CI 不跑它；在筆電或 Colab 跑。

小提醒：`import torch`、`transformers` 放在**函式裡面**（要用的時候才載入），不要放在檔案最上面。這樣 CI 和筆電不用裝這些大套件也跑得動。

## 3. GitHub 流程

**一次設定（組長做）**
1. 建一個 repo（可以是 private），把組員和講師加成 collaborator。
2. Settings → Branches → 保護 `main`：不能直接 push、合併前要 1 個人 approve、CI 要過。
3. 把 `team-kit/PULL_REQUEST_TEMPLATE.md` 放到 `.github/`，`check.yml` 放到 `.github/workflows/`。
4. Issues：每個需求（L1、追問、L2…）開一張；用 Projects 看板排「待做／進行中／review／完成」。

**每天的流程**

```
issue → branch（一個功能一條）→ commit → push → 開 PR（貼 score.py 前後的數字）→ CI 自動檢查 → 組員 review → merge 進 main
```

```
git switch main && git pull                  # 先拿最新的
git switch -c l1-plus-one                    # 開一條新的 branch
# …寫程式、跑 score.py…
git add -p && git commit -m "L1: +1 複製當時的那一杯"
git push -u origin l1-plus-one               # 到 GitHub 開 PR
```

- **PR 寫分數**：這個改動讓哪幾格變好、哪幾格變壞（PR 範本有表格）。分數變低要說為什麼還要合併。
- **review 看什麼**：有沒有違反第 1 節（核心 import 了 LINE 或模型？）、有沒有寫死金鑰或網址、測試有沒有過、數字合不合理。
- **衝突（conflict）**：先 `git switch main && git pull`，回到自己的 branch `git merge main`，打開有 `<<<<<<<` 的檔案，和寫那段的人一起決定留哪個，再 commit。不確定就問 AI：把衝突的那一段貼給它，請它解釋兩邊各改了什麼。
- **金鑰不進 git**：`.env` 在 `.gitignore` 裡。不小心 commit 了 → 扣分，而且**要馬上到後台作廢、重發新的**（刪掉那個 commit 沒有用，GitHub 上已經看得到了）。

## 4. 伺服器放哪裡

LINE 要一個**公開的 HTTPS 網址**；自架模型（L7）、語音（L4）要 **GPU**。課程裡唯一免費的 GPU 是 Colab T4。

| 放哪裡 | 公開網址 | GPU | 適合 |
|---|---|---|---|
| **Colab T4＋tunnel（預設）** | 有（每次開都換，啟動時自動更新 LINE 的 webhook） | 有 | 自架模型、語音；只在預約的測試時段開著 |
| 自己的筆電＋tunnel | 有 | 通常沒有 | 開發、雲端 API 版本 |
| 免費雲端主機（Render、Hugging Face Spaces…） | 固定 | 沒有，閒置會睡著 | 雲端 API 版本 |
| 分離部署（加分的設計） | 固定 | GPU 工作轉給 Colab | 一直在線，又能自架；Colab 沒開時改用雲端 API |

**啟動伺服器（Colab＋tunnel）**：打開 `team-kit/colab_launcher.ipynb`，改第一格的 repo 名稱和 `MODEL_KEYS`（你們的程式讀哪些金鑰），從上到下執行。它會：
1. 從 Colab Secrets 讀金鑰（不寫在筆記本裡）
2. `git clone` 你們的 repo、安裝套件
3. 在背景執行 `python server.py`，用 `/health` 確認開好了
4. 開 Cloudflare quick tunnel，拿到 `https://….trycloudflare.com`
5. 呼叫 LINE 的 API 把這個網址設成 webhook，再請 LINE 測一次 → 這時候到 LINE 群組測試
6. 測完關掉線上機器人（空出 GPU），再跑 score.py（GPU 版）、webhook 模式，把報告存回 GitHub

不管放哪裡：
- **`server.py` 自己開 HTTP 伺服器**，聽 `.env`（或環境變數）的 `PORT`；`team-kit/server.py` 已經做好了。啟動器、score.py 都不會幫你開。
- 設定從 `.env` 讀；`GET /health` 要回 `{"ok": true, "contract": "1.0"}`；每則 10 秒內回完。
- **模型等第一次用到再載入**，不要在 import 或伺服器啟動時就載入。這樣 `/health` 馬上就能回應，而且同一台 T4 上開兩個伺服器時，沒用到的那個不會佔 GPU 記憶體。

## 5. score.py 在三個地方跑

| 在哪裡 | 什麼時候 | 指令 | 檢查什麼 |
|---|---|---|---|
| **筆電** | 寫程式時 | `python -X utf8 tools/score.py --phase 2 --bot bot.py` | 契約＋邏輯，用雲端 API 的零件 |
| **Colab** | 要 GPU 的數字、webhook 模式 | 啟動器第 7、8 格（先執行第 6b 格關掉線上機器人） | 自架模型、語音；模擬 LINE 群組的畫面 |
| **GitHub Actions（CI）** | 每個要合併到 main 的 PR，自動 | `check.yml` | 契約、單元測試、`score.py --cache replay` |

**CI 不呼叫任何模型，也不需要金鑰。**做法是「錄下來、重播」：

1. 每一次呼叫模型都用 `contract/llm_cache.py` 的 `cached(...)` 包起來（看那個檔案最上面的例子）。
2. 在筆電或 Colab 跑一次 `--cache record`：真的呼叫模型，順便把回答錄進 `llm_cache.jsonl`。兩個指令都要跑：
   - `python -X utf8 tools/score.py --phase 2 --bot bot.py --cache record`（開發集）
   - `python -X utf8 tools/check_contract.py --phase 2 --bot bot.py --cache record`（契約檢查和 `tests/test_contract.py` 用的 5 則範例；沒錄的話 CI 會「跳過」這些測試，等於沒測）
3. commit `llm_cache.jsonl`。CI 跑 `--cache replay`：只用錄好的回答，0 元、每次結果都一樣。
4. 改了提示詞 → 錄的 key 對不上 → score.py 會說「有 N 則 cache 沒錄到、跳過了」→ 再 record 一次、commit。

CI 沒有 GPU，所以 L7 的品質要看 Colab 跑出來、commit 在 `reports/` 的報告。

**webhook 模式**（從外面測 LINE 接頭）：先跑過 `--smoke`（第 2 節的檢查點），再用 `python -X utf8 server.py --test` 開伺服器，再跑：

```
python -X utf8 tools/score.py --phase 2 --mode webhook        # 網址、secret 從 .env 讀
```

打開 `http://localhost:8765` 會看到模擬的 LINE 群組，一則一則跑。**webhook 模式的分數要和 direct 模式一樣**（伺服器用 `ORDER_BOT_LLM_CACHE=replay` 開，兩邊才會完全一樣）；不一樣，問題就在 LINE 接頭。

## 6. 角色（建議，可以自己調）

| 角色 | 負責 |
|---|---|
| 核心＋整合 | 狀態、操作、`handle()`；合併前最後檢查 |
| NLU＋自架 | LLM 規則、L7 |
| 菜單＋語音＋照片 | L2、L4 |
| LINE＋評估 | 申請 LINE 官方帳號、部署（Colab／tunnel）、`reports/`、L5 備忘錄 |

每個人都要：負責至少一個模組；review 別人的 PR；寫自己的 **AI 協作紀錄**（和第 1 階段一樣的表格：問了 AI 什麼、它給了什麼、你改了什麼、為什麼）。展示時每個人說明自己的模組，講師會問「這裡為什麼這樣寫？」。

## 7. 時程

| 週 | 交什麼 |
|---|---|
| 第 0 週 | 分組、架構 PR（`check_contract.py` 通過、`score.py --smoke` 必過全部 ✓）、講師回饋 |
| 第 1 週 | L1、L2、追問；每個 PR 附開發集分數 |
| 第 2 週 | L4–L7、備忘錄；講師跑隱藏測驗、現場展示（講師加入你們的群組，手打幾則測試訊息） |
