# 架構（第 0 週交，之後要改先在群組講、全組同意）

> 範本：每一節都要填。寫給「下禮拜才加入的組員」看：看完就知道東西在哪、怎麼接。

## 1. 模組圖

<!-- 畫出：輸入接頭（LINE webhook、score.py 重播…）→ 核心 handle() → 你們的 port → 零件（雲端 LLM、自架 LLM、ASR…）。
     可以用 Mermaid，GitHub 會畫出來： -->
```mermaid
flowchart LR
  LINE[LINE webhook 接頭] --> core[核心 handle]
  replay[score.py 重播] --> core
  core --> nlu[NLU port] --> cloud[雲端 LLM 零件]
  nlu --> local[自架 LLM 零件]
  core --> menu[菜單比對 port]
  core --> asr[ASR port]
```

## 2. 誰負責哪個模組

| 模組 | 檔案 | 負責人 | 備援 |
|---|---|---|---|
| 核心＋狀態 | `core/` | | |
| NLU（雲端、自架） | `adapters/nlu_*.py` | | |
| 菜單比對、ASR、照片 | `adapters/` | | |
| LINE 接頭、評估、L5 | `server.py`、`reports/` | | |

## 3. 一則訊息走過哪些地方

<!-- 用「Ben：珍奶」走一遍：哪個函式收到、呼叫哪個 port、state 怎麼變、回了哪一則 Reply（kind 是什麼）。 -->

## 4. 你們自己定的介面（ports）

<!-- 每個 port：函式簽名、輸入一個例子、輸出一個例子。和 ports.py 的 docstring 一致。 -->

## 5. 設定和金鑰

<!-- 哪些值從 .env 讀；.env.example 在哪；金鑰放 Colab Secrets／GitHub Secrets 的哪個名字。 -->

## 6. 部署

<!-- 伺服器放哪裡（Colab T4＋tunnel／筆電／免費雲端主機／分離部署）、為什麼；測試時段誰開機。 -->
