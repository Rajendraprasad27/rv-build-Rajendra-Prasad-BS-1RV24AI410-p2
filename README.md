# Rider COD Cash Reconciliation

A lightweight Python + Streamlit web application that reconciles expected Cash-on-Delivery (COD) amounts (`p2_expected_cod.csv`) against actual Cash/UPI collections recorded by delivery riders (`p2_collections.csv`).

## Features

- **Overview KPIs:** Total Riders, Total Expected COD (₹), Total Collected COD (₹), Net Difference (₹), Matched Shipments, and Mismatched Shipments.
- **Rider-wise Reconciliation:** Per-rider Expected, Collected, Cash/UPI breakdown, Difference (`Expected - Collected`), Matched/Mismatched counts, color-coded Reconciliation Status, and Expected vs. Collected comparison chart.
- **Shipment-level Mismatches:** Explains every discrepancy with specific reasons (missing collections, partial payments, duplicate submissions, invalid negative entries, cross-rider collections, unlisted shipments).
- **Detailed Rider Report:** Select any rider to inspect matched shipments, unmatched/mismatched shipments, and raw collection audit entries.
- **CSV Exports:** One-click downloads for Rider-wise Reconciliation, Shipment-level Mismatches, and Complete Reconciliation reports.

## Project Structure

```
.
├── app.py                     # Streamlit dashboard UI
├── data_loader.py             # Relative CSV loading & amount/timestamp normalization
├── reconciliation.py          # Pandas/NumPy COD reconciliation engine
├── requirements.txt           # Python dependencies
├── ASSUMPTIONS.md             # Approved business rules with supporting shipment IDs
├── SUBMIT.md                  # Assessment submission summary
├── data/
│   ├── p2_expected_cod.csv    # Unmodified copy of expected COD dataset
│   └── p2_collections.csv     # Unmodified copy of collections dataset
└── tests/
    ├── conftest.py            # Ensures project root is on sys.path for pytest
    └── test_reconciliation.py # 13 automated unit & Streamlit AppTest tests
```

## Quick Start

```bash
pip install -r requirements.txt
streamlit run app.py
```

Open in your browser at: **http://localhost:8501**

## Running Tests

```bash
pytest -v
```
