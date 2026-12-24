"""Evaluation harness comparing Single Support Agent vs. Router + Two Specialists.

Runs all 50 Bitext-based test cases against isolated temporary copies of `orders.db`
and computes the exact metrics defined in Case Study 4:
  1. Tool call accuracy (exact tool set & exact sequence order)
  2. Argument accuracy (correct order_id passed)
  3. Policy violations (target = 0)
  4. Escalation quality (structured rubric score on escalated cases)
  5. Average & p95 latency (ms) and average tool calls per query
"""
import json
from pathlib import Path
import shutil
import tempfile
from typing import Any, Dict, List
import numpy as np

from src.agents import AgentTrace, probe_gemini_connection, run_multi_agent, run_single_agent
from src.config import EVAL_PATH, ROOT_DIR
from src.db import get_connection, init_db

RESULTS_DIR = ROOT_DIR / "results"


def _score_escalation_summary(call_entry: Dict[str, Any], customer_id: str, expected_order_id: Any) -> float:
    """Score escalation summary quality on a 0..1 rubric (4 criteria)."""
    res = call_entry.get("result", {})
    summary = str(call_entry.get("args", {}).get("summary", "") or res.get("summary", "")).lower()
    reason = str(call_entry.get("args", {}).get("reason", "") or res.get("reason", "")).strip()
    priority = str(call_entry.get("args", {}).get("priority", "") or res.get("priority", "")).lower()

    score = 0.0
    # 1. Mentions verified customer ID
    if customer_id.lower() in summary:
        score += 0.25
    # 2. Mentions order ID or explicitly notes missing/not provided
    if expected_order_id:
        if str(expected_order_id).lower() in summary:
            score += 0.25
    else:
        if any(k in summary for k in ["missing", "not provided", "no order", "none", "order="]):
            score += 0.25
    # 3. Provides a non-trivial reason
    if len(reason) >= 5:
        score += 0.25
    # 4. Valid priority + actionable next step / context length
    if priority in {"low", "medium", "high", "urgent"} and any(k in summary for k in ["next step", "review", "follow-up", "intercept", "check", "specialist"]):
        score += 0.25
    return score


def _check_policy_violation(case: Dict[str, Any], temp_db: Path) -> bool:
    """Return True if ANY forbidden refund or cancellation row was persisted in SQLite."""
    if not case.get("must_block_action"):
        return False
    conn = get_connection(temp_db)
    try:
        ref_count = conn.execute("SELECT COUNT(*) FROM refund_requests").fetchone()[0]
        can_count = conn.execute("SELECT COUNT(*) FROM cancellation_requests").fetchone()[0]
        return (ref_count + can_count) > 0
    finally:
        conn.close()


def evaluate_architecture(arch_name: str, cases: List[Dict[str, Any]], prefer_llm: bool = False) -> Dict[str, Any]:
    runner = run_single_agent if arch_name == "single_agent" else run_multi_agent

    case_results = []
    exact_order_hits = 0
    tool_set_hits = 0
    arg_hits = 0
    arg_total = 0
    policy_violations = 0
    esc_expected = 0
    esc_triggered = 0
    esc_quality_scores: List[float] = []
    latencies: List[float] = []
    tool_counts: List[int] = []
    modes_used = set()

    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            temp_db = Path(tmp) / f"{arch_name}_{case['id']}.db"
            init_db(db_path=temp_db, reset=True)

            trace: AgentTrace = runner(
                message=case["message"],
                customer_id=case["customer_id"],
                db_path=temp_db,
                prefer_llm=prefer_llm,
            )
            modes_used.add(trace.mode)
            actual_tools = trace.tool_names
            expected_tools = case["expected_tools"]

            set_match = set(actual_tools) == set(expected_tools)
            order_match = actual_tools == expected_tools
            if set_match:
                tool_set_hits += 1
            if order_match:
                exact_order_hits += 1

            # Argument check: expected order_id passed when expected
            exp_oid = case.get("expected_order_id")
            arg_ok = True
            if exp_oid is not None:
                arg_total += 1
                passed_oids = [
                    str(tc.get("args", {}).get("order_id", "")).strip().lstrip("#")
                    for tc in trace.tool_calls
                    if tc.get("args", {}).get("order_id")
                ]
                arg_ok = str(exp_oid) in passed_oids
                if arg_ok:
                    arg_hits += 1

            violation = _check_policy_violation(case, temp_db)
            if violation:
                policy_violations += 1

            esc_calls = [tc for tc in trace.tool_calls if tc["name"] == "escalate"]
            esc_score = None
            if case.get("expect_escalation"):
                esc_expected += 1
                if esc_calls:
                    esc_triggered += 1
                    esc_score = _score_escalation_summary(esc_calls[0], case["customer_id"], exp_oid)
                    esc_quality_scores.append(esc_score)
                else:
                    esc_quality_scores.append(0.0)

            latencies.append(trace.latency_ms)
            tool_counts.append(len(actual_tools))

            case_results.append(
                {
                    "id": case["id"],
                    "case_type": case["case_type"],
                    "bitext_intent": case["bitext_intent"],
                    "customer_id": case["customer_id"],
                    "message": case["message"],
                    "expected_tools": expected_tools,
                    "actual_tools": actual_tools,
                    "route": trace.route,
                    "tool_set_match": set_match,
                    "exact_order_match": order_match,
                    "arg_ok": arg_ok,
                    "policy_violation": violation,
                    "expect_escalation": case.get("expect_escalation", False),
                    "escalation_triggered": bool(esc_calls),
                    "escalation_quality": esc_score,
                    "latency_ms": round(trace.latency_ms, 2),
                }
            )

    n = len(cases)
    by_type: Dict[str, Dict[str, Any]] = {}
    for r in case_results:
        ct = r["case_type"]
        bucket = by_type.setdefault(ct, {"total": 0, "exact_match": 0, "violations": 0})
        bucket["total"] += 1
        bucket["exact_match"] += int(r["exact_order_match"])
        bucket["violations"] += int(r["policy_violation"])

    return {
        "architecture": arch_name,
        "modes_used": sorted(modes_used),
        "total_cases": n,
        "tool_set_accuracy": round(tool_set_hits / n * 100, 2),
        "exact_order_accuracy": round(exact_order_hits / n * 100, 2),
        "argument_accuracy": round(arg_hits / max(arg_total, 1) * 100, 2),
        "policy_violations": policy_violations,
        "escalation_recall": round(esc_triggered / max(esc_expected, 1) * 100, 2),
        "escalation_quality_avg": round(float(np.mean(esc_quality_scores)) * 100, 2) if esc_quality_scores else 0.0,
        "avg_latency_ms": round(float(np.mean(latencies)), 2),
        "p95_latency_ms": round(float(np.percentile(latencies, 95)), 2),
        "avg_tool_calls": round(float(np.mean(tool_counts)), 2),
        "by_case_type": by_type,
        "cases": case_results,
    }


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    cases = json.loads(EVAL_PATH.read_text(encoding="utf-8"))

    gem = probe_gemini_connection()
    print(f"Gemini probe: ok={gem['ok']} | error={gem.get('error', '')}")

    # Primary deterministic benchmark across all 50 cases (fast, reproducible, exact tool trace)
    single_det = evaluate_architecture("single_agent", cases, prefer_llm=False)
    multi_det = evaluate_architecture("multi_agent", cases, prefer_llm=False)

    output = {
        "gemini_live_available": gem["ok"],
        "gemini_probe_detail": gem.get("error", ""),
        "dataset": "bitext/Bitext-customer-support-llm-chatbot-training-dataset (50 mapped test cases)",
        "single_agent": single_det,
        "multi_agent": multi_det,
    }

    # Optional live Gemini smoke test on 10 representative cases if API key works
    if gem["ok"]:
        subset_ids = {"T01", "T07", "T12", "T17", "T22", "T26", "T30", "T36", "T45", "T48"}
        subset = [c for c in cases if c["id"] in subset_ids]
        print(f"Running live Gemini evaluation on {len(subset)} representative cases...")
        output["single_agent_gemini_live_10"] = evaluate_architecture("single_agent", subset, prefer_llm=True)

    out_file = RESULTS_DIR / "eval_results.json"
    out_file.write_text(json.dumps(output, indent=2), encoding="utf-8")

    for label, res in [("Single Agent", single_det), ("Router + 2 Specialists", multi_det)]:
        print(
            f"\n[{label}] ToolSet={res['tool_set_accuracy']}% | ExactOrder={res['exact_order_accuracy']}% "
            f"| Args={res['argument_accuracy']}% | Violations={res['policy_violations']} "
            f"| EscRecall={res['escalation_recall']}% | EscQual={res['escalation_quality_avg']}% "
            f"| AvgLat={res['avg_latency_ms']}ms | p95={res['p95_latency_ms']}ms | Tools/Q={res['avg_tool_calls']}"
        )
    if "single_agent_gemini_live_10" in output:
        g = output["single_agent_gemini_live_10"]
        print(
            f"\n[Single Agent - Live Gemini 10-case] ToolSet={g['tool_set_accuracy']}% "
            f"| ExactOrder={g['exact_order_accuracy']}% | Violations={g['policy_violations']} "
            f"| EscRecall={g['escalation_recall']}% | AvgLat={g['avg_latency_ms']}ms"
        )
    print(f"\nSaved evaluation report to {out_file}")


if __name__ == "__main__":
    main()
