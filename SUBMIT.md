# Submission Summary (`P2 – Rider COD Cash Reconciliation`)

## 1. How to run

```bash
streamlit run app.py
```

Exact local browser URL: **http://localhost:8501**

---

## 2. My first prompt

- **Tool name:** Google Antigravity
- **Exact first prompt used:**

> Act as a senior Python developer and AI engineering assistant. Help me build a complete, working web application for the following assessment.
>
> # PROJECT: P2 – RIDER COD CASH RECONCILIATION
>
> ## 1. Project Objective
> Build a web application that reconciles expected Cash-on-Delivery (COD) amounts against actual collections recorded by delivery riders. The application must identify discrepancies between expected and collected amounts, generate rider-wise reconciliation reports, and display shipment-level mismatches with specific reasons.
>
> ## 2. Technology Stack
> Use Python 3, Streamlit for the web interface, Pandas for CSV processing and reconciliation, NumPy where necessary, and Matplotlib or Plotly for visualizations (optional). Keep the application lightweight and easy to execute locally.
>
> ## 3. Input Files
> The project folder contains `p2_expected_cod.csv` and `p2_collections.csv`. Inspect both CSV files before implementing anything. Identify their actual column names, data types, missing values, duplicate records, and relationships. Do not assume column names or data formats. Use the actual shipment IDs and rider IDs present in the datasets. Do not modify the original CSV files.
>
> ## 4. CRITICAL: ASSUMPTIONS FIRST
> Inspect both datasets, identify ambiguous situations and incomplete business rules, find actual example rows and shipment IDs illustrating each ambiguity, present these findings to me, and ask me to decide how each ambiguity should be handled. Do not independently decide the business rules. After I approve the assumptions, create `ASSUMPTIONS.md` containing the actual decisions and specific shipment IDs supporting them.
>
> ## 5. FIRST GIT COMMIT REQUIREMENT
> The FIRST Git commit must contain ONLY `ASSUMPTIONS.md` with commit message `"Initial commit: Declare reconciliation assumptions"`. Maintain at least three meaningful Git commits throughout development.
>
> ## 6–13. Engine, Dashboard, Structure, Testing, SUBMIT.md & Validation
> Implement the Pandas reconciliation engine (`shipment_id` primary key, `Difference = Expected Amount - Collected Amount`), build the 5-section Streamlit dashboard (`Overview`, `Rider-wise Reconciliation`, `Shipment-level Mismatches`, `Detailed Rider Report`, `Data Export`) with ₹ currency formatting and relative CSV paths, test thoroughly with `pytest`, document `SUBMIT.md`, and verify the app runs at `streamlit run app.py` (`http://localhost:8501`). Work incrementally: first inspect datasets and present the ambiguity report, wait for approval, create the first commit, then implement, test, and document.

---

## 3. Assumptions I made

All business rules were explicitly reviewed and approved after inspecting `p2_expected_cod.csv` and `p2_collections.csv` (see [ASSUMPTIONS.md](ASSUMPTIONS.md) for full details):

1. **Missing collections (`expected_amount > 0`, absent from collections):** Treated as `₹0` collected (`difference = +expected_amount` shortfall) and flagged as `"Missing collection (Uncollected COD)"`.
   - Supporting IDs: `SF3023` (`R4`, expected `₹299`), `SF3024` (`R5`, expected `₹299`).
2. **Prepaid / ₹0 COD shipment (`expected_amount == 0`, absent from collections):** Treated as Prepaid / ₹0 COD (`collected = ₹0`, `difference = ₹0`) and counted as **Matched**, not a discrepancy.
   - Supporting ID: `SF3100` (`R2`, expected `₹0`).
3. **Unlisted / extra collection (absent from `p2_expected_cod.csv`):** Included in the collecting rider's `Total Collected` (`expected = ₹0`, `difference = -₹650` excess) and flagged as `"Unlisted shipment (No expected COD record)"`.
   - Supporting ID: `SF3999` (`R3`, collected `₹650` `CASH` at `2026-12-05 14:10`).
4. **Exact duplicate collection row:** Deduplicated to `1x` (`₹2,100`) so `Total Collected` is not double-counted, and flagged in the mismatch/anomaly report for audit visibility.
   - Supporting ID: `SF3005` (`R1`, expected `₹2,100`; two identical rows `R1, SF3005, 2100, UPI, 2026-12-05 20:06`).
5. **Multiple collection entries at different timestamps:** Treated as a duplicate/retry submission — deduplicated to `1x` (`₹299`) in `Total Collected` and flagged in mismatches.
   - Supporting ID: `SF3009` (`R5`, expected `₹299`; logged at `2026-12-05 12:56` and `2026-12-05 19:00`).
6. **Partial / short collection:** Credited actual collected amount (`₹399`) and flagged exact shortfall (`+₹100`).
   - Supporting ID: `SF3003` (`R4`, expected `₹499`, collected `₹399` `CASH`).
7. **Negative collection amount + wrong rider alongside valid collection:** Excluded the invalid negative `-₹200` entry from `R4`'s `Total Collected` (does not reduce `R4`'s accountability), kept `R3`'s valid `₹799` collection, and flagged the shipment anomaly.
   - Supporting ID: `SF3007` (expected `R3` `₹799`; collections have `R4, -200, UPI` and `R3, 799, UPI`).
8. **Cross-rider collection + amount mismatch + comma-formatted amount:** Normalized `"1,250"` to `₹1,250`, attributed `₹1,250` collected to the actual cash holder (`R1`, `-₹1,250` excess) and `₹299` expected / `₹0` collected to the assigned rider (`R3`, `+₹299` shortfall), and flagged both rider and amount mismatch.
   - Supporting ID: `SF3022` (expected `R3` `₹299`; collected by `R1` as `"1,250"` `CASH`).
9. **Cash vs. UPI payment modes:** Because `p2_expected_cod.csv` has no `expected_mode` column, both `CASH` and `UPI` are accepted as valid COD collection modes with no mode mismatch raised, while Cash vs. UPI totals are broken down per rider.

---

## 4. One thing the AI got wrong and how I caught it

In `app.py`, the AI initially used Streamlit's older `use_container_width=True` parameter across 9 `st.dataframe`, `st.pyplot`, and `st.download_button` calls. When running `AppTest` against the installed Streamlit `1.68.0`, Streamlit emitted 6 deprecation warnings (`Please replace use_container_width with width. use_container_width will be removed after 2025-12-31`). I caught this from the `AppTest` output, replaced all 9 occurrences with `width="stretch"`, and re-ran `AppTest` to confirm zero warnings.

---

## 5. One bug I hit and how I fixed it

When running the test suite with `pytest -v`, test collection failed immediately with `ModuleNotFoundError: No module named 'data_loader'` because `pytest` did not automatically place the repository root on `sys.path` when importing `tests/test_reconciliation.py`. I fixed this by adding `tests/conftest.py` to prepend the project root directory to `sys.path`, after which all 13 tests collected and passed cleanly.

---

## 6. What I would do with more time

- Add **UPI UTR / bank settlement matching** so digital collections can be verified against gateway payout statements, not just rider logs.
- Support **multi-day rolling rider ledgers** to carry forward unsettled shortfalls or over-collections across dates.
- Add an **interactive anomaly resolution workflow** (e.g., finance sign-off notes, reassigning `SF3022` or writing off approved discrepancies with an audit trail).
- Add **schema-level validation reports** for uploaded CSVs (e.g., flagging malformed dates or missing columns row-by-row in the UI).
