# tw-stock-data

台股儀表板用的雲端資料紀錄。GitHub Actions 每個交易日晚上自動從期交所 OpenAPI(官方開放資料)抓三大法人未平倉,存到 `data/oi_hist.json`,讓儀表板不用每天開也能算出「增減」。

- 12/14 的資料取自期交所官網「三大法人-區分各期貨契約/選擇權買賣權分計-依日期」查詢頁
- 之後每天由 `scripts/oi.py` 從 openapi.taifex.com.tw 自動記錄
