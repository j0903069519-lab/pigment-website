import http.client
import json
import io
import sqlite3
import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch

from server import app, config, db, line_pay
from tools.backup_orders import backup_orders


class QuietHandler(app.Handler):
    def log_message(self, *args):
        pass


class ShopTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = self.directory / "orders.db"
        with closing(sqlite3.connect(self.path)) as old:
            old.execute(db.SCHEMA)
        stack.enter_context(patch.multiple(
            config, APP_ENV="production", DATABASE_PATH=str(self.path), ORDER_BACKUP_DIR="",
            ADMIN_TOKEN="fixture-admin", LINE_ADMIN_USER_ID="", LINE_CHANNEL_ACCESS_TOKEN="",
            LINE_PAY_CHANNEL_ID="", LINE_PAY_CHANNEL_SECRET="", LINE_CHANNEL_SECRET="test",
        ))
        stack.enter_context(patch("urllib.request.urlopen", side_effect=AssertionError("外部網路停用")))
        server = stack.enter_context(app.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler))
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        self.port = server.server_port
        self.payload = {
            "requestId": str(uuid.uuid4()), "recipient": "測試人", "phone": "0000000000",
            "address": "測試地址", "items": [{"id": "P001", "qty": 2}],
        }

    def request(self, method, path, body=None, headers=None):
        with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)) as conn:
            conn.request(method, path, body=json.dumps(body) if body else None, headers=headers or {})
            result = conn.getresponse()
            data = result.read()
            if result.getheader("Content-Type", "").startswith("application/json"):
                data = json.loads(data)
            return result.status, data

    def send_order(self):
        return self.request("POST", "/api/orders", self.payload)

    def test_public_files_and_admin_login(self):
        for path in ("/", "/app.js", "/data/pigments.json", "/admin",
                     "/assets/product-photos/P001-hong-10-zhuhong.jpg"):
            self.assertEqual(self.request("GET", path)[0], 200)
        self.assertEqual(self.request("GET", "/README.md")[0], 404)
        self.assertEqual(self.request("GET", "/api/admin/orders")[0], 403)
        self.assertEqual(self.request("GET", "/api/admin/orders", headers={"X-Admin-Token": "fixture-admin"}),
                         (200, {"orders": []}))

    def test_parallel_retry_and_notify_failure(self):
        with patch.object(app.line_bot, "notify_admin", side_effect=OSError) as notify:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: self.send_order(), range(4)))
        self.assertEqual(sorted(status for status, _ in results), [200, 200, 200, 201])
        ids = {result["order"]["id"] for _, result in results}
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(db.list_orders()), 1)
        notify.assert_called_once()
        self.payload["items"][0]["qty"] = 3
        self.assertEqual(self.send_order()[0], 409)

    def test_private_receipt_after_interrupted_checkout(self):
        key = {"requestId": self.payload["requestId"]}
        self.assertEqual(self.request("POST", "/api/receipt", key)[0], 404)
        _, result = self.send_order()
        order = result["order"]
        status, data = self.request("POST", "/api/receipt", key)
        self.assertEqual(status, 200)
        expected = {field: order[field] for field in ("id", "totalQty", "totalPrice", "status", "updatedAt")}
        self.assertEqual(data["receipt"], dict(expected, quote=None, lines=[{"name":"朱紅", "code":"10", "qty":2}]))
        self.assertEqual(self.request("POST", "/api/receipt", {"requestId": order["id"]})[0], 400)
        self.assertEqual(self.request("POST", "/api/receipt", {"requestId": str(uuid.uuid4())})[0], 404)
        db.update_order_status(order["id"], "shipped", app.now_iso())
        self.assertEqual(self.request("POST", "/api/receipt", key)[1]["receipt"]["status"], "shipped")

    def test_quote_revision_confirmation_and_recovery(self):
        _, result = self.send_order()
        order_id = result["order"]["id"]
        url = "/api/admin/orders/" + order_id
        admin = {"X-Admin-Token": "fixture-admin"}
        key = {"requestId": self.payload["requestId"]}
        def receipt():
            return self.request("POST", "/api/receipt", key)[1]["receipt"]

        self.assertEqual(self.request("POST", url + "/quote", {"shipping": 10})[0], 403)
        self.assertEqual(self.request("POST", url + "/quote", {"shipping": -1}, admin)[0], 400)
        self.assertEqual(self.request("POST", url + "/quote", {"shipping": 20}, admin)[0], 200)
        first = receipt()["quote"]["version"]
        self.assertEqual(self.request("POST", url + "/quote", {"shipping": 0, "version": first}, admin)[0], 200)
        self.assertEqual(self.request("POST", url + "/status", {"status":"paid"}, admin)[0], 400)
        shared = self.request("GET", "/api/admin/orders", headers=admin)[1]["orders"][0]["quoteKey"]
        self.assertNotEqual(shared, key["requestId"])
        self.assertEqual(self.request("POST", "/api/receipt", {"requestId":shared})[1]["receipt"], receipt())
        self.assertEqual(self.request("POST", "/api/receipt/accept", dict(key, version=first))[0], 409)
        current = receipt()["quote"]
        self.assertFalse(current["accepted"])
        payload = {"requestId": shared, "version": current["version"]}
        with patch.object(config, "ORDER_BACKUP_DIR", str(self.directory)):
            with ThreadPoolExecutor(max_workers=3) as pool:
                codes = list(pool.map(lambda _: self.request("POST", "/api/receipt/accept", payload)[0], range(3)))
        self.assertEqual(codes, [200, 200, 200])
        self.assertEqual(receipt()["status"], "pending_payment")
        self.assertEqual(receipt()["quote"], dict(current, accepted=True))
        with patch.object(config, "DATABASE_PATH", str(self.directory / "orders-latest.sqlite3")):
            self.assertEqual(db.get_receipt(shared), receipt())
            self.assertTrue(receipt()["quote"]["accepted"])
        self.assertEqual(self.request("POST", url + "/quote", {"shipping":1,"version":current["version"]}, admin)[0], 409)
        self.assertEqual(self.request("POST", url + "/status", {"status":"paid"}, admin)[0], 200)
        self.assertEqual(self.request("POST", "/api/receipt/accept", payload)[1]["receipt"]["status"], "paid")
        self.assertEqual(self.request("POST", url + "/status", {"status":"canceled"}, admin)[0], 200)
        self.assertEqual(self.request("POST", "/api/receipt/accept", payload)[0], 409)
        self.assertEqual(len(db.list_orders()), 1)

    def test_validation_and_manual_payment(self):
        self.payload["phone"] = ""
        self.assertEqual(self.send_order()[0], 400)
        self.payload["phone"] = "0000000000"
        status, result = self.send_order()
        self.assertEqual(status, 201)
        order_id = result["order"]["id"]
        self.assertEqual(result["order"]["paymentMethod"], "manual_quote")
        self.assertEqual(result["order"]["totalPrice"], 240)
        self.assertEqual(result["paymentUrl"], "")
        self.request("GET", f"/linepay/confirm?orderId={order_id}")
        self.assertEqual(db.get_order(order_id)["status"], "pending_quote")

    def test_gateway_confirmation_and_replay(self):
        transaction = "999999999999999991"
        requested = {"info": {"transactionId": int(transaction), "paymentUrl": {"web": "https://example.test/pay"}}}
        with patch.object(line_pay, "is_enabled", return_value=True), patch.object(
            line_pay, "create_payment", return_value=requested
        ) as create:
            _, receipt = self.send_order()
            self.assertEqual(self.send_order()[1]["paymentUrl"], receipt["paymentUrl"])
            create.assert_called_once()
            order_id = receipt["order"]["id"]
            path = f"/linepay/confirm?orderId={order_id}&transactionId={transaction}"
            with patch.object(line_pay, "request_api", side_effect=ValueError):
                self.request("GET", path)
            self.assertEqual(db.get_order(order_id)["status"], "pending_payment")
            info = {"orderId": order_id, "transactionId": int(transaction), "payInfo": [{"amount": 230}]}
            with patch.object(line_pay, "request_api", return_value={"info": info}):
                self.request("GET", path)
            self.assertEqual(db.get_order(order_id)["status"], "pending_payment")
            info["payInfo"][0]["amount"] = 240
            with patch.object(line_pay, "request_api", return_value={"info": info}) as confirm:
                self.request("GET", path)
                self.request("GET", path)
                confirm.assert_called_once()
            self.assertEqual(db.get_order(order_id)["status"], "paid")
            self.assertEqual(self.send_order()[1]["paymentUrl"], "")

    def test_payment_provider_returns_failure_inside_http_success(self):
        with patch.object(line_pay, "is_enabled", return_value=True), patch(
            "urllib.request.urlopen", return_value=io.BytesIO(b'{"returnCode":"1198"}')
        ):
            with self.assertRaises(ValueError):
                line_pay.request_api("POST", "/mock", {"amount": 240})

    def test_gateway_refusal_preserves_order(self):
        with patch.object(line_pay, "is_enabled", return_value=True), patch.object(
            line_pay, "create_payment", side_effect=ValueError
        ):
            status, receipt = self.send_order()
            self.assertEqual(status, 201)
            self.assertEqual(receipt["paymentUrl"], "")
            self.assertEqual(self.send_order()[1]["order"]["id"], receipt["order"]["id"])
            self.assertEqual(len(db.list_orders()), 1)

    def test_backup_restore_and_old_schema(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("""INSERT INTO orders (id, recipient, phone, address, items_json,
                total_qty, total_price, status, payment_method, created_at, updated_at)
                VALUES ('fixture-old','test','000','test','[]',1,120,'shipped','line_pay','t','t')""")
            conn.commit()
        self.send_order()
        destination = self.directory / "copy.db"
        self.assertEqual(backup_orders(self.path, destination), 2)
        self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            backup_orders(self.path, destination)
        with patch.object(config, "DATABASE_PATH", str(destination)):
            self.assertEqual(db.get_order("fixture-old")["status"], "shipped")
            self.assertEqual(self.send_order()[0], 200)
            self.assertEqual(len(db.list_orders()), 2)

    def test_quote_and_status_are_backed_up(self):
        with patch.object(config, "ORDER_BACKUP_DIR", str(self.directory)):
            _, receipt = self.send_order()
            order = receipt["order"]
            self.assertEqual(order["status"], "pending_quote")
            snapshot = self.directory / "orders-latest.sqlite3"
            with closing(sqlite3.connect(snapshot)) as conn:
                self.assertEqual(conn.execute("SELECT total_price FROM orders").fetchone(), (240,))
            code, _ = self.request("POST", "/api/admin/orders/" + order["id"] + "/status",
                                   {"status": "pending_payment"}, {"X-Admin-Token": "fixture-admin"})
            self.assertEqual(code, 200)
            with closing(sqlite3.connect(snapshot)) as conn:
                self.assertEqual(conn.execute("SELECT status FROM orders").fetchone(), ("pending_payment",))

    def test_production_requires_existing_private_db(self):
        for path in ("relative.db", str(self.directory / "absent.db")):
            with patch.object(config, "DATABASE_PATH", path), self.assertRaises(RuntimeError):
                db.connect()
