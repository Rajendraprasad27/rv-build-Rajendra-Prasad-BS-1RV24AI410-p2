"""Data loading and normalization utilities for Rider COD reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import pandas as pd

EXPECTED_REQUIRED_COLUMNS = {"shipment_id", "rider_id", "expected_amount"}
COLLECTIONS_REQUIRED_COLUMNS = {
    "rider_id",
    "shipment_id",
    "amount",
    "mode",
    "collected_at",
}


@dataclass(frozen=True)
class DataPaths:
    """Resolved relative paths to the expected COD and collections CSV files."""

    expected_path: Path
    collections_path: Path


def get_project_root() -> Path:
    """Return the repository root directory containing this module."""
    return Path(__file__).resolve().parent


def resolve_data_paths(base_dir: Path | None = None) -> DataPaths:
    """Resolve expected and collection CSV paths relative to the project root.

    Prefers files under `<base_dir>/data/` and falls back to `<base_dir>/`
    so the app works cleanly in both layouts without modifying original CSVs.
    """
    root = Path(base_dir) if base_dir is not None else get_project_root()

    expected_candidates = [
        root / "data" / "p2_expected_cod.csv",
        root / "p2_expected_cod.csv",
    ]
    collections_candidates = [
        root / "data" / "p2_collections.csv",
        root / "p2_collections.csv",
    ]

    expected_path = next((p for p in expected_candidates if p.exists()), None)
    collections_path = next((p for p in collections_candidates if p.exists()), None)

    if expected_path is None:
        raise FileNotFoundError(
            "Could not find 'p2_expected_cod.csv' in 'data/' or project root."
        )
    if collections_path is None:
        raise FileNotFoundError(
            "Could not find 'p2_collections.csv' in 'data/' or project root."
        )

    return DataPaths(expected_path=expected_path, collections_path=collections_path)


def _validate_columns(df: pd.DataFrame, required: set[str], dataset_name: str) -> None:
    """Ensure all required columns are present in a loaded DataFrame."""
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(
            f"{dataset_name} is missing required column(s): {', '.join(missing)}"
        )


def _parse_amount_series(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Parse currency amounts that may contain thousands commas (e.g. '1,250').

    Returns:
        Tuple of (raw_string_series, numeric_float_series).
    """
    raw = series.astype("string").str.strip()
    cleaned = raw.str.replace(",", "", regex=False)
    numeric = pd.to_numeric(cleaned, errors="coerce")
    return raw, numeric


def load_expected_cod(source: Path | str | BinaryIO) -> pd.DataFrame:
    """Load and normalize the expected COD CSV dataset."""
    df = pd.read_csv(source, dtype=str, keep_default_na=True)
    _validate_columns(df, EXPECTED_REQUIRED_COLUMNS, "Expected COD CSV")

    df = df.copy()
    df["shipment_id"] = df["shipment_id"].astype("string").str.strip()
    df["rider_id"] = df["rider_id"].astype("string").str.strip()
    raw_amt, num_amt = _parse_amount_series(df["expected_amount"])
    df["raw_expected_amount"] = raw_amt
    df["expected_amount"] = num_amt
    df["expected_row_num"] = range(1, len(df) + 1)
    return df


def load_collections(source: Path | str | BinaryIO) -> pd.DataFrame:
    """Load and normalize the rider collections CSV dataset."""
    df = pd.read_csv(source, dtype=str, keep_default_na=True)
    _validate_columns(df, COLLECTIONS_REQUIRED_COLUMNS, "Collections CSV")

    df = df.copy()
    df["rider_id"] = df["rider_id"].astype("string").str.strip()
    df["shipment_id"] = df["shipment_id"].astype("string").str.strip()
    df["mode"] = df["mode"].astype("string").str.strip().str.upper()
    df["collected_at"] = df["collected_at"].astype("string").str.strip()
    df["collected_at_dt"] = pd.to_datetime(
        df["collected_at"], format="%Y-%m-%d %H:%M", errors="coerce"
    )
    raw_amt, num_amt = _parse_amount_series(df["amount"])
    df["raw_amount"] = raw_amt
    df["amount"] = num_amt
    df["collection_row_num"] = range(1, len(df) + 1)
    return df


def load_datasets(base_dir: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame, DataPaths]:
    """Load both expected COD and collections datasets from relative project paths."""
    paths = resolve_data_paths(base_dir=base_dir)
    expected_df = load_expected_cod(paths.expected_path)
    collections_df = load_collections(paths.collections_path)
    return expected_df, collections_df, paths
