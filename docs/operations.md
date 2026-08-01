# 稻花香顏料網站營運紀錄

最後更新：2026-08-01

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
DATABASE_PATH=server/orders.sqlite3
LINE_CHANNEL_SECRET=存在 Render
LINE_CHANNEL_ACCESS_TOKEN=存在 Render
LINE_LIFF_ID=2010752858-Rl4v1QSR
LINE_ADMIN_USER_ID=尚未設定或存在 Render
RICH_MENU_SETUP_TOKEN=存在 Render
ADMIN_TOKEN=可選；未設定時沿用 RICH_MENU_SETUP_TOKEN
LINE_PAY_SANDBOX=true
```

## 後台

後台網址：

```text
https://pigment-line-shop.onrender.com/admin
```

後台密碼規則：

- 若 Render 有設定 `ADMIN_TOKEN`，使用 `ADMIN_TOKEN`
- 若沒有設定 `ADMIN_TOKEN`，使用 `RICH_MENU_SETUP_TOKEN`

後台目前功能：

- 查看訂單
- 查看收件資料、電話、地址、備註
- 查看商品明細、總包數、總金額
- 更新狀態：待付款、已付款、備貨中、已出貨、已取消

## 訂單資料庫

目前使用 SQLite：

```text
server/orders.sqlite3
```

注意：Render 免費服務上的 SQLite 不適合長期保存正式營業資料。真正開始穩定接單前，建議改成 PostgreSQL、Supabase，或同步到 Google Sheet。

## 商品設定

- 商品資料：data/pigments.json
- 現行價格：每包 120 元
- 現行重量：15 克

## LINE Rich Menu

Rich Menu 設定入口：

```text
https://pigment-line-shop.onrender.com/admin/setup-rich-menu?token=管理密碼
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
