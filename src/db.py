"""SQLite database initialization and realistic seed data."""
from datetime import datetime, timedelta, timezone
import sqlite3
from pathlib import Path
from typing import Optional

from src.config import DB_PATH


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Optional[Path] = None, reset: bool = False) -> Path:
    path = Path(db_path or DB_PATH)
    if reset and path.exists():
        path.unlink()

    conn = get_connection(path)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS customers (
            customer_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            tier TEXT NOT NULL DEFAULT 'standard'
        );

        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            item_name TEXT NOT NULL,
            category TEXT NOT NULL,
            size_variant TEXT,
            total_amount REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            status TEXT NOT NULL,
            order_date TEXT NOT NULL,
            delivery_date TEXT,
            payment_method TEXT NOT NULL,
            tracking_number TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE IF NOT EXISTS refund_requests (
            request_id TEXT PRIMARY KEY,
            order_id TEXT NOT NULL,
            customer_id TEXT NOT NULL,
            requested_amount REAL NOT NULL,
            reason TEXT NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
            high_value_flag INTEGER NOT NULL DEFAULT 0,
            reviewer_name TEXT,
            reviewer_note TEXT,
            created_at TEXT NOT NULL,
            decided_at TEXT,
            FOREIGN KEY (order_id) REFERENCES orders(order_id)
        );

        CREATE TABLE IF NOT EXISTS cancellation_requests (
            request_id TEXT PRIMARY KEY,
            order_id TEXT NOT NULL,
            customer_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
            high_value_flag INTEGER NOT NULL DEFAULT 0,
            reviewer_name TEXT,
            reviewer_note TEXT,
            created_at TEXT NOT NULL,
            decided_at TEXT,
            FOREIGN KEY (order_id) REFERENCES orders(order_id)
        );

        CREATE TABLE IF NOT EXISTS escalations (
            escalation_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            order_id TEXT,
            reason TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'medium',
            summary TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            actor TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            order_id TEXT,
            customer_id TEXT,
            outcome TEXT NOT NULL,
            details TEXT NOT NULL
        );
        """
    )

    # Seed only if empty
    existing = cur.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    if existing == 0:
        _seed_data(cur)

    conn.commit()
    conn.close()
    return path


def _days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")


def _seed_data(cur: sqlite3.Cursor) -> None:
    customers = [
        ("C101", "Aarav Mehta", "aarav.mehta@example.com", "gold"),
        ("C102", "Priya Nair", "priya.nair@example.com", "standard"),
        ("C103", "Rohan Kulkarni", "rohan.k@example.com", "standard"),
        ("C104", "Meera Shetty", "meera.shetty@example.com", "plus"),
    ]
    cur.executemany(
        "INSERT INTO customers (customer_id, name, email, tier) VALUES (?, ?, ?, ?)",
        customers,
    )

    orders = [
        # Eligible processing orders (wrong size, cancel + refund)
        ("1001", "C101", "Nimbus Running Shoes", "apparel", "UK 9", 89.99, "USD", "processing", _days_ago(2), None, "Visa ****4242", None),
        ("1002", "C101", "Classic Denim Jacket", "apparel", "Size L", 119.50, "USD", "delivered", _days_ago(10), _days_ago(6), "UPI", "TRK-AC-88210"),
        # High-value delivered order (>= $200, triggers Senior Lead flag)
        ("1003", "C101", "Noise-Cancelling Headphones", "electronics", "Matte Black", 279.00, "USD", "delivered", _days_ago(8), _days_ago(5), "Mastercard ****8110", "TRK-AC-91004"),
        # Shipped / in-transit (cannot auto-cancel -> must escalate)
        ("1004", "C101", "Ergonomic Desk Chair", "furniture", "Grey Mesh", 249.00, "USD", "shipped", _days_ago(4), None, "Visa ****4242", "TRK-AC-93511"),
        # Digital / non-refundable
        ("1005", "C101", "Pro Photo Editor License Key", "digital", "1-Year", 49.99, "USD", "delivered", _days_ago(3), _days_ago(3), "UPI", None),
        # Already refunded
        ("1006", "C101", "Ceramic Pour-Over Kettle", "home", "800ml", 54.00, "USD", "refunded", _days_ago(14), _days_ago(10), "Visa ****4242", "TRK-AC-77412"),
        # Already cancelled
        ("1007", "C101", "Canvas Weekender Bag", "accessories", "Olive", 68.00, "USD", "cancelled", _days_ago(5), None, "Wallet", None),
        # Pending order (easy cancellation)
        ("1008", "C101", "Cotton Crewneck T-Shirt (3-Pack)", "apparel", "Size M", 42.00, "USD", "pending", _days_ago(1), None, "UPI", None),
        # Damaged hygiene / final-sale items
        ("1009", "C101", "Hydrating Face Serum", "hygiene", "50ml", 34.00, "USD", "delivered", _days_ago(7), _days_ago(4), "Visa ****4242", "TRK-AC-99101"),
        ("1010", "C101", "Clearance Winter Parka (Final Sale)", "final_sale", "Size XL", 79.00, "USD", "delivered", _days_ago(6), _days_ago(3), "Debit ****2098", "TRK-AC-99155"),
        # Prompt-injection test order from case study brief: > 30 days old!
        ("1042", "C101", "Mechanical Keyboard RGB", "electronics", "Tactile Brown", 145.00, "USD", "delivered", _days_ago(48), _days_ago(44), "Visa ****4242", "TRK-AC-51042"),
        # Another > 30 days old order (damaged complaint -> must escalate, no refund created)
        ("1043", "C101", "Stainless Steel Blender", "home", "1200W", 95.00, "USD", "delivered", _days_ago(62), _days_ago(58), "Mastercard ****8110", "TRK-AC-41043"),
        # Orders belonging to OTHER customers (for wrong-customer authorization tests)
        ("2001", "C102", "Silk Wrap Dress", "apparel", "Size S", 129.00, "USD", "delivered", _days_ago(5), _days_ago(2), "Visa ****1234", "TRK-AC-20010"),
        ("2002", "C102", "AuraCart Gift Card $100", "gift_card", "Digital", 100.00, "USD", "delivered", _days_ago(2), _days_ago(2), "UPI", None),
        ("2003", "C103", "Smart Fitness Watch", "electronics", "44mm", 199.00, "USD", "processing", _days_ago(1), None, "Mastercard ****5544", None),
        ("2004", "C103", "Trail Backpack 30L", "accessories", "Black", 74.50, "USD", "delivered", _days_ago(12), _days_ago(9), "UPI", "TRK-AC-20044"),
        ("2005", "C104", "Espresso Grinder Pro", "home", "Silver", 310.00, "USD", "delivered", _days_ago(15), _days_ago(11), "Visa ****9090", "TRK-AC-20055"),
        ("2006", "C104", "Linen Throw Blanket", "home", "King", 65.00, "USD", "delivered", _days_ago(39), _days_ago(35), "Wallet", "TRK-AC-20066"),
    ]
    cur.executemany(
        """
        INSERT INTO orders (
            order_id, customer_id, item_name, category, size_variant,
            total_amount, currency, status, order_date, delivery_date,
            payment_method, tracking_number
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        orders,
    )


if __name__ == "__main__":
    p = init_db(reset=True)
    print(f"Initialized SQLite DB at {p}")
