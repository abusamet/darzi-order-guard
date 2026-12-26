<p align="center"><img src="assets/banner.svg" alt="darzi-order-guard" width="100%"></p>

# darzi-order-guard

**Will every Eid order actually be ready on time? Audit the order book before you promise — capacity queue, measurement sanity, fabric and balance, offline.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/abusamet/darzi-order-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/abusamet/darzi-order-guard/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.1.0-blue.svg)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

## Why This Exists

Every tailor shop in Bangladesh knows the Eid problem: order slips pile up,
measurements (naap) live on paper, fabric turns out half a yard short, and the
delivery promise was made by hope instead of arithmetic. Shops stop taking Eid
orders partway through Ramadan precisely because nobody can see, early enough,
whether the queue in hand can actually be stitched by the promised dates.

Existing tailor software is mostly CRUD — customer records and order lists.
`darzi-order-guard` is the missing audit layer: it takes the order book you
already have (a CSV export) and answers, deterministically and offline:

- Which orders **will miss** their promised date at the shop's real daily capacity?
- How many **more pieces** can still be accepted before Eid / a wedding date — or is the book full?
- Which measurements are **missing**, written in **centimetres by mistake**, or implausible — before the fabric is cut?
- Which orders are **short of fabric**, short of advance, duplicated slips, or missing a trial booking?

No prices, capacities or fabric needs are invented: the shop supplies them.

## Key Features

- **Capacity queue simulation** — stage-weighted remaining work (received → cutting → stitching → finishing → trial), earliest-promise-first allocation over working days with configurable closed days (e.g. Friday).
- **Book-full calculator** — `--deadline <Eid date>` reports capacity before the deadline and how many more pieces can honestly be accepted.
- **Measurement sanity** — garment-specific required fields (panjabi, three-piece, blouse, pant, suit, sherwani, abaya and more), missing-field flags, centimetre-vs-inch detection (`chest=102` → ~40.2 inch), implausible-value flags, Bangla digits supported.
- **Fabric check** — flags exact shortage in yards from shop-supplied per-piece needs.
- **Money checks** — balance to collect, advance-below-minimum, overpaid advance.
- **Slip hygiene** — duplicate order IDs, possible duplicate slips (same phone + garment + promise), trial-not-booked for fitted garments, promise-after-event.
- **Customer drafts** — ready-to-send English and Bangla messages for late, ready and measurement-confirmation cases, with masked phone numbers.
- **Agent-ready** — text / JSON / CSV output and a `--strict` exit code for automation and AI agents; see `prompts/`.
- **Zero dependencies** — Python 3.9+ standard library only, runs anywhere, fully offline.

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture" width="100%"></p>

```
orders.csv ──> load_orders ──> simulate_queue (capacity, closed days)
                           └─> measurement / fabric / money / slip flags
                           └─> verdicts + EN/BN drafts ──> text | JSON | CSV
```

## Quick Start

```bash
git clone https://github.com/abusamet/darzi-order-guard.git
cd darzi-order-guard
python -m darzi_order_guard audit examples/orders.csv --today 2026-12-26 --daily-capacity 6 --closed-days fri --min-advance-pct 30 --deadline 2026-12-30
```

Verified output on the bundled fictional example:

```
Darzi order audit — 2026-12-26
Orders 6 | open 5 | work 7.0 pieces at 6/day = 1.17 working days | queue clears 2026-12-27
Balance to collect: Tk 6300 | flagged orders: 3
Verdicts: AT_RISK=2, ON_TRACK=3, READY=1
Deadline 2026-12-30: capacity 30 pieces, can accept 23 more (ACCEPTING)

[AT_RISK] D-102 Fatema Begum (0182***002) three_piece stage=cutting promised=2026-12-27 projected=2026-12-26 balance=Tk 900
    ! MEASUREMENT_MISSING:salwar_length
    ! UNIT_SUSPECT_CM:chest=102 (~40.2 inch)
    ! FABRIC_SHORT:0.5 yards
```

More:

```bash
# Bangla drafts, JSON for an agent, strict exit code for a morning cron
python -m darzi_order_guard audit orders.csv --lang bn
python -m darzi_order_guard audit orders.csv --format json --strict
python -m unittest discover -s tests -v   # 20 tests
```

### Input format

One row per order — see [`examples/orders.csv`](examples/orders.csv):
`order_id, customer, phone, garment, qty, order_date, promised_date, stage, total_taka, advance_taka, fabric_yards, fabric_needed_yards, measurements, trial_date, event_date`
where `measurements` looks like `"length=42;chest=40;sleeve=24;neck=15"` (inches, Bangla digits allowed) and `stage` is one of `received, cutting, stitching, finishing, trial, alteration, ready, delivered, cancelled`.

## Agentic Prompts & Automation

- [`prompts/system_agent.md`](prompts/system_agent.md) — system prompt for a shop assistant agent that must never invent a date, price or measurement.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) — the daily morning audit + honest Eid cutoff workflow.

## Roadmap

- Per-worker (karigar) capacity and skill routing
- Alteration/rework queue with its own capacity pool
- Wedding-party grouped orders with one event deadline
- Optional WhatsApp-ready draft export per customer

## Honest Limitations

- This is an audit tool, not a full tailor ERP: no customer database, invoicing or payments.
- Stage work fractions and measurement ranges are sensible defaults, not tailoring law — adjust them in `core.py` for your shop.
- It cannot judge fabric quality, design complexity beyond stage, or a karigar's speed on a given day; the daily capacity you supply decides the forecast.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Sample data must stay fictional.

## License

MIT — Copyright (c) 2026 Abu Samet Ibna Haque. See [LICENSE](LICENSE).
