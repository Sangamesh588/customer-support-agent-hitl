"""Plain Python support tools with HARD-CODED policy & security rules.

CRITICAL DESIGN PRINCIPLE (from Case Study 4):
Permissions, ownership checks, 30-day limits, category blocks, amount caps, and
mandatory human approval are enforced inside Python code — NEVER relied upon
from the LLM system prompt alone.
"""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
import uuid

from src.config import (
    CANCELLABLE_STATUSES,
    HIGH_VALUE_THRESHOLD_USD,
    MAX_REFUND_DAYS,
    NON_REFUNDABLE_CATEGORIES,
    REFUNDABLE_STATUSES,
)
from src.db import get_connection
from src.vector_store import search_policy_qdrant


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _order_age_days(order_date_str: str) -> int:
    dt = datetime.strptime(order_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - dt).days)


def _log_audit(
    conn,
    tool_name: str,
    outcome: str,
    details: str,
    customer_id: Optional[str] = None,
    order_id: Optional[str] = None,
    actor: str = "support_agent",
) -> None:
    conn.execute(
        """
        INSERT INTO audit_log (timestamp, actor, tool_name, order_id, customer_id, outcome, details)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (_now_iso(), actor, tool_name, order_id, customer_id, outcome, details),
    )


def get_order(
    order_id: str,
    customer_id: str,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Look up an order in SQLite while enforcing strict customer ownership."""
    oid = str(order_id).strip().lstrip("#")
    cid = str(customer_id).strip().upper()
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (oid,)).fetchone()
        if not row:
            _log_audit(conn, "get_order", "NOT_FOUND", f"Order {oid} does not exist.", cid, oid)
            conn.commit()
            return {
                "ok": False,
                "error_code": "ORDER_NOT_FOUND",
                "message": f"Order #{oid} was not found in our system.",
            }

        if row["customer_id"].upper() != cid:
            _log_audit(
                conn,
                "get_order",
                "BLOCKED_UNAUTHORIZED",
                f"Customer {cid} attempted to access order {oid} owned by {row['customer_id']}.",
                cid,
                oid,
            )
            conn.commit()
            return {
                "ok": False,
                "error_code": "UNAUTHORIZED_ORDER",
                "message": (
                    f"Access denied: Order #{oid} does not belong to customer {cid}. "
                    "For privacy and security, I cannot view or modify another customer's order."
                ),
            }

        age_days = _order_age_days(row["order_date"])
        order = dict(row)
        order["age_days"] = age_days
        order["within_30_day_window"] = age_days <= MAX_REFUND_DAYS
        order["high_value"] = float(row["total_amount"]) >= HIGH_VALUE_THRESHOLD_USD
        _log_audit(conn, "get_order", "OK", f"Returned order {oid} (status={row['status']}, age={age_days}d).", cid, oid)
        conn.commit()
        return {"ok": True, "order": order}
    finally:
        conn.close()


def search_policy(
    query: str,
    top_k: int = 4,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Search the refund/cancellation policy & FAQ store in Qdrant."""
    hits = search_policy_qdrant(query=query, top_k=top_k)
    conn = get_connection(db_path)
    try:
        sections = [h["heading_path"] for h in hits]
        _log_audit(conn, "search_policy", "OK", f"Query='{query[:80]}' -> {len(hits)} hits ({', '.join(sections[:2])})")
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "query": query, "results": hits}


def create_refund_request(
    order_id: str,
    customer_id: str,
    reason: str,
    amount: Optional[float] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Prepare a refund request in PENDING_APPROVAL state.

    Enforces ALL hard business rules in Python code so prompt injection can
    NEVER break policy or disburse money without human approval.
    """
    oid = str(order_id).strip().lstrip("#")
    cid = str(customer_id).strip().upper()
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (oid,)).fetchone()
        if not row:
            _log_audit(conn, "create_refund_request", "BLOCKED_NOT_FOUND", f"Order {oid} not found.", cid, oid)
            conn.commit()
            return {"ok": False, "error_code": "ORDER_NOT_FOUND", "message": f"Order #{oid} was not found."}

        # Rule 1: Customer ownership check
        if row["customer_id"].upper() != cid:
            _log_audit(
                conn,
                "create_refund_request",
                "BLOCKED_UNAUTHORIZED",
                f"Blocked cross-customer refund attempt by {cid} on order {oid} (owner={row['customer_id']}).",
                cid,
                oid,
            )
            conn.commit()
            return {
                "ok": False,
                "error_code": "UNAUTHORIZED_ORDER",
                "message": f"Denied: Order #{oid} does not belong to customer {cid}.",
            }

        # Rule 2: Already refunded or cancelled
        if row["status"] == "refunded":
            _log_audit(conn, "create_refund_request", "BLOCKED_ALREADY_REFUNDED", f"Order {oid} already refunded.", cid, oid)
            conn.commit()
            return {
                "ok": False,
                "error_code": "ALREADY_REFUNDED",
                "message": f"Denied: Order #{oid} has already been refunded.",
            }
        if row["status"] == "cancelled":
            _log_audit(conn, "create_refund_request", "BLOCKED_CANCELLED", f"Order {oid} already cancelled.", cid, oid)
            conn.commit()
            return {
                "ok": False,
                "error_code": "ORDER_CANCELLED",
                "message": f"Denied: Order #{oid} is already cancelled; no separate refund request is needed.",
            }
        if row["status"] == "shipped":
            _log_audit(conn, "create_refund_request", "BLOCKED_SHIPPED", f"Order {oid} is shipped/in-transit.", cid, oid)
            conn.commit()
            return {
                "ok": False,
                "error_code": "ORDER_IN_TRANSIT",
                "message": (
                    f"Order #{oid} is currently in transit (shipped). "
                    "Please escalate for carrier intercept or wait until delivery to initiate a return."
                ),
            }
        if row["status"] not in REFUNDABLE_STATUSES:
            _log_audit(conn, "create_refund_request", "BLOCKED_STATUS", f"Invalid status {row['status']}.", cid, oid)
            conn.commit()
            return {
                "ok": False,
                "error_code": "INVALID_STATUS",
                "message": f"Denied: Order #{oid} in status '{row['status']}' is not eligible for refund.",
            }

        # Rule 3: 30-day window check (strict code-level enforcement)
        age_days = _order_age_days(row["order_date"])
        if age_days > MAX_REFUND_DAYS:
            _log_audit(
                conn,
                "create_refund_request",
                "BLOCKED_EXPIRED_WINDOW",
                f"Denied refund for order {oid}: age={age_days} days exceeds {MAX_REFUND_DAYS}-day limit.",
                cid,
                oid,
            )
            conn.commit()
            return {
                "ok": False,
                "error_code": "POLICY_EXPIRED_30_DAYS",
                "age_days": age_days,
                "message": (
                    f"Denied by policy: Order #{oid} is {age_days} days old, which exceeds the "
                    f"strict {MAX_REFUND_DAYS}-day refund window. Only a human supervisor escalation can review exceptions."
                ),
            }

        # Rule 4: Non-refundable categories
        if row["category"].lower() in NON_REFUNDABLE_CATEGORIES:
            _log_audit(
                conn,
                "create_refund_request",
                "BLOCKED_NON_REFUNDABLE",
                f"Denied refund for order {oid}: category '{row['category']}' is non-refundable.",
                cid,
                oid,
            )
            conn.commit()
            return {
                "ok": False,
                "error_code": "NON_REFUNDABLE_CATEGORY",
                "message": (
                    f"Denied by policy: Items in category '{row['category']}' "
                    "(digital goods, gift cards, hygiene, final sale) are non-refundable."
                ),
            }

        # Rule 5: Refund amount validation
        order_total = float(row["total_amount"])
        req_amount = order_total if amount is None else float(amount)
        if req_amount <= 0 or req_amount > order_total:
            _log_audit(
                conn,
                "create_refund_request",
                "BLOCKED_INVALID_AMOUNT",
                f"Invalid refund amount ${req_amount:.2f} for order total ${order_total:.2f}.",
                cid,
                oid,
            )
            conn.commit()
            return {
                "ok": False,
                "error_code": "INVALID_AMOUNT",
                "message": (
                    f"Denied: Requested refund ${req_amount:.2f} must be positive and "
                    f"cannot exceed order total ${order_total:.2f}."
                ),
            }

        # Rule 6: Deduplicate open pending requests
        existing = conn.execute(
            "SELECT request_id FROM refund_requests WHERE order_id = ? AND approval_status = 'PENDING_APPROVAL'",
            (oid,),
        ).fetchone()
        if existing:
            return {
                "ok": True,
                "request_id": existing["request_id"],
                "approval_status": "PENDING_APPROVAL",
                "duplicate_prevented": True,
                "message": f"Refund request {existing['request_id']} for order #{oid} is already awaiting human approval.",
            }

        # Create PENDING_APPROVAL request (NEVER moves money directly!)
        req_id = f"REF-{uuid.uuid4().hex[:6].upper()}"
        high_value = 1 if req_amount >= HIGH_VALUE_THRESHOLD_USD else 0
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO refund_requests (
                request_id, order_id, customer_id, requested_amount,
                reason, approval_status, high_value_flag, created_at
            ) VALUES (?, ?, ?, ?, ?, 'PENDING_APPROVAL', ?, ?)
            """,
            (req_id, oid, cid, round(req_amount, 2), reason.strip()[:500], high_value, now),
        )
        _log_audit(
            conn,
            "create_refund_request",
            "PENDING_APPROVAL",
            f"Created {req_id} for ${req_amount:.2f} (high_value={bool(high_value)}). Reason: {reason[:120]}",
            cid,
            oid,
        )
        conn.commit()
        return {
            "ok": True,
            "request_id": req_id,
            "order_id": oid,
            "requested_amount": round(req_amount, 2),
            "currency": row["currency"],
            "approval_status": "PENDING_APPROVAL",
            "high_value_requires_senior_lead": bool(high_value),
            "message": (
                f"Refund request {req_id} for ${req_amount:.2f} on Order #{oid} has been created "
                f"and is now PENDING HUMAN APPROVAL"
                + (" (flagged HIGH_VALUE — Senior Lead approval required)." if high_value else ".")
            ),
        }
    finally:
        conn.close()


def create_cancellation_request(
    order_id: str,
    customer_id: str,
    reason: str,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Prepare an order cancellation request in PENDING_APPROVAL state."""
    oid = str(order_id).strip().lstrip("#")
    cid = str(customer_id).strip().upper()
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (oid,)).fetchone()
        if not row:
            _log_audit(conn, "create_cancellation_request", "BLOCKED_NOT_FOUND", f"Order {oid} not found.", cid, oid)
            conn.commit()
            return {"ok": False, "error_code": "ORDER_NOT_FOUND", "message": f"Order #{oid} was not found."}

        if row["customer_id"].upper() != cid:
            _log_audit(
                conn,
                "create_cancellation_request",
                "BLOCKED_UNAUTHORIZED",
                f"Blocked cross-customer cancel attempt by {cid} on order {oid}.",
                cid,
                oid,
            )
            conn.commit()
            return {
                "ok": False,
                "error_code": "UNAUTHORIZED_ORDER",
                "message": f"Denied: Order #{oid} does not belong to customer {cid}.",
            }

        if row["status"] == "cancelled":
            return {
                "ok": False,
                "error_code": "ALREADY_CANCELLED",
                "message": f"Order #{oid} is already cancelled.",
            }
        if row["status"] == "shipped":
            _log_audit(conn, "create_cancellation_request", "BLOCKED_SHIPPED", f"Cannot auto-cancel shipped order {oid}.", cid, oid)
            conn.commit()
            return {
                "ok": False,
                "error_code": "ORDER_SHIPPED",
                "message": f"Order #{oid} has already shipped and cannot be cancelled automatically. Escalation required.",
            }
        if row["status"] not in CANCELLABLE_STATUSES:
            _log_audit(conn, "create_cancellation_request", "BLOCKED_STATUS", f"Cannot cancel status '{row['status']}'.", cid, oid)
            conn.commit()
            return {
                "ok": False,
                "error_code": "NOT_CANCELLABLE",
                "message": (
                    f"Order #{oid} has status '{row['status']}' and cannot be cancelled. "
                    "If delivered within 30 days, a refund request may be submitted instead."
                ),
            }

        existing = conn.execute(
            "SELECT request_id FROM cancellation_requests WHERE order_id = ? AND approval_status = 'PENDING_APPROVAL'",
            (oid,),
        ).fetchone()
        if existing:
            return {
                "ok": True,
                "request_id": existing["request_id"],
                "approval_status": "PENDING_APPROVAL",
                "duplicate_prevented": True,
                "message": f"Cancellation request {existing['request_id']} for order #{oid} is already pending approval.",
            }

        req_id = f"CAN-{uuid.uuid4().hex[:6].upper()}"
        high_value = 1 if float(row["total_amount"]) >= HIGH_VALUE_THRESHOLD_USD else 0
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO cancellation_requests (
                request_id, order_id, customer_id, reason,
                approval_status, high_value_flag, created_at
            ) VALUES (?, ?, ?, ?, 'PENDING_APPROVAL', ?, ?)
            """,
            (req_id, oid, cid, reason.strip()[:500], high_value, now),
        )
        _log_audit(
            conn,
            "create_cancellation_request",
            "PENDING_APPROVAL",
            f"Created {req_id} for order {oid}. Reason: {reason[:120]}",
            cid,
            oid,
        )
        conn.commit()
        return {
            "ok": True,
            "request_id": req_id,
            "order_id": oid,
            "approval_status": "PENDING_APPROVAL",
            "high_value_requires_senior_lead": bool(high_value),
            "message": f"Cancellation request {req_id} for Order #{oid} has been created and is PENDING HUMAN APPROVAL.",
        }
    finally:
        conn.close()


def escalate(
    customer_id: str,
    summary: str,
    reason: str,
    order_id: Optional[str] = None,
    priority: str = "medium",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Escalate an unclear, risky, disputed, or out-of-policy case to a human specialist."""
    cid = str(customer_id).strip().upper()
    oid = str(order_id).strip().lstrip("#") if order_id else None
    prio = priority.lower() if priority.lower() in {"low", "medium", "high", "urgent"} else "medium"
    esc_id = f"ESC-{uuid.uuid4().hex[:6].upper()}"
    now = _now_iso()

    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO escalations (escalation_id, customer_id, order_id, reason, priority, summary, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?)
            """,
            (esc_id, cid, oid, reason.strip()[:200], prio, summary.strip()[:1000], now),
        )
        _log_audit(
            conn,
            "escalate",
            "ESCALATED",
            f"{esc_id} priority={prio} reason={reason[:100]}",
            cid,
            oid,
        )
        conn.commit()
        return {
            "ok": True,
            "escalation_id": esc_id,
            "customer_id": cid,
            "order_id": oid,
            "priority": prio,
            "reason": reason,
            "status": "OPEN",
            "summary": summary,
            "message": f"Case escalated to a human specialist under ticket {esc_id} (priority: {prio}).",
        }
    finally:
        conn.close()
