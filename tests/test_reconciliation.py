"""Automated tests for Rider COD Cash Reconciliation."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import pytest

from data_loader import get_project_root, load_collections, load_datasets, load_expected_cod
from reconciliation import reconcile


@pytest.fixture(scope="module")
def actual_result():
    """Load the actual repository CSVs and run reconciliation."""
    expected_df, collections_df, _ = load_datasets()
    return expected_df, collections_df, reconcile(expected_df, collections_df)


def test_relative_csv_files_exist_and_match_originals():
    """Verify data/ CSVs load via relative paths and match untouched root CSVs if present."""
    root = get_project_root()
    for name in ("p2_expected_cod.csv", "p2_collections.csv"):
        data_file = root / "data" / name
        assert data_file.exists()
        orig_file = root / name
        if orig_file.exists():
            orig_hash = hashlib.sha256(orig_file.read_bytes()).hexdigest()
            data_hash = hashlib.sha256(data_file.read_bytes()).hexdigest()
            assert orig_hash == data_hash


def test_overall_totals_and_counts(actual_result):
    """Verify grand totals and matched/mismatched shipment counts."""
    _, _, res = actual_result
    assert res.summary["total_riders"] == 5
    assert res.summary["total_expected"] == pytest.approx(22283.0)
    assert res.summary["total_collected"] == pytest.approx(23186.0)
    assert res.summary["total_difference"] == pytest.approx(-903.0)
    assert res.summary["total_shipments"] == 27
    assert res.summary["matched_shipments"] == 19
    assert res.summary["mismatched_shipments"] == 8
    assert res.summary["cash_collected"] == pytest.approx(11090.0)
    assert res.summary["upi_collected"] == pytest.approx(12096.0)


def test_rider_wise_totals_and_statuses(actual_result):
    """Verify rider-wise expected, collected, difference, counts, and status."""
    _, _, res = actual_result
    by_rider = res.rider_summary.set_index("rider_id")

    expected_table = {
        "R1": (7199.0, 8449.0, -1250.0, 4, 2, "Excess Collected"),
        "R2": (5447.0, 5447.0, 0.0, 6, 0, "Reconciled"),
        "R3": (2695.0, 3046.0, -351.0, 3, 3, "Excess Collected"),
        "R4": (2646.0, 2247.0, 399.0, 3, 3, "Shortfall"),
        "R5": (4296.0, 3997.0, 299.0, 3, 2, "Shortfall"),
    }

    for rider, (exp, col, diff, m_cnt, mm_cnt, status) in expected_table.items():
        row = by_rider.loc[rider]
        assert row["total_expected"] == pytest.approx(exp)
        assert row["total_collected"] == pytest.approx(col)
        assert row["difference"] == pytest.approx(diff)
        assert int(row["matched_shipments"]) == m_cnt
        assert int(row["mismatched_shipments"]) == mm_cnt
        assert row["reconciliation_status"] == status

    # Rider totals must reconcile identically to overall summary
    assert by_rider["total_expected"].sum() == pytest.approx(res.summary["total_expected"])
    assert by_rider["total_collected"].sum() == pytest.approx(res.summary["total_collected"])
    assert by_rider["difference"].sum() == pytest.approx(res.summary["total_difference"])


def test_missing_collections(actual_result):
    """SF3023 (R4) and SF3024 (R5) are missing collections with +₹299 shortfall."""
    _, _, res = actual_result
    ships = res.shipment_report.set_index("shipment_id")

    for sid, rider in [("SF3023", "R4"), ("SF3024", "R5")]:
        row = ships.loc[sid]
        assert row["status"] == "Mismatched"
        assert row["expected_rider_id"] == rider
        assert row["expected_amount"] == pytest.approx(299.0)
        assert row["collected_amount"] == pytest.approx(0.0)
        assert row["difference"] == pytest.approx(299.0)
        assert "Missing collection" in row["mismatch_reason"]


def test_prepaid_zero_expected_shipment(actual_result):
    """SF3100 (R2, expected=0) is treated as Prepaid / ₹0 COD and Matched."""
    _, _, res = actual_result
    row = res.shipment_report.set_index("shipment_id").loc["SF3100"]
    assert row["status"] == "Matched"
    assert row["expected_rider_id"] == "R2"
    assert row["expected_amount"] == pytest.approx(0.0)
    assert row["collected_amount"] == pytest.approx(0.0)
    assert row["difference"] == pytest.approx(0.0)
    assert "Prepaid" in row["expected_payment_mode"]


def test_unlisted_extra_collection(actual_result):
    """SF3999 (R3, ₹650 CASH) is included in R3's collected total and flagged."""
    _, _, res = actual_result
    row = res.shipment_report.set_index("shipment_id").loc["SF3999"]
    assert row["status"] == "Mismatched"
    assert row["expected_rider_id"] == "Unlisted"
    assert row["actual_rider_id"] == "R3"
    assert row["expected_amount"] == pytest.approx(0.0)
    assert row["collected_amount"] == pytest.approx(650.0)
    assert row["difference"] == pytest.approx(-650.0)
    assert row["actual_payment_mode"] == "CASH"
    assert "Unlisted shipment" in row["mismatch_reason"]


def test_duplicate_collections_deduplicated_and_flagged(actual_result):
    """SF3005 (exact dup) and SF3009 (different timestamps) are counted 1x and flagged."""
    _, _, res = actual_result
    ships = res.shipment_report.set_index("shipment_id")

    sf3005 = ships.loc["SF3005"]
    assert sf3005["status"] == "Mismatched"
    assert sf3005["collected_amount"] == pytest.approx(2100.0)
    assert sf3005["difference"] == pytest.approx(0.0)
    assert "exact duplicate" in sf3005["mismatch_reason"].lower()

    sf3009 = ships.loc["SF3009"]
    assert sf3009["status"] == "Mismatched"
    assert sf3009["collected_amount"] == pytest.approx(299.0)
    assert sf3009["difference"] == pytest.approx(0.0)
    assert "multiple timestamps" in sf3009["mismatch_reason"].lower()


def test_partial_collection(actual_result):
    """SF3003 (R4) expected ₹499, collected ₹399 -> ₹100 shortfall."""
    _, _, res = actual_result
    row = res.shipment_report.set_index("shipment_id").loc["SF3003"]
    assert row["status"] == "Mismatched"
    assert row["expected_amount"] == pytest.approx(499.0)
    assert row["collected_amount"] == pytest.approx(399.0)
    assert row["difference"] == pytest.approx(100.0)
    assert "₹100 short" in row["mismatch_reason"]


def test_negative_wrong_rider_entry_excluded(actual_result):
    """SF3007: R4's -₹200 entry is excluded; R3's ₹799 is credited; anomaly flagged."""
    _, _, res = actual_result
    row = res.shipment_report.set_index("shipment_id").loc["SF3007"]
    assert row["status"] == "Mismatched"
    assert row["expected_amount"] == pytest.approx(799.0)
    assert row["collected_amount"] == pytest.approx(799.0)
    assert row["difference"] == pytest.approx(0.0)
    assert "Invalid negative collection" in row["mismatch_reason"]
    assert "R4" in row["mismatch_reason"]

    # Confirm R4's ledger does not deduct -200
    r4_sf3007 = res.rider_shipment_ledger[
        (res.rider_shipment_ledger["rider_id"] == "R4")
        & (res.rider_shipment_ledger["shipment_id"] == "SF3007")
    ].iloc[0]
    assert r4_sf3007["collected_amount"] == pytest.approx(0.0)
    assert r4_sf3007["status"] == "Mismatched"


def test_cross_rider_comma_amount_mismatch(actual_result):
    """SF3022: expected R3 ₹299, collected by R1 as '1,250' CASH -> split attribution."""
    _, _, res = actual_result
    row = res.shipment_report.set_index("shipment_id").loc["SF3022"]
    assert row["status"] == "Mismatched"
    assert row["expected_rider_id"] == "R3"
    assert row["actual_rider_id"] == "R1"
    assert row["expected_amount"] == pytest.approx(299.0)
    assert row["collected_amount"] == pytest.approx(1250.0)
    assert row["difference"] == pytest.approx(-951.0)
    assert "Rider mismatch" in row["mismatch_reason"]
    assert "₹1,250" in row["mismatch_reason"]

    # Rider-level split: R3 gets +299 shortfall, R1 gets -1250 excess
    ledger = res.rider_shipment_ledger.set_index(["rider_id", "shipment_id"])
    r3_row = ledger.loc[("R3", "SF3022")]
    r1_row = ledger.loc[("R1", "SF3022")]
    assert r3_row["expected_amount"] == pytest.approx(299.0)
    assert r3_row["collected_amount"] == pytest.approx(0.0)
    assert r3_row["difference"] == pytest.approx(299.0)
    assert r1_row["expected_amount"] == pytest.approx(0.0)
    assert r1_row["collected_amount"] == pytest.approx(1250.0)
    assert r1_row["difference"] == pytest.approx(-1250.0)


def test_payment_mode_handling(actual_result):
    """Both CASH and UPI count toward COD; expected mode notes unspecified."""
    _, _, res = actual_result
    clean_cod = res.shipment_report[res.shipment_report["shipment_id"] == "SF3001"].iloc[0]
    assert clean_cod["status"] == "Matched"
    assert clean_cod["actual_payment_mode"] == "UPI"
    assert "Cash / UPI" in clean_cod["expected_payment_mode"]


def test_synthetic_duplicate_expected_rows_handled_safely():
    """Ensure engine handles synthetic duplicate expected rows without crashing."""
    exp = pd.DataFrame(
        {
            "shipment_id": ["SX1", "SX1"],
            "rider_id": ["R1", "R1"],
            "expected_amount": [100.0, 200.0],
        }
    )
    col = pd.DataFrame(
        {
            "rider_id": ["R1"],
            "shipment_id": ["SX1"],
            "amount": [300.0],
            "mode": ["CASH"],
            "collected_at": ["2026-12-05 10:00"],
            "raw_amount": ["300"],
        }
    )
    res = reconcile(exp, col)
    assert res.summary["total_expected"] == pytest.approx(300.0)
    assert res.summary["total_collected"] == pytest.approx(300.0)
    assert res.summary["total_difference"] == pytest.approx(0.0)


def test_streamlit_dashboard_renders_without_errors():
    """Verify app.py runs cleanly end-to-end with Streamlit AppTest."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(get_project_root() / "app.py"), default_timeout=15)
    at.run()
    assert not at.exception
    metric_map = {m.label: m.value for m in at.metric}
    assert metric_map["Total Riders"] == "5"
    assert metric_map["Total Expected COD"] == "₹22,283"
    assert metric_map["Total Collected COD"] == "₹23,186"
    assert metric_map["Total Difference"] == "-₹903"
    assert metric_map["Matched Shipments"] == "19"
    assert metric_map["Mismatched Shipments"] == "8"

