"""COD cash reconciliation engine implementing rules from ASSUMPTIONS.md."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd

EXPECTED_MODE_COD = "Cash / UPI (Unspecified)"
EXPECTED_MODE_PREPAID = "Prepaid / ₹0 COD"
EXPECTED_MODE_NONE = "N/A (Not in Expected)"


@dataclass(frozen=True)
class ReconciliationResult:
    """Structured outputs from reconciling expected COD against rider collections."""

    summary: dict[str, float | int]
    rider_summary: pd.DataFrame
    shipment_report: pd.DataFrame
    shipment_mismatches: pd.DataFrame
    rider_shipment_ledger: pd.DataFrame
    collection_audit: pd.DataFrame


def _format_inr(amount: float) -> str:
    """Format a non-negative integer-like rupee amount cleanly for reason strings."""
    if float(amount).is_integer():
        return f"₹{int(amount):,}"
    return f"₹{amount:,.2f}"


def _join_unique(values: Iterable[str]) -> str:
    """Join unique non-empty strings in order of appearance."""
    seen: list[str] = []
    for val in values:
        if val and val not in seen:
            seen.append(val)
    return ", ".join(seen)


def _classify_collection_rows(collections_df: pd.DataFrame) -> pd.DataFrame:
    """Audit raw collection rows for negative/invalid values and duplicate submissions.

    Approved rules (ASSUMPTIONS.md):
    - Negative/NaN amounts are marked invalid and excluded from Total Collected (SF3007).
    - Exact duplicate rows (same rider_id, shipment_id, amount, mode, collected_at)
      are deduplicated to 1x (SF3005).
    - Multiple entries for the same (rider_id, shipment_id, amount, mode) at different
      timestamps are deduplicated to 1x (SF3009).
    """
    audit = collections_df.copy()
    audit["is_invalid_amount"] = audit["amount"].isna() | (audit["amount"] < 0)

    # Identify exact duplicates among valid non-negative rows
    valid_mask = ~audit["is_invalid_amount"]
    audit["is_exact_duplicate"] = False
    audit["is_timestamp_duplicate"] = False

    exact_cols = ["rider_id", "shipment_id", "amount", "mode", "collected_at"]
    if valid_mask.any():
        audit.loc[valid_mask, "is_exact_duplicate"] = audit.loc[valid_mask].duplicated(
            subset=exact_cols, keep="first"
        )

        # After removing exact duplicates, check for same rider/shipment/amount/mode at different times
        non_exact_valid = valid_mask & (~audit["is_exact_duplicate"])
        ts_cols = ["rider_id", "shipment_id", "amount", "mode"]
        audit.loc[non_exact_valid, "is_timestamp_duplicate"] = audit.loc[
            non_exact_valid
        ].duplicated(subset=ts_cols, keep="first")

    audit["is_counted"] = (
        valid_mask & (~audit["is_exact_duplicate"]) & (~audit["is_timestamp_duplicate"])
    )
    audit["counted_amount"] = np.where(audit["is_counted"], audit["amount"], 0.0)

    def _row_note(row: pd.Series) -> str:
        if pd.isna(row["amount"]):
            return f"Invalid/unparseable amount ({row['raw_amount']})"
        if row["is_invalid_amount"]:
            return (
                f"Excluded negative collection ({_format_inr(abs(row['amount']))} "
                f"negative: -{_format_inr(abs(row['amount'])).lstrip('₹')})"
            )
        if row["is_exact_duplicate"]:
            return "Exact duplicate row ignored (deduplicated)"
        if row["is_timestamp_duplicate"]:
            return f"Duplicate entry at different timestamp ({row['collected_at']}) ignored"
        return "Counted"

    audit["audit_status"] = audit.apply(_row_note, axis=1)
    return audit


def _build_shipment_report(
    expected_df: pd.DataFrame, audit_df: pd.DataFrame
) -> pd.DataFrame:
    """Produce one authoritative reconciliation row per unique shipment_id."""
    all_shipments = sorted(
        set(expected_df["shipment_id"].dropna()) | set(audit_df["shipment_id"].dropna())
    )
    exp_grouped = {
        sid: grp for sid, grp in expected_df.groupby("shipment_id", sort=False)
    }

    rows: list[dict[str, object]] = []
    for sid in all_shipments:
        exp_rows = exp_grouped.get(sid)
        in_exp = exp_rows is not None and not exp_rows.empty
        exp_rider = (
            _join_unique(exp_rows["rider_id"].dropna().astype(str)) if in_exp else None
        )
        exp_amt = float(exp_rows["expected_amount"].sum()) if in_exp else 0.0

        col_rows = audit_df[audit_df["shipment_id"] == sid]
        counted_rows = col_rows[col_rows["is_counted"]]
        invalid_rows = col_rows[col_rows["is_invalid_amount"]]
        exact_dup_rows = col_rows[col_rows["is_exact_duplicate"]]
        ts_dup_rows = col_rows[col_rows["is_timestamp_duplicate"]]

        collected_amt = float(counted_rows["counted_amount"].sum()) if not counted_rows.empty else 0.0
        difference = exp_amt - collected_amt

        actual_riders = _join_unique(col_rows["rider_id"].dropna().astype(str))
        counted_riders = _join_unique(counted_rows["rider_id"].dropna().astype(str))
        actual_modes = _join_unique(col_rows["mode"].dropna().astype(str))
        if not actual_modes:
            actual_modes = "None"

        if not in_exp:
            expected_mode = EXPECTED_MODE_NONE
        elif exp_amt == 0:
            expected_mode = EXPECTED_MODE_PREPAID
        else:
            expected_mode = EXPECTED_MODE_COD

        reasons: list[str] = []
        categories: list[str] = []

        # Case 1: Unlisted collection (not in expected COD)
        if not in_exp:
            categories.append("Unlisted Shipment")
            reasons.append(
                f"Unlisted shipment (No expected COD record; {_format_inr(collected_amt)} collected by {counted_riders or actual_riders} via {actual_modes})"
            )
        # Case 2: Zero-expected / Prepaid shipment
        elif exp_amt == 0 and col_rows.empty:
            categories.append("Prepaid / ₹0 COD")
        elif exp_amt == 0 and not col_rows.empty:
            categories.append("Prepaid Collected")
            reasons.append(
                f"Prepaid/₹0 shipment has unexpected collection of {_format_inr(collected_amt)} by {actual_riders}"
            )
        # Case 3: Expected > 0, no collection records at all
        elif col_rows.empty:
            categories.append("Missing Collection")
            reasons.append(
                f"Missing collection (Uncollected COD: expected {_format_inr(exp_amt)} from {exp_rider}, no collection record found)"
            )
        else:
            # Check wrong-rider entries
            wrong_counted = counted_rows[counted_rows["rider_id"] != exp_rider]
            if not wrong_counted.empty:
                wrong_names = _join_unique(wrong_counted["rider_id"].astype(str))
                expected_rider_has_collection = not counted_rows[
                    counted_rows["rider_id"] == exp_rider
                ].empty
                categories.append("Rider Mismatch")
                if not expected_rider_has_collection:
                    reasons.append(
                        f"Rider mismatch (expected {exp_rider}, collected by {wrong_names})"
                    )
                else:
                    reasons.append(
                        f"Additional collection by wrong rider {wrong_names} alongside {exp_rider}"
                    )

            # Check invalid negative entries (e.g. SF3007)
            if not invalid_rows.empty:
                categories.append("Invalid Negative Entry")
                inv_parts = []
                for _, inv in invalid_rows.iterrows():
                    amt_val = inv["amount"]
                    amt_str = (
                        f"-{_format_inr(abs(amt_val))}"
                        if pd.notna(amt_val)
                        else str(inv["raw_amount"])
                    )
                    inv_parts.append(f"{amt_str} by {inv['rider_id']} ({inv['mode']})")
                valid_note = ""
                if not counted_rows.empty:
                    valid_note = f" alongside valid {_format_inr(collected_amt)} collection by {counted_riders}"
                reasons.append(
                    f"Invalid negative collection ({'; '.join(inv_parts)}) excluded{valid_note}"
                )

            # Check duplicate entries (exact and different timestamps)
            if not exact_dup_rows.empty:
                categories.append("Duplicate Collection")
                reasons.append(
                    f"Duplicate collection entry ({len(exact_dup_rows)} exact duplicate row(s) ignored; counted once as {_format_inr(collected_amt)})"
                )
            if not ts_dup_rows.empty:
                categories.append("Duplicate Collection")
                all_times = _join_unique(col_rows["collected_at"].dropna().astype(str))
                reasons.append(
                    f"Duplicate collection entry across multiple timestamps ({all_times}); deduplicated to {_format_inr(collected_amt)}"
                )

            # Check amount mismatch (shortfall or excess)
            if abs(difference) > 1e-9:
                if difference > 0:
                    categories.append("Short / Partial Collection")
                    reasons.append(
                        f"Short / Partial collection (expected {_format_inr(exp_amt)}, collected {_format_inr(collected_amt)}, {_format_inr(difference)} short)"
                    )
                else:
                    categories.append("Excess Collection")
                    reasons.append(
                        f"Amount mismatch / Excess collection (expected {_format_inr(exp_amt)}, collected {_format_inr(collected_amt)}, {_format_inr(abs(difference))} excess)"
                    )

        is_matched = len(reasons) == 0
        if is_matched:
            status = "Matched"
            mismatch_category = categories[0] if categories else "Matched"
            mismatch_reason = (
                "Prepaid / ₹0 COD (No collection required)"
                if exp_amt == 0 and in_exp
                else "Exact match"
            )
        else:
            status = "Mismatched"
            mismatch_category = " & ".join(dict.fromkeys(categories))
            mismatch_reason = "; ".join(reasons)

        if in_exp and actual_riders and actual_riders != exp_rider:
            display_rider = f"{exp_rider} (Col: {actual_riders})"
        elif in_exp:
            display_rider = exp_rider
        else:
            display_rider = actual_riders

        rows.append(
            {
                "shipment_id": sid,
                "rider_id": display_rider,
                "expected_rider_id": exp_rider if in_exp else "Unlisted",
                "actual_rider_id": actual_riders if actual_riders else "None",
                "expected_amount": exp_amt,
                "collected_amount": collected_amt,
                "difference": difference,
                "expected_payment_mode": expected_mode,
                "actual_payment_mode": actual_modes,
                "status": status,
                "mismatch_category": mismatch_category,
                "mismatch_reason": mismatch_reason,
                "cash_collected": float(
                    counted_rows.loc[counted_rows["mode"] == "CASH", "counted_amount"].sum()
                ),
                "upi_collected": float(
                    counted_rows.loc[counted_rows["mode"] == "UPI", "counted_amount"].sum()
                ),
            }
        )

    return pd.DataFrame(rows)


def _build_rider_shipment_ledger(
    expected_df: pd.DataFrame,
    audit_df: pd.DataFrame,
    shipment_report: pd.DataFrame,
) -> pd.DataFrame:
    """Build per-rider shipment accountability rows so rider totals and details match 100%."""
    ship_lookup = shipment_report.set_index("shipment_id")
    all_riders = sorted(
        set(expected_df["rider_id"].dropna().astype(str))
        | set(audit_df["rider_id"].dropna().astype(str))
    )

    ledger_rows: list[dict[str, object]] = []
    for rider in all_riders:
        rider_exp = expected_df[expected_df["rider_id"] == rider]
        rider_col = audit_df[audit_df["rider_id"] == rider]
        rider_sids = sorted(
            set(rider_exp["shipment_id"].dropna().astype(str))
            | set(rider_col["shipment_id"].dropna().astype(str))
        )

        for sid in rider_sids:
            exp_rows = rider_exp[rider_exp["shipment_id"] == sid]
            col_rows = rider_col[rider_col["shipment_id"] == sid]
            counted_rows = col_rows[col_rows["is_counted"]]
            ship_info = ship_lookup.loc[sid]

            exp_amt = float(exp_rows["expected_amount"].sum()) if not exp_rows.empty else 0.0
            col_amt = float(counted_rows["counted_amount"].sum()) if not counted_rows.empty else 0.0
            diff = exp_amt - col_amt

            # Determine rider-specific perspective & reason
            if exp_rows.empty and not counted_rows.empty:
                # Either unlisted (SF3999) or collected someone else's shipment (SF3022 for R1)
                if ship_info["expected_rider_id"] == "Unlisted":
                    rider_reason = str(ship_info["mismatch_reason"])
                    rider_status = "Mismatched"
                else:
                    rider_reason = (
                        f"Collected {_format_inr(col_amt)} ({_join_unique(counted_rows['mode'].astype(str))}) "
                        f"for shipment assigned to {ship_info['expected_rider_id']} "
                        f"(expected {_format_inr(float(ship_info['expected_amount']))})"
                    )
                    rider_status = "Mismatched"
            elif exp_rows.empty and counted_rows.empty:
                # Only invalid/excluded collection row(s) under this rider (e.g. SF3007 for R4)
                rider_reason = str(ship_info["mismatch_reason"])
                rider_status = "Mismatched"
            else:
                rider_status = str(ship_info["status"])
                rider_reason = str(ship_info["mismatch_reason"])

            actual_modes = _join_unique(col_rows["mode"].dropna().astype(str)) or "None"
            ledger_rows.append(
                {
                    "rider_id": rider,
                    "shipment_id": sid,
                    "expected_amount": exp_amt,
                    "collected_amount": col_amt,
                    "difference": diff,
                    "expected_payment_mode": str(ship_info["expected_payment_mode"]),
                    "actual_payment_mode": actual_modes,
                    "cash_collected": float(
                        counted_rows.loc[counted_rows["mode"] == "CASH", "counted_amount"].sum()
                    ),
                    "upi_collected": float(
                        counted_rows.loc[counted_rows["mode"] == "UPI", "counted_amount"].sum()
                    ),
                    "status": rider_status,
                    "mismatch_category": str(ship_info["mismatch_category"]),
                    "mismatch_reason": rider_reason,
                }
            )

    return pd.DataFrame(ledger_rows)


def _build_rider_summary(ledger_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate the rider-shipment ledger into rider-wise reconciliation metrics."""
    rows: list[dict[str, object]] = []
    for rider, grp in ledger_df.groupby("rider_id", sort=True):
        total_exp = float(grp["expected_amount"].sum())
        total_col = float(grp["collected_amount"].sum())
        diff = total_exp - total_col
        matched_cnt = int((grp["status"] == "Matched").sum())
        mismatched_cnt = int((grp["status"] == "Mismatched").sum())
        cash_col = float(grp["cash_collected"].sum())
        upi_col = float(grp["upi_collected"].sum())

        if abs(diff) < 1e-9 and mismatched_cnt == 0:
            recon_status = "Reconciled"
        elif abs(diff) < 1e-9 and mismatched_cnt > 0:
            recon_status = "Matched (With Anomalies)"
        elif diff > 0:
            recon_status = "Shortfall"
        else:
            recon_status = "Excess Collected"

        rows.append(
            {
                "rider_id": rider,
                "total_expected": total_exp,
                "total_collected": total_col,
                "difference": diff,
                "cash_collected": cash_col,
                "upi_collected": upi_col,
                "matched_shipments": matched_cnt,
                "mismatched_shipments": mismatched_cnt,
                "reconciliation_status": recon_status,
            }
        )

    return pd.DataFrame(rows)


def reconcile(
    expected_df: pd.DataFrame, collections_df: pd.DataFrame
) -> ReconciliationResult:
    """Run full COD cash reconciliation using the approved ASSUMPTIONS.md rules."""
    audit_df = _classify_collection_rows(collections_df)
    shipment_report = _build_shipment_report(expected_df, audit_df)
    shipment_mismatches = shipment_report[
        shipment_report["status"] == "Mismatched"
    ].reset_index(drop=True)
    rider_ledger = _build_rider_shipment_ledger(expected_df, audit_df, shipment_report)
    rider_summary = _build_rider_summary(rider_ledger)

    total_expected = float(rider_summary["total_expected"].sum())
    total_collected = float(rider_summary["total_collected"].sum())
    total_difference = total_expected - total_collected

    summary: dict[str, float | int] = {
        "total_riders": int(len(rider_summary)),
        "total_expected": total_expected,
        "total_collected": total_collected,
        "total_difference": total_difference,
        "total_shipments": int(len(shipment_report)),
        "matched_shipments": int((shipment_report["status"] == "Matched").sum()),
        "mismatched_shipments": int((shipment_report["status"] == "Mismatched").sum()),
        "cash_collected": float(rider_summary["cash_collected"].sum()),
        "upi_collected": float(rider_summary["upi_collected"].sum()),
    }

    return ReconciliationResult(
        summary=summary,
        rider_summary=rider_summary,
        shipment_report=shipment_report,
        shipment_mismatches=shipment_mismatches,
        rider_shipment_ledger=rider_ledger,
        collection_audit=audit_df,
    )
