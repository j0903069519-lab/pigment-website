import hashlib
import hmac
import json
import mimetypes
import os
import logging
import re
import secrets
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import config, db, line_bot, line_pay


ROOT = Path(__file__).resolve().parents[1]
PRODUCTS_PATH = ROOT / "data" / "pigments.json"


PUBLIC_FILES = {
    "index.html", "app.js", "styles.css", "admin.html", "admin.js", "admin.css",
    "data/pigments.json", "assets/line-rich-menu.png", "liff-entry.html",
}
PHOTO_PATH = re.compile(r"assets/product-photos/P[0-9]+-[A-Za-z0-9_-]+\.jpg")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load_products():
    return json.loads(PRODUCTS_PATH.read_text(encoding="utf-8"))


def json_response(handler, status, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, X-Line-Signature")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.end_headers()
    handler.wfile.write(body)


def read_json(handler):
    length = int(handler.headers.get("Content-Length", "0"))
    if length <= 0:
        return {}
    if length > 65536:
        raise ValueError("表單資料過長")
    raw = handler.rfile.read(length)
    return json.loads(raw.decode("utf-8"))


def check_token(handler, name, expected):
    supplied = handler.headers.get(name, "")
    return bool(expected) and hmac.compare_digest(supplied.encode(), expected.encode())


def order_public_payload(order):
    return {
        "id": order["id"],
        "quote": db.quote_summary(order) if "shipping" in order else None,
        "lineUserId": order.get("line_user_id") or order.get("lineUserId", ""),
        "lineDisplayName": order.get("line_display_name") or order.get("lineDisplayName", ""),
        "recipient": order.get("recipient", ""),
        "phone": order.get("phone", ""),
        "address": order.get("address", ""),
        "note": order.get("note", ""),
        "items": order.get("items", []),
        "totalQty": order.get("total_qty") or order.get("totalQty", 0),
        "totalPrice": order.get("total_price") or order.get("totalPrice", 0),
        "status": order.get("status", ""),
        "paymentMethod": order.get("payment_method") or order.get("paymentMethod", ""),
        "linepayTransactionId": order.get("linepay_transaction_id") or order.get("linepayTransactionId", ""),
        "createdAt": order.get("created_at") or order.get("createdAt", ""),
        "updatedAt": order.get("updated_at") or order.get("updatedAt", ""),
    }


def build_order(payload):
    if not isinstance(payload, dict):
        raise ValueError("表單格式不正確")
    for field in ("recipient", "phone", "address"):
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            raise ValueError("請填寫收件人、電話及地址")
    products = {product["id"]: product for product in load_products()}
    items = []
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raise ValueError("商品清單格式不正確")
    for raw_item in raw_items:
        if not isinstance(raw_item, dict):
            raise ValueError("商品資料不正確")
        product = products.get(raw_item.get("id"))
        qty = raw_item.get("qty")
        if not product or type(qty) is not int or qty < 1 or qty > 2147483647:
            raise ValueError("請核對商品與包數")
        items.append({"product": product, "qty": qty})
    if not items:
        raise ValueError("請先選擇至少一款顏料")

    total_qty = sum(item["qty"] for item in items)
    total_price = sum(item["product"]["price"] * item["qty"] for item in items)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    order_id = f"IH{timestamp}-{secrets.token_hex(6).upper()}"
    created_at = now_iso()
    return {
        "id": order_id,
        "lineUserId": payload.get("lineUserId", ""),
        "lineDisplayName": payload.get("lineDisplayName", ""),
        "recipient": payload.get("recipient", "").strip(),
        "phone": payload.get("phone", "").strip(),
        "address": payload.get("address", "").strip(),
        "note": payload.get("note", "").strip(),
        "items": items,
        "totalQty": total_qty,
        "totalPrice": total_price,
        "status": "pending_payment" if line_pay.is_enabled() else "pending_quote",
        "paymentMethod": "line_pay" if line_pay.is_enabled() else "manual_quote",
        "createdAt": created_at,
        "updatedAt": created_at,
    }


def verify_line_signature(headers, body):
    if not config.LINE_CHANNEL_SECRET:
        return False
    signature = headers.get("X-Line-Signature", "")
    digest = hmac.new(
        config.LINE_CHANNEL_SECRET.encode("utf-8"),
        body,
        hashlib.sha256,
    ).digest()
    expected = __import__("base64").b64encode(digest).decode("utf-8")
    return hmac.compare_digest(signature, expected)


def notify_order(order, prefix=""):
    try:
        line_bot.notify_admin(prefix + line_bot.order_summary(order))
    except Exception:
        logging.warning("管理通知未送達，請依後台查單。單號 %s", order["id"])


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # URL queries can contain provider or legacy management credentials.
        self.log_message("%s %s", self.command, code)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Line-Signature")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/products":
            json_response(self, 200, {"products": load_products()})
            return
        if parsed.path == "/api/config":
            json_response(self, 200, {"lineLiffId": config.LINE_LIFF_ID})
            return
        if parsed.path == "/api/orders":
            json_response(self, 405, {"error": "請使用 POST 建立訂單"})
            return
        if parsed.path == "/api/admin/orders":
            self.handle_admin_orders(parsed)
            return
        if parsed.path == "/linepay/confirm":
            self.handle_linepay_confirm(parsed)
            return
        if parsed.path == "/linepay/cancel":
            self.serve_message_page("付款已取消", "你的訂單尚未付款，可以回到 LINE 重新操作。")
            return
        if parsed.path == "/admin/setup-rich-menu":
            json_response(self, 405, {"error": "請使用管理端 POST"})
            return
        if parsed.path in ("/admin", "/admin/"):
            self.serve_static("/admin.html")
            return
        self.serve_static(parsed.path)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/admin/orders/") and parsed.path.endswith("/quote"):
            self.handle_quote(parsed)
            return
        if parsed.path in {"/api/receipt", "/api/receipt/accept"}:
            self.handle_receipt(accept=parsed.path.endswith("/accept"))
            return
        if parsed.path == "/api/orders":
            self.handle_create_order()
            return
        if parsed.path == "/admin/setup-rich-menu":
            self.handle_setup_rich_menu()
            return
        if parsed.path == "/line/webhook":
            self.handle_line_webhook()
            return
        if parsed.path.startswith("/api/admin/orders/") and parsed.path.endswith("/status"):
            self.handle_admin_order_status(parsed)
            return
        json_response(self, 404, {"error": "找不到這個 API"})

    def handle_quote(self, parsed):
        if not check_token(self, "X-Admin-Token", config.ADMIN_TOKEN):
            json_response(self, 403, {"error": "需要後台登入"})
            return
        try:
            order_id = parsed.path.removeprefix("/api/admin/orders/").removesuffix("/quote")
            data = read_json(self)
            db.issue_quote(order_id, data["shipping"], data.get("version"), now_iso())
            db.backup_after_change()
            json_response(self, 200, {"ok": True})
        except db.CheckoutConflict as error:
            json_response(self, 409, {"error": str(error)})
        except (ValueError, KeyError, TypeError):
            json_response(self, 400, {"error": "請核對運費資料。"})

    def handle_receipt(self, accept=False):
        try:
            data = read_json(self)
            request_id = str(uuid.UUID(str(data["requestId"])))
        except (ValueError, TypeError, KeyError):
            json_response(self, 400, {"error": "無效的回條識別碼"})
            return
        try:
            if accept and db.accept_quote(request_id, data.get("version"), now_iso()):
                db.backup_after_change()
            receipt = db.get_receipt(request_id)
        except db.CheckoutConflict as error:
            json_response(self, 409, {"error": str(error)})
            return
        except Exception:
            logging.exception("讀取詢貨回條失敗")
            json_response(self, 503, {"error": "暫時無法查詢"})
            return
        if receipt is None:
            json_response(self, 404, {"error": "目前查無這次詢貨"})
        else:
            json_response(self, 200, {"receipt": receipt})

    def handle_create_order(self):
        try:
            payload = read_json(self)
            request_id = str(uuid.UUID(str(payload.get("requestId", ""))))
            order = build_order(payload)
            fingerprint = hashlib.sha256(json.dumps(
                payload, sort_keys=True, separators=(",", ":")
            ).encode()).hexdigest()
            order_id, created, payment_url = db.save_order(order, request_id, fingerprint)
        except db.CheckoutConflict as error:
            json_response(self, 409, {"error": str(error)})
            return
        except (ValueError, TypeError, AttributeError):
            json_response(self, 400, {"error": "請核對收件資料與商品，若頁面已開啟多時請重新整理。"})
            return
        except Exception:
            logging.error("無法寫入訂單")
            json_response(self, 503, {"error": "暫時無法確認送單結果，請用原內容重試。"})
            return

        if created:
            if line_pay.is_enabled():
                try:
                    info = line_pay.create_payment(order)["info"]
                    url = info["paymentUrl"]["web"]
                    transaction_id = str(info["transactionId"])
                    if not transaction_id.isdecimal() or urlparse(url).scheme != "https":
                        raise ValueError("無效的金流回應")
                    db.record_payment_request(order_id, transaction_id, url)
                    payment_url = url
                except Exception:
                    logging.warning("付款連結待核對。單號 %s", order_id)
            db.backup_after_change()
            notify_order(order)
        else:
            order = order_public_payload(db.get_order(order_id))
            if order["status"] != "pending_payment":
                payment_url = ""
        json_response(self, 201 if created else 200, {"order": order, "paymentUrl": payment_url})

    def handle_linepay_confirm(self, parsed):
        params = parse_qs(parsed.query)
        order_id = params.get("orderId", [""])[0]
        transaction_id = params.get("transactionId", [""])[0]
        order = db.get_order(order_id)
        if (not line_pay.is_enabled() or not transaction_id or not order
                or order["payment_method"] != "line_pay"
                or order["linepay_transaction_id"] != transaction_id):
            self.serve_message_page("付款待核對", "請保留訂單編號，聯絡客服核對付款。")
            return
        if order["status"] == "paid":
            self.serve_message_page("付款完成", "已收到這筆訂單的款項。")
            return
        if order["status"] != "pending_payment":
            self.serve_message_page("訂單狀態已變更", "請聯絡客服確認。")
            return
        public_order = order_public_payload(order)
        try:
            line_pay.confirm_payment(transaction_id, public_order)
            changed = db.mark_payment_confirmed(order_id, transaction_id, now_iso())
        except Exception:
            logging.warning("付款結果需對帳。單號 %s", order_id)
            self.serve_message_page("付款待核對", "請保留訂單編號，先與客服確認再付款。")
            return
        if changed:
            db.backup_after_change()
            public_order["status"] = "paid"
            notify_order(public_order, "付款完成\n\n")
        elif db.get_order(order_id)["status"] != "paid":
            self.serve_message_page("付款待核對", "請聯絡客服核對訂單狀態。")
            return
        self.serve_message_page("付款完成", "已收到這筆訂單的款項。")

    def handle_line_webhook(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if not verify_line_signature(self.headers, raw):
            json_response(self, 403, {"error": "LINE 簽章驗證失敗"})
            return
        payload = json.loads(raw.decode("utf-8") or "{}")
        for event in payload.get("events", []):
            if event.get("type") == "message" and event.get("message", {}).get("type") == "text":
                text = event["message"].get("text", "")
                if "客服" in text:
                    line_bot.reply_text(event["replyToken"], "客服已收到訊息，我們會盡快回覆。")
                elif "付款" in text:
                    line_bot.reply_text(
                        event["replyToken"],
                        "請先送出詢貨單。我們核對庫存、運費與總金額後會與你聯絡，"
                        "等你確認報價後再付款。客服查詢時請提供詢貨單號。",
                    )
                elif "選購" in text or "下單" in text:
                    if config.LINE_LIFF_ID:
                        line_bot.reply_text(event["replyToken"], f"請點這裡開始選購：\nhttps://liff.line.me/{config.LINE_LIFF_ID}")
                    else:
                        line_bot.reply_text(event["replyToken"], "請點下方選單「選購顏料」開始下單。")
                else:
                    line_bot.reply_text(event["replyToken"], "請點下方選單「選購顏料」開始下單，或輸入「客服」留下問題。")
        json_response(self, 200, {"ok": True})

    def handle_setup_rich_menu(self):
        if not check_token(self, "X-Setup-Token", config.RICH_MENU_SETUP_TOKEN):
            json_response(self, 403, {"error": "管理密碼不正確"})
            return
        try:
            result = line_bot.setup_rich_menu()
            json_response(self, 200, {"ok": True, **result})
        except Exception as error:
            json_response(self, 400, {"error": str(error)})

    def handle_admin_orders(self, parsed):
        if not check_token(self, "X-Admin-Token", config.ADMIN_TOKEN):
            json_response(self, 403, {"error": "管理密碼不正確"})
            return
        try:
            orders = [dict(order_public_payload(order), quoteKey=order["share_key"])
                      for order in db.list_orders()]
            json_response(self, 200, {"orders": orders})
        except Exception as error:
            json_response(self, 400, {"error": str(error)})

    def handle_admin_order_status(self, parsed):
        if not check_token(self, "X-Admin-Token", config.ADMIN_TOKEN):
            json_response(self, 403, {"error": "管理密碼不正確"})
            return
        order_id = parsed.path.removeprefix("/api/admin/orders/").removesuffix("/status")
        allowed_statuses = {"pending_quote", "pending_payment", "paid", "preparing", "shipped", "canceled"}
        try:
            payload = read_json(self)
            status = payload.get("status", "")
            if status not in allowed_statuses:
                raise ValueError("訂單狀態不正確")
            if not db.get_order(order_id):
                json_response(self, 404, {"error": "找不到訂單"})
                return
            db.update_order_status(order_id, status, updated_at=now_iso())
            db.backup_after_change()
            order = db.get_order(order_id)
            json_response(self, 200, {"order": order_public_payload(order)})
        except Exception as error:
            json_response(self, 400, {"error": str(error)})

    def serve_static(self, path):
        clean_path = path.lstrip("/") or "index.html"
        if clean_path not in PUBLIC_FILES and not PHOTO_PATH.fullmatch(clean_path):
            json_response(self, 404, {"error": "找不到檔案"})
            return
        file_path = ROOT / clean_path
        if file_path.resolve() != file_path or not file_path.is_file():
            json_response(self, 404, {"error": "找不到檔案"})
            return
        content = file_path.read_bytes()
        content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def serve_message_page(self, title, message):
        body = f"""<!doctype html>
<html lang="zh-Hant">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<body style="font-family:-apple-system,BlinkMacSystemFont,'Noto Sans TC',sans-serif;padding:28px;line-height:1.7">
<h1>{title}</h1>
<p>{message}</p>
</body>
</html>""".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


SHOP_ORIGIN = "https://pigment.fishshrimpstudio.com"


class RenderEntryHandler(Handler):
    """Keep the original signed LINE webhook while all orders live on the mini."""

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            # LIFF initializes on its registered endpoint before leaving it.
            params = parse_qs(parsed.query)
            if "line/" in self.headers.get("User-Agent", "").lower() or any(
                key.startswith("liff.") or key in {"code", "state"} for key in params
            ):
                self.serve_static("/liff-entry.html")
                return
        if parsed.path == "/api/config":
            json_response(self, 200, {"lineLiffId": config.LINE_LIFF_ID})
            return
        destination = "/admin" if parsed.path in {"/admin", "/admin/", "/admin.html"} else "/"
        self.send_response(302)
        self.send_header("Location", SHOP_ORIGIN + destination)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_POST(self):
        if urlparse(self.path).path == "/line/webhook":
            self.handle_line_webhook()
            return
        json_response(self, 409, {"error": "商店已搬家，請前往 " + SHOP_ORIGIN + " 重新詢貨。"})


def run(port=None):
    if port is None:
        port = int(os.getenv("PORT", "8787"))
    on_legacy_render = os.getenv("RENDER_EXTERNAL_HOSTNAME") == "pigment-line-shop.onrender.com"
    handler = RenderEntryHandler if on_legacy_render else Handler
    if not on_legacy_render:
        db.connect().close()
    host = os.getenv("HOST", "0.0.0.0" if config.APP_ENV == "production" else "127.0.0.1")
    server = ThreadingHTTPServer((host, port), handler)
    print(f"稻花香 LINE 商店後端：http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run()
