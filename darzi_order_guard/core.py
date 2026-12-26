# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Offline tailor (darzi) order audit: Eid/wedding capacity queue, measurement
sanity, fabric sufficiency, advance/balance and delivery-promise checks.

All rates, capacities and fabric needs are supplied by the shop. This module
never invents a price, a capacity or a measurement.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Sequence

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# Fraction of a piece's stitching work still remaining at each stage.
STAGE_REMAINING = {
    "received": 1.0, "booked": 1.0, "cutting": 0.8, "stitching": 0.5,
    "finishing": 0.2, "trial": 0.1, "alteration": 0.3,
    "ready": 0.0, "delivered": 0.0, "cancelled": 0.0,
}
OPEN_STAGES = {s for s, f in STAGE_REMAINING.items() if f > 0}

# Required measurement fields (inches) per garment family.
REQUIRED = {
    "panjabi": ["length", "chest", "sleeve", "neck"],
    "kurta": ["length", "chest", "sleeve", "neck"],
    "shirt": ["length", "chest", "sleeve", "shoulder"],
    "salwar_kameez": ["length", "chest", "waist", "sleeve", "salwar_length"],
    "three_piece": ["length", "chest", "waist", "sleeve", "salwar_length"],
    "blouse": ["length", "chest", "waist", "sleeve"],
    "pant": ["waist", "length", "hip"],
    "trouser": ["waist", "length", "hip"],
    "suit": ["length", "chest", "waist", "sleeve", "shoulder"],
    "sherwani": ["length", "chest", "waist", "sleeve", "neck"],
    "abaya": ["length", "chest", "sleeve"],
    "borka": ["length", "chest", "sleeve"],
}
DEFAULT_REQUIRED = ["length", "chest"]
TRIAL_GARMENTS = {"blouse", "suit", "sherwani"}

# Plausible adult ranges in inches; outside means re-check before cutting.
RANGES = {
    "length": (10, 62), "chest": (20, 66), "waist": (18, 66),
    "sleeve": (5, 32), "neck": (10, 23), "shoulder": (10, 25),
    "hip": (24, 72), "salwar_length": (24, 50), "armhole": (10, 30),
}
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def normalize_digits(text: str) -> str:
    return (text or "").translate(BANGLA_DIGITS)


def parse_float(text: str, default: float = 0.0) -> float:
    cleaned = normalize_digits(str(text or "")).replace(",", "").strip()
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    try:
        return float(cleaned) if cleaned not in ("", "-", ".") else default
    except ValueError:
        return default


def parse_date(text: str) -> Optional[date]:
    cleaned = normalize_digits(str(text or "")).strip()
    if not cleaned:
        return None
    for fmt_sep in ("-", "/"):
        parts = cleaned.split(fmt_sep)
        if len(parts) == 3:
            try:
                y, m, d = (int(p) for p in parts)
                return date(y, m, d)
            except ValueError:
                return None
    return None


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", normalize_digits(phone or ""))
    if len(digits) < 7:
        return "***" if digits else ""
    return digits[:4] + "***" + digits[-3:]


def parse_measurements(text: str) -> Dict[str, float]:
    """Parse 'length=42; chest=40; sleeve=24' (Bangla digits allowed)."""
    out: Dict[str, float] = {}
    for chunk in re.split(r"[;,]", normalize_digits(text or "")):
        if "=" in chunk:
            key, _, value = chunk.partition("=")
            key = key.strip().lower().replace(" ", "_")
            if key:
                out[key] = parse_float(value)
    return out


@dataclass
class Order:
    order_id: str
    customer: str
    phone: str
    garment: str
    qty: int
    order_date: Optional[date]
    promised_date: Optional[date]
    stage: str
    total_taka: float
    advance_taka: float
    fabric_yards: float
    fabric_needed_yards: float  # per piece, shop-supplied
    measurements: Dict[str, float]
    trial_date: Optional[date]
    event_date: Optional[date]

    @property
    def work_units(self) -> float:
        return self.qty * STAGE_REMAINING.get(self.stage, 1.0)

    @property
    def balance(self) -> float:
        return round(self.total_taka - self.advance_taka, 2)


def load_orders(csv_text: str) -> List[Order]:
    reader = csv.DictReader(io.StringIO(csv_text))
    orders = []
    for row in reader:
        get = lambda k: (row.get(k) or "").strip()
        if not get("order_id"):
            continue
        orders.append(Order(
            order_id=get("order_id"), customer=get("customer"),
            phone=get("phone"), garment=get("garment").lower().replace(" ", "_"),
            qty=max(1, int(parse_float(get("qty"), 1))),
            order_date=parse_date(get("order_date")),
            promised_date=parse_date(get("promised_date")),
            stage=(get("stage").lower() or "received"),
            total_taka=parse_float(get("total_taka")),
            advance_taka=parse_float(get("advance_taka")),
            fabric_yards=parse_float(get("fabric_yards")),
            fabric_needed_yards=parse_float(get("fabric_needed_yards")),
            measurements=parse_measurements(get("measurements")),
            trial_date=parse_date(get("trial_date")),
            event_date=parse_date(get("event_date")),
        ))
    return orders


@dataclass
class Finding:
    order_id: str
    customer: str
    phone_masked: str
    garment: str
    stage: str
    verdict: str
    flags: List[str] = field(default_factory=list)
    projected_finish: Optional[str] = None
    promised_date: Optional[str] = None
    balance_taka: float = 0.0
    work_units: float = 0.0
    draft_en: str = ""
    draft_bn: str = ""


def measurement_flags(order: Order) -> List[str]:
    flags: List[str] = []
    required = REQUIRED.get(order.garment, DEFAULT_REQUIRED)
    for name in required:
        if name not in order.measurements or order.measurements[name] <= 0:
            flags.append(f"MEASUREMENT_MISSING:{name}")
    for name, value in order.measurements.items():
        lo, hi = RANGES.get(name, (1, 80))
        if value <= 0:
            continue
        if value > hi:
            # A chest of 102 is almost certainly centimetres written as inches.
            as_inch = value / 2.54
            if lo <= as_inch <= hi:
                flags.append(f"UNIT_SUSPECT_CM:{name}={value:g} (~{as_inch:.1f} inch)")
            else:
                flags.append(f"MEASUREMENT_IMPLAUSIBLE:{name}={value:g}")
        elif value < lo:
            flags.append(f"MEASUREMENT_IMPLAUSIBLE:{name}={value:g}")
    return flags


def simulate_queue(orders: Sequence[Order], today: date, daily_capacity: float,
                   closed_weekdays: Iterable[int]) -> Dict[str, date]:
    """FIFO by promised date; allocate shop capacity over working days."""
    if daily_capacity <= 0:
        raise ValueError("daily_capacity must be positive")
    closed = set(closed_weekdays)
    queue = sorted(
        [o for o in orders if o.stage in OPEN_STAGES],
        key=lambda o: (o.promised_date or date.max, o.order_date or date.max, o.order_id),
    )
    finish: Dict[str, date] = {}
    day, remaining_today = today, daily_capacity

    def advance(d: date) -> date:
        d += timedelta(days=1)
        while d.weekday() in closed:
            d += timedelta(days=1)
        return d

    while day.weekday() in closed:
        day += timedelta(days=1)
    for order in queue:
        work = order.work_units
        while work > 1e-9:
            take = min(work, remaining_today)
            work -= take
            remaining_today -= take
            if work > 1e-9:
                day = advance(day)
                remaining_today = daily_capacity
        finish[order.order_id] = day
        if remaining_today <= 1e-9:
            day = advance(day)
            remaining_today = daily_capacity
    return finish


def audit(orders: Sequence[Order], today: date, daily_capacity: float = 6.0,
          closed_days: Sequence[str] = (), min_advance_pct: float = 0.0,
          deadline: Optional[date] = None) -> dict:
    closed = [WEEKDAYS[d.strip().lower()[:3]] for d in closed_days if d.strip()]
    finish = simulate_queue(orders, today, daily_capacity, closed)

    seen_ids: Dict[str, int] = {}
    slip_keys: Dict[tuple, List[str]] = {}
    for o in orders:
        seen_ids[o.order_id] = seen_ids.get(o.order_id, 0) + 1
        key = (re.sub(r"\D", "", o.phone)[-11:], o.garment, str(o.promised_date))
        if key[0]:
            slip_keys.setdefault(key, []).append(o.order_id)

    findings: List[Finding] = []
    for o in orders:
        flags = measurement_flags(o) if o.stage not in ("delivered", "cancelled") else []
        if seen_ids[o.order_id] > 1:
            flags.append("DUPLICATE_ORDER_ID")
        key = (re.sub(r"\D", "", o.phone)[-11:], o.garment, str(o.promised_date))
        if len(slip_keys.get(key, [])) > 1 and o.stage in OPEN_STAGES:
            flags.append("POSSIBLE_DUPLICATE_SLIP")
        if o.fabric_needed_yards > 0 and o.fabric_yards < o.fabric_needed_yards * o.qty:
            short = round(o.fabric_needed_yards * o.qty - o.fabric_yards, 2)
            flags.append(f"FABRIC_SHORT:{short:g} yards")
        if o.total_taka > 0 and o.advance_taka > o.total_taka:
            flags.append("OVERPAID_ADVANCE")
        if (min_advance_pct > 0 and o.total_taka > 0 and o.stage in OPEN_STAGES
                and o.advance_taka < o.total_taka * min_advance_pct / 100.0):
            flags.append(f"ADVANCE_BELOW_MIN:{min_advance_pct:g}%")
        if o.garment in TRIAL_GARMENTS and o.stage in OPEN_STAGES and not o.trial_date:
            flags.append("TRIAL_NOT_BOOKED")
        if o.trial_date and o.promised_date and o.trial_date > o.promised_date:
            flags.append("TRIAL_AFTER_PROMISE")
        if o.event_date and o.promised_date and o.promised_date > o.event_date:
            flags.append("PROMISE_AFTER_EVENT")
        if o.stage not in STAGE_REMAINING:
            flags.append(f"UNKNOWN_STAGE:{o.stage}")

        projected = finish.get(o.order_id)
        if o.stage == "delivered":
            verdict = "DELIVERED"
        elif o.stage == "cancelled":
            verdict = "CANCELLED"
        elif o.stage == "ready":
            verdict = "READY"
        elif o.promised_date and o.promised_date < today:
            verdict = "OVERDUE"
        elif projected and o.promised_date and projected > o.promised_date:
            verdict = "WILL_MISS"
        elif projected and o.promised_date and (o.promised_date - projected).days <= 1:
            verdict = "AT_RISK"
        else:
            verdict = "ON_TRACK"

        draft_en = draft_bn = ""
        name = o.customer or "customer"
        if verdict in ("WILL_MISS", "OVERDUE"):
            draft_en = (f"Assalamu alaikum {name}, your {o.garment} (order {o.order_id}) "
                        f"needs a little more time than promised. We will confirm the "
                        f"new delivery time today — sorry for the delay.")
            draft_bn = (f"আসসালামু আলাইকুম {name}, আপনার {o.garment} (অর্ডার {o.order_id}) "
                        f"তৈরি হতে প্রতিশ্রুত সময়ের চেয়ে একটু বেশি সময় লাগবে। "
                        f"আজই নতুন ডেলিভারির সময় জানিয়ে দিচ্ছি — দেরির জন্য দুঃখিত।")
        elif verdict == "READY":
            draft_en = (f"Assalamu alaikum {name}, your {o.garment} (order {o.order_id}) "
                        f"is ready. Balance due: Tk {o.balance:g}. Please collect at your convenience.")
            draft_bn = (f"আসসালামু আলাইকুম {name}, আপনার {o.garment} (অর্ডার {o.order_id}) "
                        f"তৈরি। বাকি আছে {o.balance:g} টাকা। সুবিধামতো এসে নিয়ে যাবেন।")
        elif any(f.startswith("MEASUREMENT_MISSING") for f in flags):
            draft_en = (f"Assalamu alaikum {name}, before cutting order {o.order_id} we "
                        f"need to confirm a measurement. Please visit or reply today.")
            draft_bn = (f"আসসালামু আলাইকুম {name}, {o.order_id} অর্ডারটি কাটার আগে একটি "
                        f"মাপ নিশ্চিত করা দরকার। আজ দোকানে আসুন বা উত্তর দিন।")

        findings.append(Finding(
            order_id=o.order_id, customer=o.customer, phone_masked=mask_phone(o.phone),
            garment=o.garment, stage=o.stage, verdict=verdict, flags=flags,
            projected_finish=projected.isoformat() if projected else None,
            promised_date=o.promised_date.isoformat() if o.promised_date else None,
            balance_taka=o.balance if o.stage != "delivered" else 0.0,
            work_units=round(o.work_units, 2), draft_en=draft_en, draft_bn=draft_bn,
        ))

    open_orders = [o for o in orders if o.stage in OPEN_STAGES]
    total_work = round(sum(o.work_units for o in open_orders), 2)
    summary = {
        "today": today.isoformat(),
        "orders": len(orders),
        "open_orders": len(open_orders),
        "open_work_units": total_work,
        "daily_capacity": daily_capacity,
        "working_days_to_clear": round(total_work / daily_capacity, 2) if daily_capacity else None,
        "queue_clears_on": max(finish.values()).isoformat() if finish else None,
        "balance_to_collect_taka": round(sum(f.balance_taka for f in findings
                                             if f.verdict != "DELIVERED"), 2),
        "verdicts": {v: sum(1 for f in findings if f.verdict == v)
                     for v in sorted({f.verdict for f in findings})},
        "flagged_orders": sum(1 for f in findings if f.flags),
    }
    if deadline:
        # Working days from today to deadline inclusive, minus queued work.
        days, d = 0, today
        while d <= deadline:
            if d.weekday() not in closed:
                days += 1
            d += timedelta(days=1)
        capacity = days * daily_capacity
        summary["deadline"] = deadline.isoformat()
        summary["capacity_before_deadline"] = capacity
        summary["can_accept_more_pieces"] = max(0.0, round(capacity - total_work, 2))
        summary["accepting_orders"] = capacity > total_work
    return {"summary": summary, "findings": [f.__dict__ for f in findings]}


STRICT_VERDICTS = {"WILL_MISS", "OVERDUE"}
STRICT_FLAG_PREFIXES = ("MEASUREMENT_MISSING", "FABRIC_SHORT", "DUPLICATE_ORDER_ID")


def has_strict_failure(report: dict) -> bool:
    for f in report["findings"]:
        if f["verdict"] in STRICT_VERDICTS:
            return True
        if any(flag.startswith(STRICT_FLAG_PREFIXES) for flag in f["flags"]):
            return True
    return False
