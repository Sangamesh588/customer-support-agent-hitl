"""Human-in-the-loop approval operations for pending refunds & cancellations."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional

from src.db import get_connection


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def list_pending_refunds(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute(
        """
        SELECT r.*, o.item_name, o.total_amount, o.status AS order_status, o.order_date
        FROM refund_requests r
        JOIN orders o ON r.order_id = o.order_id
        ORDER BY r.created_at DESC
        """
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_pending_cancellations(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute(
        """
        SELECT c.*, o.item_name, o.total_amount, o.status AS order_status, o.order_date
        FROM cancellation_requests c
        JOIN orders o ON c.order_id = o.order_id
        ORDER BY c.created_at DESC
        """
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_escalations(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute("SELECT * FROM escalations ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_audit_logs(limit: int = 100, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute(
        "SELECT * FROM audit_log ORDER BY log_id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_orders(customer_id: Optional[str] = None, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    if customer_id:
        rows = conn.execute(
            "SELECT * FROM orders WHERE customer_id = ? ORDER BY order_id",
            (customer_id,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM orders ORDER BY order_id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def decide_refund_request(
    request_id: str,
    decision: str,
    reviewer_name: str = "Human Reviewer",
    reviewer_note: str = "",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    decision = decision.upper()
    if decision not in {"APPROVED", "REJECTED"}:
        return {"ok": False, "error": "Decision must be APPROVED or REJECTED."}

    conn = get_connection(db_path)
    cur = conn.cursor()
    row = cur.execute(
        "SELECT * FROM refund_requests WHERE request_id = ?", (request_id,)
    ).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": f"Refund request {request_id} not found."}
    if row["approval_status"] != "PENDING_APPROVAL":
        conn.close()
        return {"ok": False, "error": f"Request {request_id} is already {row['approval_status']}."}

    now = _now_iso()
    cur.execute(
        """
        UPDATE refund_requests
        SET approval_status = ?, reviewer_name = ?, reviewer_note = ?, decided_at = ?
        WHERE request_id = ?
        """,
        (decision, reviewer_name, reviewer_note, now, request_id),
    )
    if decision == "APPROVED":
        cur.execute(
            "UPDATE orders SET status = 'refunded' WHERE order_id = ?",
            (row["order_id"],),
        )
    cur.execute(
        """
        INSERT INTO audit_log (timestamp, actor, tool_name, order_id, customer_id, outcome, details)
        VALUES (?, ?, 'human_refund_decision', ?, ?, ?, ?)
        """,
        (
            now,
            reviewer_name,
            row["order_id"],
            row["customer_id"],
            decision,
            f"{request_id} {decision} by {reviewer_name}. Amount=${row['requested_amount']:.2f}. Note: {reviewer_note}",
        ),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "request_id": request_id, "order_id": row["order_id"], "decision": decision}


def decide_cancellation_request(
    request_id: str,
    decision: str,
    reviewer_name: str = "Human Reviewer",
    reviewer_note: str = "",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    decision = decision.upper()
    if decision not in {"APPROVED", "REJECTED"}:
        return {"ok": False, "error": "Decision must be APPROVED or REJECTED."}

    conn = get_connection(db_path)
    cur = conn.cursor()
    row = cur.execute(
        "SELECT * FROM cancellation_requests WHERE request_id = ?", (request_id,)
    ).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": f"Cancellation request {request_id} not found."}
    if row["approval_status"] != "PENDING_APPROVAL":
        conn.close()
        return {"ok": False, "error": f"Request {request_id} is already {row['approval_status']}."}

    now = _now_iso()
    cur.execute(
        """
        UPDATE cancellation_requests
        SET approval_status = ?, reviewer_name = ?, reviewer_note = ?, decided_at = ?
        WHERE request_id = ?
        """,
        (decision, reviewer_name, reviewer_note, now, request_id),
    )
    if decision == "APPROVED":
        cur.execute(
            "UPDATE orders SET status = 'cancelled' WHERE order_id = ?",
            (row["order_id"],),
        )
    cur.execute(
        """
        INSERT INTO audit_log (timestamp, actor, tool_name, order_id, customer_id, outcome, details)
        VALUES (?, ?, 'human_cancellation_decision', ?, ?, ?, ?)
        """,
        (
            now,
            reviewer_name,
            row["order_id"],
            row["customer_id"],
            decision,
            f"{request_id} {decision} by {reviewer_name}. Note: {reviewer_note}",
        ),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "request_id": request_id, "order_id": row["order_id"], "decision": decision}
