"""Streamlit dashboard for Rider COD Cash Reconciliation."""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from data_loader import load_collections, load_datasets, load_expected_cod
from reconciliation import ReconciliationResult, reconcile

st.set_page_config(
    page_title="Rider COD Cash Reconciliation",
    page_icon="📦",
    layout="wide",
)


def format_inr(value: float) -> str:
    """Format numeric values as Indian Rupees (₹), preserving negative sign."""
    if pd.isna(value):
        return "—"
    sign = "-" if value < 0 else ""
    abs_val = abs(float(value))
    if abs_val.is_integer():
        return f"{sign}₹{int(abs_val):,}"
    return f"{sign}₹{abs_val:,.2f}"


def _status_badge_style(val: str) -> str:
    """Return CSS style string for color-coded reconciliation/shipment statuses."""
    styles = {
        "Reconciled": "background-color: #dcfce7; color: #166534; font-weight: 600;",
        "Matched": "background-color: #dcfce7; color: #166534; font-weight: 600;",
        "Matched (With Anomalies)": "background-color: #fef9c3; color: #854d0e; font-weight: 600;",
        "Excess Collected": "background-color: #dbeafe; color: #1e40af; font-weight: 600;",
        "Shortfall": "background-color: #fee2e2; color: #991b1b; font-weight: 600;",
        "Mismatched": "background-color: #fee2e2; color: #991b1b; font-weight: 600;",
    }
    return styles.get(str(val), "")


def _render_rider_chart(rider_df: pd.DataFrame) -> None:
    """Render a clean Expected vs Collected comparison bar chart per rider."""
    fig, ax = plt.subplots(figsize=(8, 3.6))
    x = range(len(rider_df))
    width = 0.36

    ax.bar(
        [i - width / 2 for i in x],
        rider_df["total_expected"],
        width=width,
        label="Expected COD (₹)",
        color="#475569",
    )
    ax.bar(
        [i + width / 2 for i in x],
        rider_df["total_collected"],
        width=width,
        label="Collected COD (₹)",
        color="#2563eb",
    )
    ax.set_xticks(list(x))
    ax.set_xticklabels(rider_df["rider_id"])
    ax.set_ylabel("Amount (₹)")
    ax.set_title("Expected vs. Collected COD by Rider")
    ax.legend(frameon=False)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    st.pyplot(fig, width="stretch")
    plt.close(fig)


@st.cache_data(show_spinner=False)
def _load_default_data() -> tuple[pd.DataFrame, pd.DataFrame, str, str]:
    """Load default CSVs relative to the repository root."""
    exp_df, col_df, paths = load_datasets()
    return exp_df, col_df, str(paths.expected_path), str(paths.collections_path)


def _render_overview(result: ReconciliationResult) -> None:
    """Dashboard Section 1: Overview KPI cards."""
    st.subheader("1. Overview")
    s = result.summary
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total Riders", f"{s['total_riders']}")
    c2.metric("Total Expected COD", format_inr(float(s["total_expected"])))
    c3.metric("Total Collected COD", format_inr(float(s["total_collected"])))
    c4.metric(
        "Total Difference",
        format_inr(float(s["total_difference"])),
        delta=(
            "Net Excess"
            if float(s["total_difference"]) < 0
            else ("Net Shortfall" if float(s["total_difference"]) > 0 else "Balanced")
        ),
        delta_color="normal" if float(s["total_difference"]) == 0 else "inverse",
    )
    c5.metric("Matched Shipments", f"{s['matched_shipments']}")
    c6.metric("Mismatched Shipments", f"{s['mismatched_shipments']}")

    st.caption(
        f"Payment Mode Split (Counted Collections): Cash {format_inr(float(s['cash_collected']))} "
        f"| UPI {format_inr(float(s['upi_collected']))} · "
        f"Unique Shipments Evaluated: {s['total_shipments']} "
        f"(Difference = Expected Amount − Collected Amount)"
    )


def _render_rider_table(
    result: ReconciliationResult, selected_riders: list[str]
) -> None:
    """Dashboard Section 2: Rider-wise Reconciliation."""
    st.subheader("2. Rider-wise Reconciliation")
    df = result.rider_summary.copy()
    if selected_riders:
        df = df[df["rider_id"].isin(selected_riders)].reset_index(drop=True)

    if df.empty:
        st.info("No riders match the current filter.")
        return

    display_df = df.rename(
        columns={
            "rider_id": "Rider ID",
            "total_expected": "Total Expected",
            "total_collected": "Total Collected",
            "difference": "Difference",
            "cash_collected": "Cash Collected",
            "upi_collected": "UPI Collected",
            "matched_shipments": "Matched Shipments",
            "mismatched_shipments": "Mismatched Shipments",
            "reconciliation_status": "Reconciliation Status",
        }
    )

    styled = display_df.style.format(
        {
            "Total Expected": format_inr,
            "Total Collected": format_inr,
            "Difference": format_inr,
            "Cash Collected": format_inr,
            "UPI Collected": format_inr,
        }
    ).map(_status_badge_style, subset=["Reconciliation Status"])

    col_table, col_chart = st.columns([1.45, 1.0])
    with col_table:
        st.dataframe(styled, width="stretch", hide_index=True)
    with col_chart:
        _render_rider_chart(df)


def _render_shipment_mismatches(
    result: ReconciliationResult,
    selected_riders: list[str],
    search_query: str,
    selected_categories: list[str],
) -> None:
    """Dashboard Section 3: Shipment-level Mismatches."""
    st.subheader("3. Shipment-level Mismatches")
    df = result.shipment_mismatches.copy()

    if selected_riders:
        mask = (
            df["expected_rider_id"].isin(selected_riders)
            | df["actual_rider_id"].apply(
                lambda val: any(r in [x.strip() for x in str(val).split(",")] for r in selected_riders)
            )
        )
        df = df[mask]

    if selected_categories:
        df = df[df["mismatch_category"].isin(selected_categories)]

    if search_query.strip():
        q = search_query.strip().lower()
        df = df[
            df["shipment_id"].str.lower().str.contains(q, na=False)
            | df["mismatch_reason"].str.lower().str.contains(q, na=False)
            | df["rider_id"].str.lower().str.contains(q, na=False)
        ]

    if df.empty:
        st.success("No shipment-level mismatches match the active filters.")
        return

    display_df = df[
        [
            "shipment_id",
            "rider_id",
            "expected_amount",
            "collected_amount",
            "difference",
            "expected_payment_mode",
            "actual_payment_mode",
            "mismatch_reason",
        ]
    ].rename(
        columns={
            "shipment_id": "Shipment ID",
            "rider_id": "Rider ID",
            "expected_amount": "Expected Amount",
            "collected_amount": "Collected Amount",
            "difference": "Difference",
            "expected_payment_mode": "Expected Payment Mode",
            "actual_payment_mode": "Actual Payment Mode",
            "mismatch_reason": "Mismatch Reason",
        }
    )

    styled = display_df.style.format(
        {
            "Expected Amount": format_inr,
            "Collected Amount": format_inr,
            "Difference": format_inr,
        }
    )
    st.dataframe(styled, width="stretch", hide_index=True)


def _render_detailed_rider_report(
    result: ReconciliationResult, rider_id: str
) -> None:
    """Dashboard Section 4: Detailed Rider Report."""
    st.subheader("4. Detailed Rider Report")
    rider_row = result.rider_summary[result.rider_summary["rider_id"] == rider_id]
    if rider_row.empty:
        st.warning(f"No data found for rider {rider_id}.")
        return

    r = rider_row.iloc[0]
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Selected Rider", rider_id)
    m2.metric("Expected Amount", format_inr(float(r["total_expected"])))
    m3.metric("Collected Amount", format_inr(float(r["total_collected"])))
    m4.metric("Net Difference", format_inr(float(r["difference"])))
    m5.metric("Status", str(r["reconciliation_status"]))

    st.caption(
        f"Mode breakdown for {rider_id}: Cash {format_inr(float(r['cash_collected']))} "
        f"| UPI {format_inr(float(r['upi_collected']))}"
    )

    ledger = result.rider_shipment_ledger[
        result.rider_shipment_ledger["rider_id"] == rider_id
    ].copy()
    matched = ledger[ledger["status"] == "Matched"]
    unmatched = ledger[ledger["status"] == "Mismatched"]

    tab_unmatched, tab_matched, tab_audit = st.tabs(
        [
            f"Mismatched / Unmatched Shipments ({len(unmatched)})",
            f"Matched Shipments ({len(matched)})",
            f"Raw Collection Log ({len(result.collection_audit[result.collection_audit['rider_id'] == rider_id])})",
        ]
    )

    with tab_unmatched:
        if unmatched.empty:
            st.success(f"Rider {rider_id} has zero mismatched shipments.")
        else:
            u_disp = unmatched[
                [
                    "shipment_id",
                    "expected_amount",
                    "collected_amount",
                    "difference",
                    "expected_payment_mode",
                    "actual_payment_mode",
                    "mismatch_reason",
                ]
            ].rename(
                columns={
                    "shipment_id": "Shipment ID",
                    "expected_amount": "Expected",
                    "collected_amount": "Collected",
                    "difference": "Difference",
                    "expected_payment_mode": "Expected Mode",
                    "actual_payment_mode": "Actual Mode",
                    "mismatch_reason": "Mismatch Reason",
                }
            )
            st.dataframe(
                u_disp.style.format(
                    {
                        "Expected": format_inr,
                        "Collected": format_inr,
                        "Difference": format_inr,
                    }
                ),
                width="stretch",
                hide_index=True,
            )

    with tab_matched:
        if matched.empty:
            st.info(f"Rider {rider_id} has no matched shipments.")
        else:
            m_disp = matched[
                [
                    "shipment_id",
                    "expected_amount",
                    "collected_amount",
                    "difference",
                    "expected_payment_mode",
                    "actual_payment_mode",
                    "mismatch_reason",
                ]
            ].rename(
                columns={
                    "shipment_id": "Shipment ID",
                    "expected_amount": "Expected",
                    "collected_amount": "Collected",
                    "difference": "Difference",
                    "expected_payment_mode": "Expected Mode",
                    "actual_payment_mode": "Actual Mode",
                    "mismatch_reason": "Notes",
                }
            )
            st.dataframe(
                m_disp.style.format(
                    {
                        "Expected": format_inr,
                        "Collected": format_inr,
                        "Difference": format_inr,
                    }
                ),
                width="stretch",
                hide_index=True,
            )

    with tab_audit:
        rider_raw = result.collection_audit[
            result.collection_audit["rider_id"] == rider_id
        ][
            [
                "shipment_id",
                "raw_amount",
                "counted_amount",
                "mode",
                "collected_at",
                "audit_status",
            ]
        ].rename(
            columns={
                "shipment_id": "Shipment ID",
                "raw_amount": "Recorded Amount",
                "counted_amount": "Counted Amount",
                "mode": "Mode",
                "collected_at": "Collected At",
                "audit_status": "Audit Status",
            }
        )
        st.dataframe(
            rider_raw.style.format({"Counted Amount": format_inr}),
            width="stretch",
            hide_index=True,
        )


def _render_exports(result: ReconciliationResult) -> None:
    """Dashboard Section 5: CSV Data Export."""
    st.subheader("5. Data Export")
    e1, e2, e3 = st.columns(3)

    with e1:
        st.download_button(
            label="Download Rider-wise Reconciliation CSV",
            data=result.rider_summary.to_csv(index=False).encode("utf-8"),
            file_name="rider_reconciliation_report.csv",
            mime="text/csv",
            width="stretch",
        )
    with e2:
        st.download_button(
            label="Download Shipment-level Mismatches CSV",
            data=result.shipment_mismatches.to_csv(index=False).encode("utf-8"),
            file_name="shipment_mismatches_report.csv",
            mime="text/csv",
            width="stretch",
        )
    with e3:
        st.download_button(
            label="Download Complete Reconciliation CSV",
            data=result.shipment_report.to_csv(index=False).encode("utf-8"),
            file_name="complete_reconciliation_report.csv",
            mime="text/csv",
            width="stretch",
        )


def main() -> None:
    """Entry point for the Streamlit application."""
    st.title("Rider COD Cash Reconciliation")
    st.caption(
        "Reconciles expected COD amounts against rider Cash/UPI collections using declared rules in ASSUMPTIONS.md."
    )

    with st.sidebar:
        st.header("Navigation & Filters")
        section_choice = st.radio(
            "View",
            options=[
                "All Sections",
                "Overview & Rider Summary",
                "Shipment Mismatches",
                "Detailed Rider Report",
                "Data Export",
            ],
            index=0,
        )
        st.divider()
        st.subheader("Optional CSV Override")
        exp_upload = st.file_uploader("Upload Expected COD CSV", type=["csv"])
        col_upload = st.file_uploader("Upload Collections CSV", type=["csv"])

    try:
        if exp_upload is not None and col_upload is not None:
            expected_df = load_expected_cod(exp_upload)
            collections_df = load_collections(col_upload)
            source_note = "Using uploaded CSV files."
        elif exp_upload is not None or col_upload is not None:
            st.warning(
                "Upload both Expected COD and Collections CSVs to override defaults. Showing default repository files."
            )
            expected_df, collections_df, exp_path, col_path = _load_default_data()
            source_note = f"Loaded `{exp_path}` and `{col_path}`."
        else:
            expected_df, collections_df, exp_path, col_path = _load_default_data()
            source_note = f"Loaded relative files from repository."
    except (FileNotFoundError, ValueError) as exc:
        st.error(f"Failed to load reconciliation input data: {exc}")
        st.stop()
    except Exception as exc:  # pragma: no cover - defensive UI boundary
        st.error(f"Unexpected error loading datasets: {exc}")
        st.stop()

    result = reconcile(expected_df, collections_df)
    all_riders = result.rider_summary["rider_id"].tolist()
    all_categories = sorted(
        result.shipment_mismatches["mismatch_category"].dropna().unique().tolist()
    )

    with st.sidebar:
        st.divider()
        selected_riders = st.multiselect(
            "Filter by Rider ID",
            options=all_riders,
            default=[],
            placeholder="All riders",
        )
        selected_categories = st.multiselect(
            "Filter by Mismatch Category",
            options=all_categories,
            default=[],
            placeholder="All categories",
        )
        search_query = st.text_input(
            "Search Shipment / Reason",
            placeholder="e.g. SF3022, duplicate, R4",
        )
        st.divider()
        st.caption(source_note)

    if section_choice in ("All Sections", "Overview & Rider Summary"):
        _render_overview(result)
        st.divider()
        _render_rider_table(result, selected_riders)
        st.divider()

    if section_choice in ("All Sections", "Shipment Mismatches"):
        _render_shipment_mismatches(
            result, selected_riders, search_query, selected_categories
        )
        st.divider()

    if section_choice in ("All Sections", "Detailed Rider Report"):
        default_rider_idx = 0
        if selected_riders:
            default_rider_idx = all_riders.index(selected_riders[0])
        chosen_rider = st.selectbox(
            "Select Rider for Detailed Report",
            options=all_riders,
            index=default_rider_idx,
        )
        _render_detailed_rider_report(result, chosen_rider)
        st.divider()

    if section_choice in ("All Sections", "Data Export"):
        _render_exports(result)


if __name__ == "__main__":
    main()
