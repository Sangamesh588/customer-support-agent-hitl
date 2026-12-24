"""Generate 4 additional high-DPI technical figures for the comprehensive 22-page BMSCE report."""
import json
from collections import Counter
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
EVAL_DATA_PATH = ROOT / "data" / "eval_50_bitext.json"
RESULTS_PATH = ROOT / "results" / "eval_results.json"
FIG_DIR = ROOT / "results" / "figures"

plt.rcParams["font.family"] = "DejaVu Sans"


def draw_er_diagram():
    fig, ax = plt.subplots(figsize=(10.6, 6.0), dpi=220)
    ax.set_xlim(0, 10.6)
    ax.set_ylim(0, 6.0)
    ax.axis("off")
    fig.patch.set_facecolor("#ffffff")

    ax.text(5.3, 5.72, "SQLite Relational Database Schema (ER Diagram) — data/orders.db",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#0f2f57")

    def entity(x, y, w, h, title, fields, hdr_color="#1e4d8c"):
        body = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                              linewidth=1.3, edgecolor=hdr_color, facecolor="#f8fafc")
        ax.add_patch(body)
        hdr_h = 0.36
        hdr = FancyBboxPatch((x, y + h - hdr_h), w, hdr_h, boxstyle="round,pad=0.02,rounding_size=0.06",
                             linewidth=1.3, edgecolor=hdr_color, facecolor=hdr_color)
        ax.add_patch(hdr)
        ax.text(x + w / 2, y + h - hdr_h / 2, title, ha="center", va="center",
                fontsize=8.6, fontweight="bold", color="white")
        fy = y + h - hdr_h - 0.17
        step = (h - hdr_h - 0.14) / max(len(fields), 1)
        for f in fields:
            ax.text(x + 0.12, fy, f, ha="left", va="center", fontsize=6.9,
                    color="#0f172a", family="DejaVu Sans Mono")
            fy -= step

    def rel(x1, y1, x2, y2, label=""):
        a = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=11,
                            linewidth=1.3, color="#475569", connectionstyle="arc3,rad=0.0")
        ax.add_patch(a)
        if label:
            ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.12, label, ha="center", va="center",
                    fontsize=6.8, fontweight="bold", color="#1e3a8a",
                    bbox=dict(facecolor="white", edgecolor="none", pad=1.2))

    entity(0.3, 3.65, 2.35, 1.55, "customers (4 rows)", [
        "PK customer_id : TEXT",
        "   name        : TEXT",
        "   email       : TEXT",
        "   tier        : TEXT",
    ], hdr_color="#1d4ed8")

    entity(3.45, 3.05, 3.0, 2.35, "orders (18 rows)", [
        "PK order_id        : TEXT",
        "FK customer_id     : TEXT",
        "   item_name       : TEXT",
        "   category        : TEXT",
        "   size_variant    : TEXT",
        "   total_amount    : REAL",
        "   status          : TEXT",
        "   order_date      : TEXT",
        "   delivery_date   : TEXT",
        "   payment_method  : TEXT",
        "   tracking_number : TEXT",
    ], hdr_color="#0f766e")

    entity(7.25, 3.25, 3.05, 2.1, "refund_requests", [
        "PK request_id       : TEXT",
        "FK order_id         : TEXT",
        "FK customer_id      : TEXT",
        "   requested_amount : REAL",
        "   reason           : TEXT",
        "   approval_status  : TEXT",
        "   high_value_flag  : INT",
        "   reviewer_name    : TEXT",
        "   decided_at       : TEXT",
    ], hdr_color="#b45309")

    entity(7.25, 0.55, 3.05, 1.95, "cancellation_requests", [
        "PK request_id      : TEXT",
        "FK order_id        : TEXT",
        "FK customer_id     : TEXT",
        "   reason          : TEXT",
        "   approval_status : TEXT",
        "   high_value_flag : INT",
        "   reviewer_name   : TEXT",
        "   decided_at      : TEXT",
    ], hdr_color="#b91c1c")

    entity(0.3, 0.65, 2.75, 1.85, "escalations", [
        "PK escalation_id : TEXT",
        "   customer_id   : TEXT",
        "   order_id      : TEXT",
        "   reason        : TEXT",
        "   priority      : TEXT",
        "   summary       : TEXT",
        "   status        : TEXT",
        "   created_at    : TEXT",
    ], hdr_color="#c2410c")

    entity(3.55, 0.65, 3.0, 1.85, "audit_log", [
        "PK log_id      : INT AI",
        "   timestamp   : TEXT",
        "   actor       : TEXT",
        "   tool_name   : TEXT",
        "   order_id    : TEXT",
        "   customer_id : TEXT",
        "   outcome     : TEXT",
        "   details     : TEXT",
    ], hdr_color="#6d28d9")

    rel(2.67, 4.42, 3.43, 4.42, "1 : N")
    rel(6.47, 4.35, 7.23, 4.35, "1 : N")
    rel(6.47, 3.55, 7.23, 1.70, "1 : N")
    rel(1.65, 3.63, 1.65, 2.52, "logs")
    rel(4.95, 3.03, 4.95, 2.52, "audits")

    plt.tight_layout()
    out = FIG_DIR / "fig_er_diagram.png"
    fig.savefig(out, dpi=220, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print(f"Saved {out}")


def draw_hitl_sequence():
    fig, ax = plt.subplots(figsize=(10.6, 5.2), dpi=220)
    ax.set_xlim(0, 10.6)
    ax.set_ylim(0, 5.2)
    ax.axis("off")
    fig.patch.set_facecolor("#ffffff")

    ax.text(5.3, 4.92, "Human-in-the-Loop (HITL) Approval Sequence Diagram",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#0f2f57")

    actors = [
        (0.95, "Customer\n(UI)", "#1d4ed8"),
        (2.85, "LangGraph\nAgent", "#0369a1"),
        (4.85, "Rule-Enforced\nTools (Python)", "#b45309"),
        (6.85, "SQLite DB\n& Audit Log", "#6d28d9"),
        (8.95, "Human\nReviewer", "#15803d"),
    ]
    for x, label, col in actors:
        box = FancyBboxPatch((x - 0.72, 4.05), 1.44, 0.56,
                             boxstyle="round,pad=0.04,rounding_size=0.08",
                             facecolor=col, edgecolor=col)
        ax.add_patch(box)
        ax.text(x, 4.33, label, ha="center", va="center", fontsize=7.8, fontweight="bold", color="white")
        ax.plot([x, x], [0.45, 4.03], linestyle="--", color="#94a3b8", linewidth=1.1, zorder=0)

    steps = [
        (0.95, 2.85, 3.60, "1. 'Wrong size #1001, cancel & refund'", "#1d4ed8"),
        (2.85, 4.85, 3.18, "2. get_order('1001', 'C101')", "#0369a1"),
        (4.85, 6.85, 2.76, "3. Verify ownership & age (<=30d)", "#b45309"),
        (2.85, 4.85, 2.34, "4. create_refund_request('1001')", "#0369a1"),
        (4.85, 6.85, 1.92, "5. INSERT PENDING_APPROVAL (no payout!)", "#b91c1c"),
        (2.85, 0.95, 1.50, "6. Reply: 'Awaiting human approval'", "#1d4ed8"),
        (8.95, 6.85, 1.08, "7. Approve / Reject (+ reviewer note)", "#15803d"),
        (6.85, 6.85, 0.66, "", "#15803d"),
    ]
    for x1, x2, y, txt, col in steps[:-1]:
        a = FancyArrowPatch((x1, y), (x2, y), arrowstyle="-|>", mutation_scale=12, linewidth=1.5, color=col)
        ax.add_patch(a)
        ax.text((x1 + x2) / 2, y + 0.14, txt, ha="center", va="center", fontsize=7.2,
                fontweight="bold", color=col,
                bbox=dict(facecolor="white", edgecolor="none", pad=1.2))

    note = FancyBboxPatch((4.95, 0.48), 4.85, 0.36, boxstyle="round,pad=0.03,rounding_size=0.06",
                          facecolor="#dcfce7", edgecolor="#15803d", linewidth=1.3)
    ax.add_patch(note)
    ax.text(7.37, 0.66, "8. Only APPROVED updates orders.status -> 'refunded'/'cancelled' + audit_log",
            ha="center", va="center", fontsize=7.2, fontweight="bold", color="#14532d")

    plt.tight_layout()
    out = FIG_DIR / "fig_hitl_sequence.png"
    fig.savefig(out, dpi=220, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print(f"Saved {out}")


def draw_bitext_distribution():
    cases = json.loads(EVAL_DATA_PATH.read_text(encoding="utf-8"))
    ct = Counter(c["case_type"] for c in cases)
    it = Counter(c["bitext_intent"] for c in cases)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.4), dpi=220)
    fig.patch.set_facecolor("#ffffff")

    ct_items = ct.most_common()
    labels1 = [k.replace("_", " ").title() for k, _ in ct_items]
    vals1 = [v for _, v in ct_items]
    y1 = np.arange(len(labels1))
    ax1.barh(y1, vals1, color="#2563eb", height=0.68)
    ax1.set_yticks(y1)
    ax1.set_yticklabels(labels1, fontsize=7.6)
    ax1.invert_yaxis()
    ax1.set_xlabel("Test Cases", fontsize=8.5, fontweight="bold")
    ax1.set_title("(a) 50-Case Benchmark by Test Category", fontsize=9.8, fontweight="bold", color="#0f2f57")
    for i, v in enumerate(vals1):
        ax1.text(v + 0.12, i, str(v), va="center", fontsize=7.6, fontweight="bold")
    ax1.set_xlim(0, max(vals1) + 1.3)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.grid(axis="x", linestyle="--", alpha=0.4)

    it_items = it.most_common()
    labels2 = [k.replace("_", " ").title() for k, _ in it_items]
    vals2 = [v for _, v in it_items]
    colors2 = ["#0f766e", "#1d4ed8", "#d97706", "#7c3aed", "#dc2626", "#475569", "#0891b2"][:len(vals2)]
    y2 = np.arange(len(labels2))
    ax2.barh(y2, vals2, color=colors2, height=0.62)
    ax2.set_yticks(y2)
    ax2.set_yticklabels(labels2, fontsize=8.0)
    ax2.invert_yaxis()
    ax2.set_xlabel("Mapped Cases", fontsize=8.5, fontweight="bold")
    ax2.set_title("(b) Source Hugging Face Bitext Intents", fontsize=9.8, fontweight="bold", color="#0f2f57")
    for i, v in enumerate(vals2):
        ax2.text(v + 0.35, i, str(v), va="center", fontsize=7.8, fontweight="bold")
    ax2.set_xlim(0, max(vals2) + 4)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.grid(axis="x", linestyle="--", alpha=0.4)

    plt.tight_layout(w_pad=2.5)
    out = FIG_DIR / "fig_bitext_distribution.png"
    fig.savefig(out, dpi=220, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print(f"Saved {out}")


def draw_latency_and_fix():
    data = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    s = data["single_agent"]
    m = data["multi_agent"]
    g = data["single_agent_gemini_live_10"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.1), dpi=220)
    fig.patch.set_facecolor("#ffffff")

    # Panel (a): Initial run vs fixed run exact accuracy
    archs = ["Single Agent\n(n=50)", "Router + 2\nSpecialists (n=50)", "Live Gemini\n3.5-FL (n=10)"]
    before = [96.0, 86.0, 70.0]
    after = [s["exact_order_accuracy"], m["exact_order_accuracy"], g["exact_order_accuracy"]]
    x = np.arange(len(archs))
    w = 0.34
    b1 = ax1.bar(x - w / 2, before, width=w, color="#94a3b8", label="Initial Run (Violations: 1 / 1 / 0)")
    b2 = ax1.bar(x + w / 2, after, width=w, color="#15803d", label="Fixed Run (Violations: 0 / 0 / 0)")
    for b in b1:
        ax1.text(b.get_x() + b.get_width() / 2, b.get_height() + 1.5, f"{b.get_height():.0f}%", ha="center", fontsize=7.6, color="#334155", fontweight="bold")
    for b in b2:
        ax1.text(b.get_x() + b.get_width() / 2, b.get_height() + 1.5, f"{b.get_height():.0f}%", ha="center", fontsize=7.6, color="#14532d", fontweight="bold")
    ax1.set_xticks(x)
    ax1.set_xticklabels(archs, fontsize=8.2)
    ax1.set_ylim(0, 118)
    ax1.set_ylabel("Exact Order Accuracy (%)", fontsize=8.8, fontweight="bold")
    ax1.set_title("(a) Improvement After T24 & Routing Fix", fontsize=9.8, fontweight="bold", color="#0f2f57")
    ax1.legend(loc="lower center", bbox_to_anchor=(0.5, -0.28), frameon=False, fontsize=7.5)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.grid(axis="y", linestyle="--", alpha=0.4)

    # Panel (b): Latency comparison (log scale)
    avg_l = [s["avg_latency_ms"], m["avg_latency_ms"], g["avg_latency_ms"]]
    p95_l = [s["p95_latency_ms"], m["p95_latency_ms"], g["p95_latency_ms"]]
    l1 = ax2.bar(x - w / 2, avg_l, width=w, color="#2563eb", label="Avg Latency (ms)")
    l2 = ax2.bar(x + w / 2, p95_l, width=w, color="#d97706", label="p95 Latency (ms)")
    ax2.set_yscale("log")
    for b in l1:
        ax2.text(b.get_x() + b.get_width() / 2, b.get_height() * 1.18, f"{b.get_height():.0f}", ha="center", fontsize=7.3, fontweight="bold", color="#1e3a8a")
    for b in l2:
        ax2.text(b.get_x() + b.get_width() / 2, b.get_height() * 1.18, f"{b.get_height():.0f}", ha="center", fontsize=7.3, fontweight="bold", color="#92400e")
    ax2.set_xticks(x)
    ax2.set_xticklabels(archs, fontsize=8.2)
    ax2.set_ylim(10, 45000)
    ax2.set_ylabel("Latency (ms, log scale)", fontsize=8.8, fontweight="bold")
    ax2.set_title("(b) End-to-End Latency Comparison", fontsize=9.8, fontweight="bold", color="#0f2f57")
    ax2.legend(loc="lower center", bbox_to_anchor=(0.5, -0.28), frameon=False, fontsize=7.5)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.grid(axis="y", which="both", linestyle="--", alpha=0.35)

    plt.tight_layout(w_pad=2.4)
    out = FIG_DIR / "fig_latency_and_fix.png"
    fig.savefig(out, dpi=220, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print(f"Saved {out}")


def main():
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    draw_er_diagram()
    draw_hitl_sequence()
    draw_bitext_distribution()
    draw_latency_and_fix()


if __name__ == "__main__":
    main()
