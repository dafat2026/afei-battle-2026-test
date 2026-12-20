V1.7｜2026 金融引擎測試版
先建立測試 repository，勿覆蓋舊站。解壓後上傳所有檔案及 .github；Settings > Pages > Source 選 GitHub Actions；Actions > Afei daily update > Run workflow。
每日台灣時間 08:15、16:15 排程（可能延遲）。下午台股新收盤、美股沿用上一完成交易日；非同步市場估值，並非同時點價格。2026截止12/31，最後美股需2027/1/1早上取得。
finance.py 使用 Yahoo split-normalized Close 反推歷史當時股價及股數，除息日收盤價再投入，含 Capital Gains；零碎股、免稅費。ledger.json 記錄每日股數、累積投入成本（含股息）、市值、交易事件及MDD。美股小韭菜沿用原扣200萬元，非真實交易。日匯率非精確收盤匯率。
離線測試通過；Yahoo/TWSE網路、公司行動官方核對、GitHub排程及部署尚未驗證。四大分頁尚未改造，沿用V1.6畫面；帳務JSON尚未接入調查局。
更新失敗不部署。公開repository內的原始行情及admin也可讀取，請勿上傳私人資料或金鑰，行情再散布須確認授權。Pages僅發布index.html。
