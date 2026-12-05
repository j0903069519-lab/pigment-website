import json
import sqlite3
import logging
import os
import tempfile
import threading
import uuid
from contextlib import closing
from pathlib import Path

from . import config


SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY,
  line_user_id TEXT,
  line_display_name TEXT,
  recipient TEXT NOT NULL,
  phone TEXT NOT NULL,
  address TEXT NOT NULL,
  note TEXT,
  items_json TEXT NOT NULL,
  total_qty INTEGER NOT NULL,
  total_price INTEGER NOT NULL,
  status TEXT NOT NULL,
  payment_method TEXT NOT NULL,
  linepay_transaction_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
"""


def connect():
    db_path = Path(config.DATABASE_PATH)
    if config.APP_ENV == "production":
        project = Path(__file__).resolve().parents[1]
        if not db_path.is_absolute() or db_path.resolve().is_relative_to(project):
            raise RuntimeError("正式訂單需要使用專案目錄外的絕對 DATABASE_PATH")
        if not db_path.is_file():
            raise RuntimeError("找不到既有正式訂單庫，請確認資料磁碟與還原位置")
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    if config.APP_ENV == "production":
        conn = sqlite3.connect(db_path.as_uri() + "?mode=rw", uri=True)
    else:
        conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    if config.APP_ENV == "production":
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='orders'").fetchone():
            conn.close()
            raise RuntimeError("指定檔案不是既有訂單庫，請確認備份與資料位置")
    else:
        conn.execute(SCHEMA)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS checkouts (
            request_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            order_id TEXT NOT NULL UNIQUE,
            payment_url TEXT NOT NULL DEFAULT ''
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS quotes (
            order_id TEXT PRIMARY KEY REFERENCES orders(id),
            shipping INTEGER NOT NULL CHECK(shipping >= 0),
            version TEXT NOT NULL,
            share_key TEXT UNIQUE NOT NULL,
            accepted_at TEXT
        )
    """)
    return conn


_backup_lock = threading.Lock()


def backup_after_change():
    """Save a verified snapshot on a second volume when this host is configured for it."""
    if not config.ORDER_BACKUP_DIR:
        return
    directory = Path(config.ORDER_BACKUP_DIR)
    try:
        with _backup_lock, tempfile.TemporaryDirectory(dir=directory) as tmp:
            snapshot = Path(tmp) / "orders.sqlite3"
            with closing(connect()) as live, closing(sqlite3.connect(snapshot)) as copy:
                live.backup(copy)
                if copy.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise RuntimeError("SQLite 備份檢查失敗")
            snapshot.chmod(0o600)
            os.replace(snapshot, directory / "orders-latest.sqlite3")
    except (OSError, RuntimeError, sqlite3.Error):
        logging.exception("訂單已寫入，第二顆磁碟的備份失敗")


class CheckoutConflict(ValueError):
    pass


def save_order(order, request_id, payload_hash):
    with closing(connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute(
            "SELECT * FROM checkouts WHERE request_id = ?", (request_id,)
        ).fetchone()
        if previous:
            if previous["payload_hash"] != payload_hash:
                raise CheckoutConflict("這次送單的內容已變更，請核對原單。")
            return previous["order_id"], False, previous["payment_url"]
        conn.execute(
            "INSERT INTO checkouts (request_id, payload_hash, order_id) VALUES (?, ?, ?)",
            (request_id, payload_hash, order["id"]),
        )
        conn.execute(
            """
            INSERT INTO orders (
              id, line_user_id, line_display_name, recipient, phone, address,
              note, items_json, total_qty, total_price, status, payment_method,
              linepay_transaction_id, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order["id"],
                order.get("lineUserId"),
                order.get("lineDisplayName"),
                order["recipient"],
                order["phone"],
                order["address"],
                order.get("note", ""),
                json.dumps(order["items"], ensure_ascii=False),
                order["totalQty"],
                order["totalPrice"],
                order["status"],
                order["paymentMethod"],
                order.get("linepayTransactionId"),
                order["createdAt"],
                order["updatedAt"],
            ),
        )

        return order["id"], True, ""


def record_payment_request(order_id, transaction_id, url):
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE orders SET linepay_transaction_id = ? WHERE id = ?", (transaction_id, order_id))
        conn.execute("UPDATE checkouts SET payment_url = ? WHERE order_id = ?", (url, order_id))


def mark_payment_confirmed(order_id, transaction_id, updated_at):
    with closing(connect()) as conn, conn:
        changed = conn.execute(
            """UPDATE orders SET status = 'paid', updated_at = ?
               WHERE id = ? AND linepay_transaction_id = ? AND status = 'pending_payment'""",
            (updated_at, order_id, transaction_id),
        )
        return changed.rowcount == 1


QUOTE_COLUMNS = "q.shipping, q.version, q.accepted_at, q.share_key"
JOIN_QUOTE = " FROM orders o LEFT JOIN quotes q ON q.order_id = o.id "
RECEIPT_KEY = """(q.share_key = ? OR o.id = (
    SELECT order_id FROM checkouts WHERE request_id = ?
))"""


def quote_summary(row):
    if row["shipping"] is None:
        return None
    return {"shipping": row["shipping"], "version": row["version"],
            "accepted": row["accepted_at"] is not None}


def get_receipt(request_id):
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT o.id, o.total_qty AS totalQty, o.total_price AS totalPrice, "
            "o.status, o.updated_at AS updatedAt, o.items_json, " + QUOTE_COLUMNS +
            JOIN_QUOTE + "WHERE " + RECEIPT_KEY, (request_id, request_id)
        ).fetchone()
    if row is None:
        return None
    receipt = {field: row[field] for field in ("id", "totalQty", "totalPrice", "status", "updatedAt")}
    receipt["quote"] = quote_summary(row)
    receipt["lines"] = [{"name": item["product"]["name"], "code": item["product"]["code"],
                         "qty": item["qty"]} for item in json.loads(row["items_json"])]
    return receipt


def issue_quote(order_id, shipping, previous_version, timestamp):
    if type(shipping) is not int or shipping < 0 or shipping > 2147483647:
        raise ValueError("請輸入非負整數運費，免運請填 0。")
    with closing(connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT o.status, o.payment_method, " + QUOTE_COLUMNS +
                           JOIN_QUOTE + "WHERE o.id = ?", (order_id,)).fetchone()
        if (not row or row["status"] != "pending_quote" or row["payment_method"] != "manual_quote"
                or row["version"] != previous_version):
            raise CheckoutConflict("這張單已更新，請重新整理核對。")
        conn.execute("""
            INSERT INTO quotes(order_id, shipping, version, share_key) VALUES (?, ?, ?, ?)
            ON CONFLICT(order_id) DO UPDATE SET shipping=excluded.shipping, version=excluded.version
        """, (order_id, shipping, str(uuid.uuid4()), str(uuid.uuid4())))
        conn.execute("UPDATE orders SET updated_at=? WHERE id=?", (timestamp, order_id))


def accept_quote(key, version, timestamp):
    with closing(connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT o.id, o.status, " + QUOTE_COLUMNS + JOIN_QUOTE +
                           "WHERE " + RECEIPT_KEY, (key, key)).fetchone()
        if not row or row["version"] is None or row["version"] != version or row["status"] == "canceled":
            raise CheckoutConflict("報價已變更或無法確認，請重新查看最新進度。")
        if row["accepted_at"]:
            return False
        if row["status"] != "pending_quote":
            raise CheckoutConflict("訂單狀態已變更，請重新查詢。")
        conn.execute("UPDATE quotes SET accepted_at=? WHERE order_id=?", (timestamp, row["id"]))
        conn.execute("UPDATE orders SET status='pending_payment', updated_at=? WHERE id=?",
                     (timestamp, row["id"]))
        return True


def get_order(order_id):
    with closing(connect()) as conn, conn:
        row = conn.execute("SELECT o.*, " + QUOTE_COLUMNS + JOIN_QUOTE + "WHERE o.id = ?", (order_id,)).fetchone()
    if not row:
        return None
    order = dict(row)
    order["items"] = json.loads(order.pop("items_json"))
    return order


def list_orders(limit=200):
    with closing(connect()) as conn, conn:
        rows = conn.execute(
            "SELECT o.*, " + QUOTE_COLUMNS + JOIN_QUOTE + "ORDER BY o.created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    orders = []
    for row in rows:
        order = dict(row)
        order["items"] = json.loads(order.pop("items_json"))
        orders.append(order)
    return orders


def update_order_status(order_id, status, updated_at=None):
    with closing(connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT o.status, " + QUOTE_COLUMNS + JOIN_QUOTE + "WHERE o.id=?",
                           (order_id,)).fetchone()
        if row and row["version"] and status != row["status"]:
            allowed = {"pending_quote": {"canceled"}, "pending_payment": {"paid", "canceled"},
                       "paid": {"preparing", "canceled"}, "preparing": {"shipped", "canceled"}}
            if status not in allowed.get(row["status"], set()):
                raise CheckoutConflict("請先核對目前進度，再依序處理。")
        conn.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
            (status, updated_at, order_id),
        )
