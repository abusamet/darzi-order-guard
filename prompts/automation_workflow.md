# Automation workflow — daily darzi audit

1. Export the order book to `orders.csv` (columns in `examples/orders.csv`).
2. Every morning run:
   `python -m darzi_order_guard audit orders.csv --daily-capacity <shop capacity> --closed-days fri --deadline <Eid/event date> --strict`
3. Exit code 2 means action today: call `WILL_MISS` / `OVERDUE` customers,
   confirm missing measurements, collect short fabric.
4. Send `READY` drafts (EN or BN with `--lang bn`) with the exact balance.
5. Before accepting a new Eid/wedding order, check `can_accept_more_pieces`
   for that deadline. Zero means stop taking orders for that date — the
   honest cutoff that protects the shop's reputation.
6. Weekly: archive delivered orders out of the CSV so the queue stays true.
