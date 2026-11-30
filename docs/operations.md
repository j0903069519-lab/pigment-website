# 稻花香顏料網站營運紀錄

2026-11-30 本機候選版本。正式 Render 設定與部署版本須登入核實。

## 正式站與值班方式

正式商店為 https://pigment.fishshrimpstudio.com/ ，後台為同網址的 /admin 。公開網站經專用 Cloudflare Tunnel 連到 mini。SQLite 只由 mini 寫入，詢貨單與狀態異動後，另以 SQLite backup 保存一份經檢查的私有副本。舊 Render 服務保留原 LINE Webhook 和 LIFF 入口，購物與後台引導到正式網域，舊站不再寫單。以下 Render 設定留作歷史接續，除非明確執行主機遷移，勿將它啟用為另一個接單主站。

店主在後台查「待核庫存與報價」，以詢貨單號核對款式和數量，依客人提供的電話或客人主動聯絡的官方 LINE 回覆含運總額。確認報價後改為待付款，核實入帳再標已付款，備貨及出貨後更新狀態。取消或退換貨沿同一單號聯絡。現階段使用人工查單與報價；付款連結、管理員推播均未啟用。

## 網站位置

- 線上商店：https://pigment-line-shop.onrender.com
- 訂單後台：https://pigment-line-shop.onrender.com/admin
- GitHub 專案：j0903069519-lab/pigment-website
- Render 服務：pigment-line-shop

## LINE 設定

- LINE 官方帳號：稻花香新顏彩
- 官方帳號 ID：@159tjtem
- LIFF 商店網址：https://liff.line.me/2010752858-Rl4v1QSR
- LIFF ID：2010752858-Rl4v1QSR
- Webhook URL：https://pigment-line-shop.onrender.com/line/webhook

## Render 環境變數

這些值放在 Render 的 Environment 裡。密碼與 token 不要放進 GitHub。

```text
APP_ENV=production
APP_BASE_URL=https://pigment-line-shop.onrender.com
DATABASE_PATH=實際持久磁碟上的既有 SQLite 絕對路徑
LINE_CHANNEL_SECRET=存在 Render
LINE_CHANNEL_ACCESS_TOKEN=存在 Render
LINE_LIFF_ID=2010752858-Rl4v1QSR
LINE_ADMIN_USER_ID=尚未設定或存在 Render
RICH_MENU_SETUP_TOKEN=存在 Render
ADMIN_TOKEN=獨立後台管理憑證
LINE_PAY_SANDBOX=true
```

## 後台

後台網址：

```text
https://pigment-line-shop.onrender.com/admin
```

後台密碼規則：

- 若 Render 有設定 `ADMIN_TOKEN`，使用 `ADMIN_TOKEN`
- 缺少獨立的 `ADMIN_TOKEN` 時後台會拒絕存取。重新整理後需再輸入後台密碼。

後台目前功能：

- 查看訂單
- 查看收件資料、電話、地址、備註
- 查看商品明細、總包數、總金額
- 更新狀態：待付款、已付款、備貨中、已出貨、已取消

## 訂單資料庫

歷史預設路徑（正式值待查）：

```text
server/orders.sqlite3
```

注意：Render 免費服務上的 SQLite 不適合長期保存正式營業資料。真正開始穩定接單前，建議改成 PostgreSQL、Supabase，或同步到 Google Sheet。

## 商品設定

- 商品資料：data/pigments.json
- 現行價格：每包 120 元
- 現行重量：15 克

## LINE Rich Menu

Rich Menu 設定使用 POST，憑證置於 X-Setup-Token 標頭。

```text
POST /admin/setup-rich-menu
```

目前底部選單：

- 選購顏料：開啟 LIFF 商店
- 聯絡客服：送出「客服」訊息
- 付款說明：送出「付款說明」訊息

## 還沒完成

- 正式付款串接
- 長期穩定資料庫
- 訂單推播給管理者
- 商品後台管理
- 出貨與對帳流程

## 下一步建議

1. 先設定 `LINE_ADMIN_USER_ID`，讓新訂單直接通知管理者。
2. 做一次完整下單測試：LINE 選單、選商品、填資料、送出、後台查看。
3. 增加訂單匯出 CSV，先讓訂單可以備份。
4. 再決定正式付款方式。
5. 正式接單前，將 SQLite 換成穩定資料庫。


## 候選版本部署順序

1. 在 Render 管理端核對現行服務、部署提交、磁碟、實際資料庫與管理權限。先備份既有庫並在私有位置打開還原檔核單；移動資料前暫停收單，再做一次最終備份。
2. 備份工具為 `tools/backup_orders.py`，參數依序為來源庫與新備份檔。備份含收件資料，存入店主限定、專案外的目錄，另保留站外副本。回復時還原到新路徑並核對，不覆寫仍有新訂單的庫。
3. 將經驗證的庫放在實際掛載的持久磁碟上。新服務在 production 要求 DATABASE_PATH 為專案外且已存在的絕對檔案路徑；先確認持久性與掛載，再重新部署。部署前設定獨立 ADMIN_TOKEN，確認沒有未結清 LINE Pay 交易，舊版未保存交易對應的款項須與商家對帳。
4. 測試環境使用隔離庫及測試憑證，執行 `python3 -m unittest discover -s tests`。對照原單號驗收重送、付款、後台與備份。正式環境保留唯一訂單庫。將來若回退程式，需保留新增的 checkouts 表與所有新增訂單，勿回退至已知不安全的舊版對外收單。
