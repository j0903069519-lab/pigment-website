# 顏料網站

稻花香顏料訂購網站的初版靜態專案。

## 專案內容

- `index.html`：網站主頁
- `styles.css`：平板優先的版面與商品卡樣式
- `app.js`：搜尋、色系篩選、數量選擇、訂單文字產生
- `data/pigments.json`：由 `顏料.xlsx` 轉出的 251 筆顏料資料，包含色系、名稱、色號、價格、重量
- `assets/pigment-photos/`：手機上傳的原始顏料合照
- `assets/product-photos/`：從合照裁出的單一顏料商品照
- `source-data/顏料.xlsx`：原始 Excel 商品清單備份
- `_scratch/`：先前尋找照片時產生的暫存檢查資料，不是正式網站必要檔案

## 目前功能

- 顯示 251 款顏料
- 顯示每包價格與重量
- 搜尋顏料名稱、色號、色系
- 依色系篩選
- 使用加減按鈕選擇數量
- 有實拍照的顏料優先排序
- 無照片的顏料用色系圓點暫代
- 填寫收件人、電話、地址、備註
- 產生可複製的訂單文字

手機先選貨，再送出詢貨。店主核庫存、輸入運費後，客人從原瀏覽器或專屬連結看到含運總額，親自確認購買；核款與寄送由店主人工作業。店主接單、人工報價、備份還原及 LINE 實測結果見 [營運紀錄](docs/operations.md)。

## 本機測試

正式顏料商店（mini 執行，WorkSSD 保存詢貨資料）：

```text
https://pigment.fishshrimpstudio.com/
```

開發時使用隔離的假訂單庫。啟動時可指定 HOST、PORT 與 DATABASE_PATH：

```sh
HOST=127.0.0.1 DATABASE_PATH=/tmp/pigment-fixture.sqlite3 python3 -m server.app
```

後端本機網址：

```text
http://127.0.0.1:8787/
```

## LINE 內商店

專案已加入 LINE 官方帳號、LIFF、LINE Pay 串接用的後端骨架：

- `server/app.py`：網站與 API 後端
- `server/db.py`：SQLite 訂單資料庫
- `server/line_bot.py`：LINE 機器人回覆與通知
- `server/line_pay.py`：LINE Pay 建立付款與確認付款
- `.env.example`：正式環境設定範本
- `docs/line-commerce-setup.md`：LINE 官方帳號、LIFF、LINE Pay 設定步驟

正式上線時需將網站部署到可公開存取的後端網址，再把該網址填入 LINE Developers 與 LINE Pay 設定。

正式資料保存、憑證及部署順序見 [營運紀錄](docs/operations.md)。

## 補照片方式

目前商品照是從多包合照裁切出來的臨時版本。後續若重拍單包照片，建議：

1. 每張照片只拍一包顏料。
2. 標籤上的名稱、色號、重量、價格盡量清楚。
3. 檔名可先不整理，傳上來後再統一對應到 `app.js` 的 `productPhotos`。
4. 替換完成後，有照片的品項會自動排到清單前面。
