# tw-stock-data

台股儀表板用的雲端資料紀錄。GitHub Actions 每個交易日晚上自動從期交所 OpenAPI(官方開放資料)抓三大法人未平倉,存到 `data/oi_hist.json`,讓儀表板不用每天開也能算出「增減」。

- 12/14 的資料取自期交所官網「三大法人-區分各期貨契約/選擇權買賣權分計-依日期」查詢頁
- 之後每天由 `scripts/oi.py` 從 openapi.taifex.com.tw 自動記錄

## 對話長度提醒

在這個 repo 開的 Claude Code 對話會自動檢查長度(`.claude/hooks/context_watch.py`):

- 🟡 20 萬 tokens:主題告一段落就換新對話
- 🔴 35 萬 tokens:請 Claude 寫交接摘要後換新對話,之後每多 10 萬再提醒一次
- ⏰ 閒置超過快取時效才又送訊息,且對話超過 10 萬 tokens:提醒這次要重新寫入快取

門檻可用環境變數 `CONTEXT_WATCH_WARN`、`CONTEXT_WATCH_HIGH` 調整。隨時想看目前長度,跟 Claude 說「跑一下對話長度報告」,或執行 `python3 .claude/hooks/context_watch.py --report`。
