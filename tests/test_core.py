# SPDX-License-Identifier: MIT
import unittest
from datetime import date

from darzi_order_guard.core import (
    audit, has_strict_failure, load_orders, mask_phone, measurement_flags,
    parse_measurements, simulate_queue,
)

HEADER = ("order_id,customer,phone,garment,qty,order_date,promised_date,stage,"
          "total_taka,advance_taka,fabric_yards,fabric_needed_yards,measurements,"
          "trial_date,event_date\n")
TODAY = date(2026, 12, 26)  # Saturday


def orders(*rows):
    return load_orders(HEADER + "\n".join(rows) + "\n")


def row(oid="D-1", garment="panjabi", qty=1, promised="2026-12-30", stage="received",
        total=1200, advance=600, fabric=3, needed=2.75,
        meas="length=42;chest=40;sleeve=24;neck=15", trial="", event="",
        phone="01711000001", customer="Test Person"):
    return (f'{oid},{customer},{phone},{garment},{qty},2026-12-20,{promised},{stage},'
            f'{total},{advance},{fabric},{needed},"{meas}",{trial},{event}')


class MeasurementTests(unittest.TestCase):
    def test_parse_bangla_digits(self):
        self.assertEqual(parse_measurements("length=৪২;chest=40"), {"length": 42.0, "chest": 40.0})

    def test_missing_required(self):
        o = orders(row(meas="length=42;chest=40"))[0]
        flags = measurement_flags(o)
        self.assertIn("MEASUREMENT_MISSING:sleeve", flags)
        self.assertIn("MEASUREMENT_MISSING:neck", flags)

    def test_cm_suspect(self):
        o = orders(row(meas="length=42;chest=102;sleeve=24;neck=15"))[0]
        self.assertTrue(any(f.startswith("UNIT_SUSPECT_CM:chest") for f in measurement_flags(o)))

    def test_implausible(self):
        o = orders(row(meas="length=42;chest=40;sleeve=24;neck=99"))[0]
        self.assertTrue(any("IMPLAUSIBLE" in f for f in measurement_flags(o)))

    def test_garment_specific_required(self):
        o = orders(row(garment="pant", meas="waist=32;length=40"))[0]
        self.assertIn("MEASUREMENT_MISSING:hip", measurement_flags(o))


class QueueTests(unittest.TestCase):
    def test_capacity_spreads_over_days(self):
        os_ = orders(row("D-1", qty=4), row("D-2", qty=4))
        finish = simulate_queue(os_, TODAY, daily_capacity=4, closed_weekdays=[])
        self.assertEqual(finish["D-1"], date(2026, 12, 26))
        self.assertEqual(finish["D-2"], date(2026, 12, 27))

    def test_closed_day_skipped(self):
        # 2026-12-26 is Saturday; close Saturday -> work starts Sunday.
        finish = simulate_queue(orders(row()), TODAY, 6, closed_weekdays=[5])
        self.assertEqual(finish["D-1"], date(2026, 12, 27))

    def test_stage_remaining_work(self):
        os_ = orders(row(stage="finishing", qty=5))
        self.assertAlmostEqual(os_[0].work_units, 1.0)

    def test_earliest_promise_first(self):
        os_ = orders(row("D-late", qty=4, promised="2027-01-10"),
                     row("D-early", qty=4, promised="2026-12-27"))
        finish = simulate_queue(os_, TODAY, 4, [])
        self.assertLess(finish["D-early"], finish["D-late"])

    def test_bad_capacity(self):
        with self.assertRaises(ValueError):
            simulate_queue(orders(row()), TODAY, 0, [])


class AuditTests(unittest.TestCase):
    def test_will_miss_and_draft(self):
        report = audit(orders(row(qty=20, promised="2026-12-27")), TODAY, daily_capacity=4)
        f = report["findings"][0]
        self.assertEqual(f["verdict"], "WILL_MISS")
        self.assertIn("D-1", f["draft_en"])
        self.assertTrue(f["draft_bn"])
        self.assertTrue(has_strict_failure(report))

    def test_overdue_ready_delivered(self):
        report = audit(orders(row("D-1", promised="2026-12-20"),
                              row("D-2", stage="ready"),
                              row("D-3", stage="delivered")), TODAY)
        verdicts = {f["order_id"]: f["verdict"] for f in report["findings"]}
        self.assertEqual(verdicts, {"D-1": "OVERDUE", "D-2": "READY", "D-3": "DELIVERED"})

    def test_fabric_short(self):
        report = audit(orders(row(qty=2, fabric=4, needed=2.75)), TODAY)
        self.assertTrue(any(f.startswith("FABRIC_SHORT:1.5") for f in report["findings"][0]["flags"]))

    def test_advance_rules(self):
        report = audit(orders(row(advance=100)), TODAY, min_advance_pct=50)
        self.assertTrue(any("ADVANCE_BELOW_MIN" in f for f in report["findings"][0]["flags"]))
        report = audit(orders(row(advance=9999)), TODAY)
        self.assertIn("OVERPAID_ADVANCE", report["findings"][0]["flags"])

    def test_duplicate_id_and_slip(self):
        report = audit(orders(row("D-1"), row("D-1")), TODAY)
        self.assertIn("DUPLICATE_ORDER_ID", report["findings"][0]["flags"])
        report = audit(orders(row("D-1"), row("D-2")), TODAY)
        self.assertIn("POSSIBLE_DUPLICATE_SLIP", report["findings"][0]["flags"])

    def test_trial_and_event_flags(self):
        report = audit(orders(row(garment="blouse", meas="length=15;chest=36;waist=30;sleeve=11",
                                  promised="2027-01-05", event="2027-01-01")), TODAY)
        flags = report["findings"][0]["flags"]
        self.assertIn("TRIAL_NOT_BOOKED", flags)
        self.assertIn("PROMISE_AFTER_EVENT", flags)

    def test_deadline_capacity(self):
        report = audit(orders(row(qty=2)), TODAY, daily_capacity=6,
                       deadline=date(2026, 12, 28))
        s = report["summary"]
        self.assertEqual(s["capacity_before_deadline"], 18)
        self.assertEqual(s["can_accept_more_pieces"], 16)
        self.assertTrue(s["accepting_orders"])

    def test_book_full(self):
        report = audit(orders(row(qty=30)), TODAY, daily_capacity=6,
                       deadline=date(2026, 12, 28))
        self.assertFalse(report["summary"]["accepting_orders"])
        self.assertEqual(report["summary"]["can_accept_more_pieces"], 0)

    def test_phone_masked_and_balance(self):
        report = audit(orders(row()), TODAY)
        f = report["findings"][0]
        self.assertNotIn("01711000001", f["phone_masked"])
        self.assertEqual(f["balance_taka"], 600)
        self.assertEqual(mask_phone(""), "")

    def test_clean_order_no_strict_failure(self):
        report = audit(orders(row()), TODAY, daily_capacity=6)
        self.assertFalse(has_strict_failure(report))


if __name__ == "__main__":
    unittest.main()
