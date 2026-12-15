"""Corporacion Favorita subset selection and cleaning pipeline.

Implements thesis Sections 3.5.1 (subset selection) and 3.5.2 (cleaning rules)
for E04-S2 (docs/tasks/E04-favorita-baseline.md, docs/ML_PLAN.md Section 2.1).
Run as ``python -m pipelines.forecasting.make_subset``.

Uses only base dependencies (NumPy, pandas, stdlib) at import time. Parquet
support imports ``pyarrow`` lazily with a clear installation message or optional
CSV fallback.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipelines.forecasting.fetch_data import resolve_data_dir

TARGET_FAMILIES: tuple[str, ...] = (
    "GROCERY I",
    "BEVERAGES",
    "CLEANING",
    "PERSONAL CARE",
    "DAIRY",
    "BREAD/BAKERY",
)

SUBSET_START_DATE = "2015-01-01"
SUBSET_END_DATE = "2017-08-15"

# Four-week post-earthquake disruption flag (2016-04-16 Ecuador earthquake, thesis 3.5.2)
EARTHQUAKE_START_DATE = "2016-04-16"
EARTHQUAKE_END_DATE = "2016-05-14"

MIN_ACTIVE_DAY_FRACTION = 0.80
DEFAULT_TOP_N_ITEMS = 100
DEFAULT_SUBSET_FILENAME = "favorita_100.parquet"
SUBSET_REPORT_FILENAME = "subset_report.json"


def select_median_store(train_df: pd.DataFrame) -> int:
    """Select the store whose total sales are closest to the median across stores.

    Implements thesis Section 3.5.1 step 1. Ties are broken deterministically
    by smallest ``store_nbr``.
    """
    if train_df.empty:
        msg = "Cannot select median store from an empty sales DataFrame."
        raise ValueError(msg)

    store_totals = train_df.groupby("store_nbr", sort=True)["unit_sales"].sum()
    return select_median_store_from_totals(store_totals)


def select_median_store_from_totals(store_totals: pd.Series[Any]) -> int:
    """Pick the ``store_nbr`` whose total sales lie closest to the cross-store median."""
    if store_totals.empty:
        msg = "Cannot select median store from empty store totals."
        raise ValueError(msg)

    totals_float = store_totals.astype(float)
    median_total = float(totals_float.median())
    distances = (totals_float - median_total).abs()
    min_distance = float(distances.min())
    tied_stores = sorted(int(idx) for idx in distances[distances == min_distance].index)
    return tied_stores[0]


def filter_candidate_items(
    items_df: pd.DataFrame,
    families: Sequence[str] = TARGET_FAMILIES,
) -> pd.DataFrame:
    """Keep only items belonging to the six target retail families (thesis Section 3.5.1)."""
    family_set = set(families)
    filtered = items_df.loc[items_df["family"].isin(family_set)].copy()
    return filtered.reset_index(drop=True)


def select_top_active_items(
    store_sales_df: pd.DataFrame,
    *,
    start_date: str = SUBSET_START_DATE,
    end_date: str = SUBSET_END_DATE,
    min_active_fraction: float = MIN_ACTIVE_DAY_FRACTION,
    top_n: int = DEFAULT_TOP_N_ITEMS,
) -> list[int]:
    """Select up to ``top_n`` items with sales on >= ``min_active_fraction`` of days.

    Implements thesis Section 3.5.1 steps 3-4:
    1. Filter sales to ``[start_date, end_date]``.
    2. Keep items with positive recorded sales on at least ``min_active_fraction``
       of calendar days in that window (default 80%).
    3. Rank eligible items by total non-negative units sold descending (tie-broken
       by ``item_nbr`` ascending) and take the top ``top_n`` (default 100).
    """
    if top_n < 1:
        msg = f"top_n must be >= 1, got {top_n}."
        raise ValueError(msg)

    start_ts = pd.Timestamp(start_date)
    end_ts = pd.Timestamp(end_date)
    total_days = int((end_ts - start_ts).days) + 1
    if total_days < 1:
        msg = f"end_date ({end_date}) must be on or after start_date ({start_date})."
        raise ValueError(msg)

    if store_sales_df.empty:
        return []

    dates = pd.to_datetime(store_sales_df["date"])
    in_window = store_sales_df.loc[(dates >= start_ts) & (dates <= end_ts)].copy()
    if in_window.empty:
        return []

    in_window["date"] = pd.to_datetime(in_window["date"]).dt.normalize()
    in_window["unit_sales"] = pd.to_numeric(in_window["unit_sales"], errors="coerce").fillna(0.0)

    positive_rows = in_window.loc[in_window["unit_sales"] > 0.0]
    if positive_rows.empty:
        return []

    active_days = positive_rows.groupby("item_nbr")["date"].nunique()
    eligible_items = active_days.loc[(active_days / float(total_days)) >= min_active_fraction].index
    if len(eligible_items) == 0:
        return []

    eligible_sales = in_window.loc[in_window["item_nbr"].isin(eligible_items)].copy()
    eligible_sales["clean_units"] = eligible_sales["unit_sales"].clip(lower=0.0)
    unit_totals = eligible_sales.groupby("item_nbr")["clean_units"].sum()

    ranked = sorted(
        zip(
            unit_totals.index.to_numpy(dtype=np.int64).tolist(),
            unit_totals.to_numpy(dtype=np.float64).tolist(),
            strict=True,
        ),
        key=lambda pair: (-pair[1], pair[0]),
    )
    return [item_id for item_id, _ in ranked[:top_n]]


def is_pay_day(dates: pd.Series[Any]) -> pd.Series[Any]:
    """Flag Ecuadorian public pay-days: 15th and last day of each month (thesis Section 3.5.2)."""
    dt = pd.to_datetime(dates)
    return (dt.dt.day == 15) | dt.dt.is_month_end


def is_post_earthquake(
    dates: pd.Series[Any],
    *,
    start_date: str = EARTHQUAKE_START_DATE,
    end_date: str = EARTHQUAKE_END_DATE,
) -> pd.Series[Any]:
    """Flag the four-week post-earthquake period 2016-04-16..2016-05-14 inclusive (thesis 3.5.2)."""
    dt = pd.to_datetime(dates).dt.normalize()
    start_ts = pd.Timestamp(start_date)
    end_ts = pd.Timestamp(end_date)
    return (dt >= start_ts) & (dt <= end_ts)


def _clean_onpromotion(series: pd.Series[Any]) -> pd.Series[Any]:
    """Normalize heterogeneous ``onpromotion`` values (bool, str, numeric, NaN) to 0/1 ints."""
    result = np.zeros(len(series), dtype=np.int64)
    for idx, value in enumerate(series.tolist()):
        if value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value):
            result[idx] = 0
        elif isinstance(value, bool | np.bool_):
            result[idx] = int(bool(value))
        elif isinstance(value, str):
            norm = value.strip().lower()
            result[idx] = 1 if norm in {"true", "1", "yes"} else 0
        else:
            result[idx] = 1 if float(value) != 0.0 else 0
    return pd.Series(result, index=series.index, dtype=np.int64)


def clean_subset(
    sales_df: pd.DataFrame,
    items_df: pd.DataFrame,
    transactions_df: pd.DataFrame,
    *,
    store_id: int,
    item_ids: Sequence[int],
    start_date: str = SUBSET_START_DATE,
    end_date: str = SUBSET_END_DATE,
) -> pd.DataFrame:
    """Apply all thesis Section 3.5.2 cleaning rules to the selected store and items.

    Rules applied:
    - Full daily grid ``[start_date, end_date] x item_ids``; missing dates zero-filled.
    - Negative ``unit_sales`` (product returns) clipped to ``0.0``.
    - Missing ``onpromotion`` values set to ``0`` (not on promotion).
    - Store transactions merged by date; missing/zero transactions flagged ``is_closed = True``.
    - Four-week post-earthquake window ``2016-04-16..2016-05-14`` inclusive flagged
      ``is_earthquake_window = True``.
    - Pay-days (15th and last day of month) flagged ``is_pay_day = True``.
    """
    sorted_items = sorted(int(item_id) for item_id in item_ids)
    if not sorted_items:
        msg = "item_ids must contain at least one item."
        raise ValueError(msg)

    full_dates = pd.date_range(start=start_date, end=end_date, freq="D")
    grid = pd.MultiIndex.from_product(
        [sorted_items, full_dates],
        names=["item_nbr", "date"],
    ).to_frame(index=False)

    sales_clean = sales_df.copy()
    if not sales_clean.empty:
        sales_clean["date"] = pd.to_datetime(sales_clean["date"]).dt.normalize()
        sales_clean["item_nbr"] = sales_clean["item_nbr"].astype(np.int64)
        sales_clean = sales_clean.loc[
            (sales_clean["date"] >= full_dates[0])
            & (sales_clean["date"] <= full_dates[-1])
            & (sales_clean["item_nbr"].isin(sorted_items))
        ].copy()
        if "store_nbr" in sales_clean.columns:
            sales_clean = sales_clean.loc[sales_clean["store_nbr"] == store_id].copy()

        sales_clean["unit_sales"] = (
            pd.to_numeric(sales_clean["unit_sales"], errors="coerce").fillna(0.0).clip(lower=0.0)
        )
        if "onpromotion" in sales_clean.columns:
            sales_clean["onpromotion"] = _clean_onpromotion(sales_clean["onpromotion"])
        else:
            sales_clean["onpromotion"] = np.int64(0)

        sales_agg = sales_clean.groupby(["item_nbr", "date"], as_index=False).agg(
            {"unit_sales": "sum", "onpromotion": "max"}
        )
    else:
        sales_agg = pd.DataFrame(
            columns=["item_nbr", "date", "unit_sales", "onpromotion"],
        )

    merged = grid.merge(sales_agg, on=["item_nbr", "date"], how="left")
    merged["unit_sales"] = merged["unit_sales"].fillna(0.0).astype(np.float64)
    merged["onpromotion"] = merged["onpromotion"].fillna(0).astype(np.int64)
    merged["store_nbr"] = np.int64(store_id)

    # Merge store daily transactions to flag closed days (transactions == 0)
    tx_clean = transactions_df.copy()
    if not tx_clean.empty:
        tx_clean["date"] = pd.to_datetime(tx_clean["date"]).dt.normalize()
        tx_store = tx_clean.loc[tx_clean["store_nbr"] == store_id, ["date", "transactions"]].copy()
        tx_store["transactions"] = (
            pd.to_numeric(tx_store["transactions"], errors="coerce").fillna(0).astype(np.int64)
        )
        tx_store = tx_store.groupby("date", as_index=False).agg({"transactions": "sum"})
    else:
        tx_store = pd.DataFrame(columns=["date", "transactions"])

    merged = merged.merge(tx_store, on="date", how="left")
    merged["transactions"] = merged["transactions"].fillna(0).astype(np.int64)
    merged["is_closed"] = (merged["transactions"] == 0).astype(bool)

    # Domain event flags (thesis 3.5.2)
    merged["is_earthquake_window"] = is_post_earthquake(merged["date"]).astype(bool)
    merged["is_pay_day"] = is_pay_day(merged["date"]).astype(bool)

    # Item metadata (family, perishable)
    item_meta_cols = ["item_nbr", "family"]
    if "perishable" in items_df.columns:
        item_meta_cols.append("perishable")
    item_meta = items_df.loc[:, item_meta_cols].drop_duplicates(subset=["item_nbr"]).copy()
    item_meta["item_nbr"] = item_meta["item_nbr"].astype(np.int64)
    if "perishable" not in item_meta.columns:
        item_meta["perishable"] = np.int64(0)
    else:
        item_meta["perishable"] = (
            pd.to_numeric(item_meta["perishable"], errors="coerce").fillna(0).astype(np.int64)
        )

    merged = merged.merge(item_meta, on="item_nbr", how="left")
    merged["family"] = merged["family"].fillna("UNKNOWN").astype(str)
    merged["perishable"] = merged["perishable"].fillna(0).astype(np.int64)

    ordered_cols = [
        "date",
        "store_nbr",
        "item_nbr",
        "unit_sales",
        "onpromotion",
        "transactions",
        "is_closed",
        "is_earthquake_window",
        "is_pay_day",
        "family",
        "perishable",
    ]
    merged = (
        merged.loc[:, ordered_cols]
        .sort_values(["item_nbr", "date"], kind="mergesort")
        .reset_index(drop=True)
    )
    return merged


def build_subset_report(
    cleaned_df: pd.DataFrame,
    *,
    store_id: int,
    item_ids: Sequence[int],
    start_date: str = SUBSET_START_DATE,
    end_date: str = SUBSET_END_DATE,
) -> dict[str, Any]:
    """Build the ``subset_report.json`` summary dictionary (E04-S2)."""
    row_count = int(len(cleaned_df))
    pct_zero_days = (
        float((cleaned_df["unit_sales"] == 0.0).mean() * 100.0) if row_count > 0 else 0.0
    )
    closed_days = (
        int(cleaned_df.drop_duplicates(subset=["date"])["is_closed"].sum()) if row_count > 0 else 0
    )
    families = (
        sorted(str(fam) for fam in cleaned_df["family"].dropna().unique().tolist())
        if row_count > 0
        else []
    )
    return {
        "store_id": int(store_id),
        "item_ids": [int(item_id) for item_id in item_ids],
        "item_count": len(item_ids),
        "start_date": start_date,
        "end_date": end_date,
        "row_count": row_count,
        "closed_day_count": closed_days,
        "pct_zero_days": round(pct_zero_days, 4),
        "families": families,
    }


def build_subset(
    train_df: pd.DataFrame,
    items_df: pd.DataFrame,
    transactions_df: pd.DataFrame,
    *,
    families: Sequence[str] = TARGET_FAMILIES,
    start_date: str = SUBSET_START_DATE,
    end_date: str = SUBSET_END_DATE,
    min_active_fraction: float = MIN_ACTIVE_DAY_FRACTION,
    top_n: int = DEFAULT_TOP_N_ITEMS,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Run the full in-memory thesis 3.5.1-3.5.2 subset and cleaning pipeline."""
    store_id = select_median_store(train_df)
    candidate_items = filter_candidate_items(items_df, families=families)
    candidate_ids = set(candidate_items["item_nbr"].astype(int).tolist())

    store_sales = train_df.loc[
        (train_df["store_nbr"] == store_id) & (train_df["item_nbr"].isin(candidate_ids))
    ].copy()

    selected_items = select_top_active_items(
        store_sales,
        start_date=start_date,
        end_date=end_date,
        min_active_fraction=min_active_fraction,
        top_n=top_n,
    )
    if not selected_items:
        msg = (
            f"No items in store {store_id} met the >= {min_active_fraction:.0%} active-day "
            f"threshold between {start_date} and {end_date}."
        )
        raise ValueError(msg)

    cleaned = clean_subset(
        store_sales,
        candidate_items,
        transactions_df,
        store_id=store_id,
        item_ids=selected_items,
        start_date=start_date,
        end_date=end_date,
    )
    report = build_subset_report(
        cleaned,
        store_id=store_id,
        item_ids=selected_items,
        start_date=start_date,
        end_date=end_date,
    )
    return cleaned, report


def _has_pyarrow() -> bool:
    return importlib.util.find_spec("pyarrow") is not None


def write_dataframe(
    df: pd.DataFrame,
    output_path: Path,
    *,
    allow_csv_fallback: bool = False,
) -> Path:
    """Write a DataFrame to Parquet (lazy ``pyarrow`` check) or CSV.

    If ``output_path`` ends in ``.parquet`` and ``pyarrow`` is not installed:
    - When ``allow_csv_fallback=True``, writes a sibling ``.csv`` file instead.
    - Otherwise raises ``RuntimeError`` with install instructions.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.suffix.lower() == ".parquet":
        if _has_pyarrow():
            df.to_parquet(output_path, index=False, engine="pyarrow")
            return output_path
        if allow_csv_fallback:
            csv_path = output_path.with_suffix(".csv")
            df.to_csv(csv_path, index=False)
            return csv_path
        msg = (
            "The optional 'pyarrow' package is required to write Parquet files. "
            "Install it with: cd services/ml && uv sync --extra forecast "
            "(or pass --csv-fallback / a .csv output path)."
        )
        raise RuntimeError(msg)

    df.to_csv(output_path, index=False)
    return output_path


def read_dataframe(input_path: Path) -> pd.DataFrame:
    """Read a processed subset DataFrame from Parquet (lazy ``pyarrow``) or CSV."""
    if input_path.suffix.lower() == ".parquet":
        if not _has_pyarrow():
            msg = (
                "The optional 'pyarrow' package is required to read Parquet files. "
                "Install it with: cd services/ml && uv sync --extra forecast"
            )
            raise RuntimeError(msg)
        df = pd.read_parquet(input_path, engine="pyarrow")
    else:
        df = pd.read_csv(input_path, parse_dates=["date"])

    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    return df


def save_subset_outputs(
    cleaned_df: pd.DataFrame,
    report: dict[str, Any],
    processed_dir: Path,
    *,
    output_filename: str = DEFAULT_SUBSET_FILENAME,
    allow_csv_fallback: bool = False,
) -> tuple[Path, Path]:
    """Write the cleaned subset table and ``subset_report.json`` into ``processed_dir``."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    data_path = write_dataframe(
        cleaned_df,
        processed_dir / output_filename,
        allow_csv_fallback=allow_csv_fallback,
    )
    report_path = processed_dir / SUBSET_REPORT_FILENAME
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return data_path, report_path


def run_make_subset_from_raw(
    raw_dir: Path,
    processed_dir: Path,
    *,
    families: Sequence[str] = TARGET_FAMILIES,
    start_date: str = SUBSET_START_DATE,
    end_date: str = SUBSET_END_DATE,
    min_active_fraction: float = MIN_ACTIVE_DAY_FRACTION,
    top_n: int = DEFAULT_TOP_N_ITEMS,
    chunksize: int = 1_000_000,
    allow_csv_fallback: bool = False,
) -> tuple[Path, Path, dict[str, Any]]:
    """Stream raw Favorita CSVs in chunks to build the cleaned subset without high RAM usage."""
    train_csv = raw_dir / "train.csv"
    items_csv = raw_dir / "items.csv"
    transactions_csv = raw_dir / "transactions.csv"

    for required in (train_csv, items_csv, transactions_csv):
        if not required.is_file():
            msg = f"Missing required raw Favorita file: {required}"
            raise FileNotFoundError(msg)

    items_df = pd.read_csv(items_csv)
    transactions_df = pd.read_csv(transactions_csv)
    candidate_items = filter_candidate_items(items_df, families=families)
    candidate_ids = set(candidate_items["item_nbr"].astype(int).tolist())

    # Pass 1: total sales per store across full train.csv
    store_totals_acc: dict[int, float] = {}
    for chunk in pd.read_csv(
        train_csv,
        usecols=["store_nbr", "unit_sales"],
        chunksize=chunksize,
    ):
        grouped = chunk.groupby("store_nbr")["unit_sales"].sum()
        for sid, total in zip(
            grouped.index.to_numpy(dtype=np.int64).tolist(),
            grouped.to_numpy(dtype=np.float64).tolist(),
            strict=True,
        ):
            store_totals_acc[sid] = store_totals_acc.get(sid, 0.0) + total

    store_id = select_median_store_from_totals(pd.Series(store_totals_acc, dtype=float))

    # Pass 2: collect rows for the median store, target families, and date range
    filtered_chunks: list[pd.DataFrame] = []
    for chunk in pd.read_csv(
        train_csv,
        usecols=["date", "store_nbr", "item_nbr", "unit_sales", "onpromotion"],
        low_memory=False,
        chunksize=chunksize,
    ):
        mask = (
            (chunk["store_nbr"] == store_id)
            & (chunk["item_nbr"].isin(candidate_ids))
            & (chunk["date"] >= start_date)
            & (chunk["date"] <= end_date)
        )
        matched = chunk.loc[mask]
        if not matched.empty:
            filtered_chunks.append(matched)

    if not filtered_chunks:
        msg = (
            f"No rows found for median store {store_id} in target families "
            f"between {start_date} and {end_date}."
        )
        raise ValueError(msg)

    store_sales = pd.concat(filtered_chunks, ignore_index=True)
    selected_items = select_top_active_items(
        store_sales,
        start_date=start_date,
        end_date=end_date,
        min_active_fraction=min_active_fraction,
        top_n=top_n,
    )
    if not selected_items:
        msg = (
            f"No items in store {store_id} met the >= {min_active_fraction:.0%} active-day "
            f"threshold between {start_date} and {end_date}."
        )
        raise ValueError(msg)

    cleaned = clean_subset(
        store_sales,
        candidate_items,
        transactions_df,
        store_id=store_id,
        item_ids=selected_items,
        start_date=start_date,
        end_date=end_date,
    )
    report = build_subset_report(
        cleaned,
        store_id=store_id,
        item_ids=selected_items,
        start_date=start_date,
        end_date=end_date,
    )
    data_path, report_path = save_subset_outputs(
        cleaned,
        report,
        processed_dir,
        allow_csv_fallback=allow_csv_fallback,
    )
    return data_path, report_path, report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build the cleaned 100-item Corporacion Favorita subset (thesis 3.5.1-3.5.2).",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Base data directory (defaults to DATA_DIR env var or services/ml/data).",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=None,
        help="Override raw Favorita CSV directory (default: DATA_DIR/raw).",
    )
    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=None,
        help="Override processed output directory (default: DATA_DIR/processed).",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=DEFAULT_TOP_N_ITEMS,
        help=f"Number of top active items to keep (default: {DEFAULT_TOP_N_ITEMS}).",
    )
    parser.add_argument(
        "--min-active-fraction",
        type=float,
        default=MIN_ACTIVE_DAY_FRACTION,
        help=f"Minimum fraction of days with recorded sales (default: {MIN_ACTIVE_DAY_FRACTION}).",
    )
    parser.add_argument(
        "--chunksize",
        type=int,
        default=1_000_000,
        help="CSV chunk size when streaming train.csv (default: 1000000).",
    )
    parser.add_argument(
        "--csv-fallback",
        action="store_true",
        help="Fall back to writing favorita_100.csv if pyarrow is not installed.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.forecasting.make_subset``."""
    args = _build_parser().parse_args(argv)
    base_dir = resolve_data_dir(args.data_dir)
    raw_dir = args.raw_dir.resolve() if args.raw_dir is not None else base_dir / "raw"
    processed_dir = (
        args.processed_dir.resolve() if args.processed_dir is not None else base_dir / "processed"
    )

    data_path, report_path, report = run_make_subset_from_raw(
        raw_dir,
        processed_dir,
        top_n=args.top_n,
        min_active_fraction=args.min_active_fraction,
        chunksize=args.chunksize,
        allow_csv_fallback=args.csv_fallback,
    )
    print(
        f"Wrote {data_path} and {report_path} "
        f"(store={report['store_id']}, items={report['item_count']}, "
        f"rows={report['row_count']}, pct_zero_days={report['pct_zero_days']:.2f}%)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
