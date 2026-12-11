# Reconciliation Assumptions (`P2 – Rider COD Cash Reconciliation`)

This document declares the approved business rules and data-handling assumptions used to reconcile `p2_expected_cod.csv` (26 records, riders `R1`–`R5`) against `p2_collections.csv` (27 records, riders `R1`–`R5`).

---

## 1. Core Reconciliation Definitions

- **Primary Matching Key:** `shipment_id` is used as the primary matching key between expected COD records and collection records, combined with `rider_id` accountability checks.
- **Difference Formula:**
  $$\text{Difference} = \text{Expected Amount} - \text{Collected Amount}$$
  - Positive difference (`> 0`): **Shortfall / Under-collection** (rider owes money).
  - Negative difference (`< 0`): **Excess / Over-collection** (rider collected more than expected).
  - Zero difference (`0`): **Balanced**.
- **Currency & Amount Parsing:** Amounts containing thousands separators (specifically `"1,250"` on `SF3022`) are normalized by stripping commas before numeric conversion.

---

## 2. Approved Handling of Dataset Anomalies & Edge Cases

### 2.1 Missing Collections (Uncollected COD)
- **Rule:** Shipments present in `p2_expected_cod.csv` with `expected_amount > 0` that have no corresponding entry in `p2_collections.csv` are treated as `collected = ₹0` (`difference = +expected_amount`) and flagged as **Mismatched** with reason `"Missing collection (Uncollected COD)"`.
- **Affected Shipments:**
  - `SF3023` (`rider_id=R4`, `expected_amount=₹299`, no collection record → shortfall `+₹299`).
  - `SF3024` (`rider_id=R5`, `expected_amount=₹299`, no collection record → shortfall `+₹299`).

### 2.2 Zero-Expected / Prepaid Shipments
- **Rule:** Shipments in `p2_expected_cod.csv` with `expected_amount == 0` and no collection record are treated as **Prepaid / ₹0 COD** (`collected = ₹0`, `difference = ₹0`) and counted as **Matched** (not a discrepancy).
- **Affected Shipments:**
  - `SF3100` (`rider_id=R2`, `expected_amount=₹0`, no collection record → Matched as Prepaid / ₹0 COD).

### 2.3 Unlisted / Extra Collections (Missing from Expected COD)
- **Rule:** Collection records whose `shipment_id` does not appear in `p2_expected_cod.csv` are **included** in the collecting rider's `Total Collected` (`expected_amount = ₹0`, `difference = -collected_amount`) and flagged as **Mismatched** with reason `"Unlisted shipment (No expected COD record)"`. They are never silently discarded.
- **Affected Shipments:**
  - `SF3999` (`rider_id=R3`, `amount=₹650`, `mode=CASH`, `collected_at=2026-12-05 14:10` → credited to `R3`, `difference = -₹650`).

### 2.4 Exact Duplicate Collection Entries
- **Rule:** Identical collection rows (same `rider_id`, `shipment_id`, `amount`, `mode`, and `collected_at`) are **deduplicated** to a single entry so `Total Collected` is never double-counted. However, the shipment is still **flagged in the mismatch/anomaly report** so finance can audit the duplicate submission.
- **Affected Shipments:**
  - `SF3005` (`rider_id=R1`, `expected_amount=₹2,100`): appears twice identically in `p2_collections.csv` (`R1, SF3005, 2100, UPI, 2026-12-05 20:06`). Counted once (`₹2,100`) toward `R1`'s `Total Collected` and flagged as `"Duplicate collection entry (exact duplicate row ignored)"`.

### 2.5 Multiple Collection Entries with Different Timestamps
- **Rule:** Multiple collection entries for the same `shipment_id`, `rider_id`, `amount`, and `mode` occurring at different `collected_at` timestamps are treated as a duplicate/retry log: **deduplicated** to a single entry (`1x`) in `Total Collected` and **flagged** in the mismatch/anomaly report.
- **Affected Shipments:**
  - `SF3009` (`rider_id=R5`, `expected_amount=₹299`): appears twice with different timestamps (`2026-12-05 12:56` and `2026-12-05 19:00`, both `R5, 299, CASH`). Counted once (`₹299`) toward `R5`'s `Total Collected` and flagged as `"Duplicate collection entry (multiple timestamps; deduplicated)"`.

### 2.6 Partial / Short Collections
- **Rule:** When the collected amount is positive but less than `expected_amount`, the actual collected amount is credited and the shipment is flagged as **Mismatched** with the exact shortfall.
- **Affected Shipments:**
  - `SF3003` (`rider_id=R4`, `expected_amount=₹499`, collected `₹399` via `CASH` at `2026-12-05 14:23` → shortfall `+₹100`, flagged as `"Short / Partial collection (₹100 short)"`).

### 2.7 Negative Collection Amounts & Wrong-Rider Duplicate Entries
- **Rule:** Negative collection entries (`amount < 0`) are treated as invalid/erroneous entries and **excluded** from the recording rider's `Total Collected` (they do not reduce rider accountability), while any valid positive entry on the same shipment is retained for the expected rider. The shipment is **flagged** as an anomaly/mismatch for audit visibility.
- **Affected Shipments:**
  - `SF3007` (`expected_rider=R3`, `expected_amount=₹799`): has two entries in `p2_collections.csv`:
    1. `R4, SF3007, -200, UPI, 2026-12-05 18:00` (wrong rider `R4`, negative amount `-₹200` — **excluded** from `R4`'s `Total Collected`).
    2. `R3, SF3007, 799, UPI, 2026-12-05 19:47` (expected rider `R3`, valid `₹799` — **credited** to `R3`'s `Total Collected`).
    - Flagged as `"Invalid negative collection (-₹200) recorded by wrong rider R4 alongside valid ₹799 collection by R3"`.

### 2.8 Cross-Rider Collection & Amount Mismatch (Rider Attribution)
- **Rule:** When a shipment expected under Rider A is collected by Rider B with a different amount, reconciliation tracks **rider-level cash accountability**:
  - Expected amount remains on **expected Rider A** with `₹0` collected (causing a shortfall for Rider A).
  - Collected amount is credited to **collecting Rider B** (causing an excess for Rider B).
  - Both sides of the discrepancy are surfaced in the shipment mismatch report and in each involved rider's detailed view.
- **Affected Shipments:**
  - `SF3022` (`expected_rider=R3`, `expected_amount=₹299`): collected by `R1` with comma-formatted amount `"1,250"` (`₹1,250`, `CASH`, `2026-12-05 15:30`), with no collection by `R3`.
  - Parsed as `₹1,250`; `₹299` expected / `₹0` collected (`+₹299` shortfall) attributed to `R3`, and `₹0` expected / `₹1,250` collected (`-₹1,250` excess) attributed to `R1`.
  - Flagged as `"Rider mismatch (expected R3, collected by R1) & Amount mismatch (expected ₹299, collected ₹1,250)"`.

### 2.9 Cash vs. UPI Payment Modes
- **Rule:** Both `CASH` and `UPI` are valid COD collection modes. Because `p2_expected_cod.csv` does not contain an `expected_mode` column, no payment-mode mismatch is raised between `CASH` and `UPI`. The dashboard displays `Expected Payment Mode` as `"Cash / UPI (Unspecified)"`, shows the `Actual Payment Mode`, and provides Cash vs. UPI breakdowns per rider.

---

## 3. Summary of Expected Rider Totals Under Approved Rules

| Rider | Total Expected | Total Collected | Difference (Exp - Col) | Key Anomalies |
|---|---:|---:|---:|---|
| `R1` | ₹7,199 | ₹8,449 | -₹1,250 | `SF3005` (exact duplicate ignored), `SF3022` (collected ₹1,250 assigned to `R3`) |
| `R2` | ₹5,447 | ₹5,447 | ₹0 | `SF3100` (₹0 expected / Prepaid, Matched) |
| `R3` | ₹2,695 | ₹3,046 | -₹351 | `SF3007` (`R4` -₹200 excluded), `SF3022` (+₹299 shortfall), `SF3999` (-₹650 unlisted) |
| `R4` | ₹2,646 | ₹2,247 | +₹399 | `SF3003` (+₹100 short), `SF3023` (+₹299 missing), `SF3007` (-₹200 excluded) |
| `R5` | ₹4,296 | ₹3,997 | +₹299 | `SF3009` (2 timestamps deduplicated), `SF3024` (+₹299 missing) |
| **Total** | **₹22,283** | **₹23,186** | **-₹903** | |
