# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Command line interface for darzi-order-guard."""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import date

from .core import audit, has_strict_failure, load_orders, parse_date


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="darzi-order-guard",
        description="Audit tailor orders: Eid capacity queue, measurements, fabric, balance.")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("audit", help="audit an orders CSV")
    a.add_argument("csv_file", help="path to orders CSV (see examples/orders.csv)")
    a.add_argument("--today", help="audit date YYYY-MM-DD (default: today)")
    a.add_argument("--daily-capacity", type=float, default=6.0,
                   help="pieces the shop can finish per working day (shop-supplied)")
    a.add_argument("--closed-days", default="",
                   help="comma list, e.g. fri or fri,sat")
    a.add_argument("--min-advance-pct", type=float, default=0.0,
                   help="flag open orders whose advance is below this percent")
    a.add_argument("--deadline", help="event deadline YYYY-MM-DD; reports how many "
                                      "more pieces can still be accepted")
    a.add_argument("--format", choices=["text", "json", "csv"], default="text")
    a.add_argument("--lang", choices=["en", "bn"], default="en")
    a.add_argument("--strict", action="store_true",
                   help="exit 2 if any order will miss, is overdue, lacks a "
                        "measurement, is short of fabric, or duplicates an id")
    return p


def render_text(report: dict, lang: str) -> str:
    s = report["summary"]
    lines = [
        f"Darzi order audit — {s['today']}",
        f"Orders {s['orders']} | open {s['open_orders']} | work {s['open_work_units']} pieces "
        f"at {s['daily_capacity']:g}/day = {s['working_days_to_clear']} working days"
        + (f" | queue clears {s['queue_clears_on']}" if s["queue_clears_on"] else ""),
        f"Balance to collect: Tk {s['balance_to_collect_taka']:g} | flagged orders: {s['flagged_orders']}",
        "Verdicts: " + ", ".join(f"{k}={v}" for k, v in s["verdicts"].items()),
    ]
    if "deadline" in s:
        lines.append(
            f"Deadline {s['deadline']}: capacity {s['capacity_before_deadline']:g} pieces, "
            f"can accept {s['can_accept_more_pieces']:g} more "
            f"({'ACCEPTING' if s['accepting_orders'] else 'BOOK FULL — stop taking orders'})")
    lines.append("")
    for f in report["findings"]:
        lines.append(
            f"[{f['verdict']}] {f['order_id']} {f['customer']} ({f['phone_masked']}) "
            f"{f['garment']} stage={f['stage']} promised={f['promised_date']} "
            f"projected={f['projected_finish']} balance=Tk {f['balance_taka']:g}")
        for flag in f["flags"]:
            lines.append(f"    ! {flag}")
        draft = f["draft_bn"] if lang == "bn" else f["draft_en"]
        if draft:
            lines.append(f"    draft: {draft}")
    return "\n".join(lines)


def render_csv(report: dict) -> str:
    buf = io.StringIO()
    fields = ["order_id", "customer", "phone_masked", "garment", "stage", "verdict",
              "promised_date", "projected_finish", "balance_taka", "work_units", "flags"]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for f in report["findings"]:
        row = {k: f[k] for k in fields}
        row["flags"] = ";".join(f["flags"])
        writer.writerow(row)
    return buf.getvalue()


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    with open(args.csv_file, encoding="utf-8-sig") as fh:
        orders = load_orders(fh.read())
    today = parse_date(args.today) if args.today else date.today()
    if today is None:
        print("error: --today must be YYYY-MM-DD", file=sys.stderr)
        return 1
    deadline = parse_date(args.deadline) if args.deadline else None
    if args.deadline and deadline is None:
        print("error: --deadline must be YYYY-MM-DD", file=sys.stderr)
        return 1
    try:
        report = audit(orders, today, daily_capacity=args.daily_capacity,
                       closed_days=args.closed_days.split(",") if args.closed_days else (),
                       min_advance_pct=args.min_advance_pct, deadline=deadline)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.format == "csv":
        print(render_csv(report), end="")
    else:
        print(render_text(report, args.lang))
    if args.strict and has_strict_failure(report):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
