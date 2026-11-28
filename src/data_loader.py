"""Data loading, schema validation, sanitization, and subscriber mapping for TelecomTrace."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

import pandas as pd

REQUIRED_CDR_COLUMNS = {
    "caller",
    "receiver",
    "timestamp",
    "duration_seconds",
    "call_type",
    "status",
}

REQUIRED_IPDR_COLUMNS = {
    "subscriber_id",
    "start_time",
    "end_time",
    "source_ip",
    "destination_ip",
    "protocol",
    "upload_mb",
    "download_mb",
}


class DataValidationError(ValueError):
    """Raised when an uploaded CSV file fails schema or parsing checks."""


@dataclass
class DataLoadResult:
    """Validated CDR & IPDR dataframes alongside data-quality metadata."""

    cdr: pd.DataFrame
    ipdr: pd.DataFrame
    cdr_source: str
    ipdr_source: str
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)


def _clean_identifier_series(series: pd.Series) -> pd.Series:
    """Normalize phone/ID strings without losing leading zeros or turning ints into floats."""
    cleaned = series.astype(str).str.strip()
    cleaned = cleaned.str.replace(r"\.0$", "", regex=True)
    cleaned = cleaned.replace({"nan": "", "None": "", "NaN": "", "<NA>": ""})
    return cleaned


def _read_csv_safely(source: Path | BinaryIO | Any, label: str) -> pd.DataFrame:
    """Read a CSV from disk or an uploaded buffer with friendly error messages."""
    try:
        if hasattr(source, "seek"):
            source.seek(0)
        df = pd.read_csv(source, dtype=str, keep_default_na=True)
    except pd.errors.EmptyDataError as exc:
        raise DataValidationError(f"{label} file is empty and contains no columns.") from exc
    except pd.errors.ParserError as exc:
        raise DataValidationError(
            f"{label} file could not be parsed as valid CSV. Check delimiters and quotes."
        ) from exc
    except UnicodeDecodeError as exc:
        raise DataValidationError(
            f"{label} file uses an unsupported text encoding. Please save it as UTF-8 CSV."
        ) from exc
    except OSError as exc:
        raise DataValidationError(f"Unable to read {label} file from disk.") from exc
    except Exception as exc:
        raise DataValidationError(f"Invalid {label} CSV upload. Please verify file format.") from exc

    if df.empty and len(df.columns) == 0:
        raise DataValidationError(f"{label} file contains no data.")

    df.columns = [str(col).strip() for col in df.columns]
    return df


def validate_and_clean_cdr(raw_df: pd.DataFrame, source_label: str = "CDR") -> tuple[pd.DataFrame, list[str], dict[str, int]]:
    """Validate required CDR columns, parse fields safely, and remove duplicates."""
    warnings: list[str] = []
    missing = sorted(REQUIRED_CDR_COLUMNS - set(raw_df.columns))
    if missing:
        raise DataValidationError(
            f"{source_label} CSV is missing required column(s): {', '.join(missing)}"
        )

    df = raw_df.copy()
    raw_count = len(df)
    if raw_count == 0:
        raise DataValidationError(f"{source_label} CSV contains column headers but zero records.")

    df["caller"] = _clean_identifier_series(df["caller"])
    df["receiver"] = _clean_identifier_series(df["receiver"])
    missing_party_mask = (df["caller"] == "") | (df["receiver"] == "")
    dropped_parties = int(missing_party_mask.sum())
    if dropped_parties:
        df = df[~missing_party_mask].copy()
        warnings.append(f"CDR: Dropped {dropped_parties} row(s) with missing caller or receiver.")

    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    invalid_ts = int(df["timestamp"].isna().sum())
    if invalid_ts:
        df = df.dropna(subset=["timestamp"]).copy()
        warnings.append(f"CDR: Dropped {invalid_ts} row(s) with invalid or missing timestamps.")

    if df.empty:
        raise DataValidationError(
            f"{source_label} CSV has no valid records after checking timestamps and identifiers."
        )

    raw_dur = pd.to_numeric(df["duration_seconds"], errors="coerce")
    invalid_dur = int(raw_dur.isna().sum())
    negative_dur = int((raw_dur.fillna(0) < 0).sum())
    df["duration_seconds"] = raw_dur.fillna(0).clip(lower=0).round(2)
    if invalid_dur:
        warnings.append(f"CDR: Replaced {invalid_dur} missing/non-numeric duration value(s) with 0.")
    if negative_dur:
        warnings.append(f"CDR: Clamped {negative_dur} negative duration value(s) to 0.")

    df["call_type"] = (
        df["call_type"].fillna("Unknown").astype(str).str.strip().replace({"": "Unknown"})
    )
    df["status"] = (
        df["status"].fillna("Unknown").astype(str).str.strip().replace({"": "Unknown"})
    )

    if "record_id" not in df.columns:
        df["record_id"] = [f"CDR_{i:04d}" for i in range(1, len(df) + 1)]
    else:
        df["record_id"] = _clean_identifier_series(df["record_id"])
        blank_ids = df["record_id"] == ""
        if blank_ids.any():
            df.loc[blank_ids, "record_id"] = [
                f"CDR_AUTO_{i:04d}" for i in range(1, int(blank_ids.sum()) + 1)
            ]
            warnings.append(f"CDR: Assigned synthetic record_id to {int(blank_ids.sum())} row(s).")

    for opt_col in ("cell_id", "imei", "imsi"):
        if opt_col in df.columns:
            df[opt_col] = df[opt_col].fillna("N/A").astype(str).str.strip().replace({"": "N/A"})

    before_dedup = len(df)
    df = df.drop_duplicates().copy()
    dedup_subset = ["caller", "receiver", "timestamp", "duration_seconds", "call_type", "status"]
    df = df.drop_duplicates(subset=dedup_subset, keep="first").copy()
    duplicates_removed = before_dedup - len(df)
    if duplicates_removed:
        warnings.append(f"CDR: Removed {duplicates_removed} duplicate record(s).")

    df = df.sort_values("timestamp", ascending=False).reset_index(drop=True)
    stats = {
        "cdr_raw_rows": raw_count,
        "cdr_valid_rows": len(df),
        "cdr_dropped_invalid": dropped_parties + invalid_ts,
        "cdr_duplicates_removed": duplicates_removed,
    }
    return df, warnings, stats


def validate_and_clean_ipdr(raw_df: pd.DataFrame, source_label: str = "IPDR") -> tuple[pd.DataFrame, list[str], dict[str, int]]:
    """Validate required IPDR columns, compute session metrics, and remove duplicates."""
    warnings: list[str] = []
    missing = sorted(REQUIRED_IPDR_COLUMNS - set(raw_df.columns))
    if missing:
        raise DataValidationError(
            f"{source_label} CSV is missing required column(s): {', '.join(missing)}"
        )

    df = raw_df.copy()
    raw_count = len(df)
    if raw_count == 0:
        raise DataValidationError(f"{source_label} CSV contains column headers but zero records.")

    df["subscriber_id"] = _clean_identifier_series(df["subscriber_id"])
    df["source_ip"] = _clean_identifier_series(df["source_ip"]).replace({"": "0.0.0.0"})
    df["destination_ip"] = _clean_identifier_series(df["destination_ip"]).replace({"": "0.0.0.0"})
    df["protocol"] = (
        df["protocol"].fillna("UNKNOWN").astype(str).str.strip().str.upper().replace({"": "UNKNOWN"})
    )

    missing_sub = df["subscriber_id"] == ""
    dropped_sub = int(missing_sub.sum())
    if dropped_sub:
        df = df[~missing_sub].copy()
        warnings.append(f"IPDR: Dropped {dropped_sub} row(s) with missing subscriber_id.")

    df["start_time"] = pd.to_datetime(df["start_time"], errors="coerce")
    df["end_time"] = pd.to_datetime(df["end_time"], errors="coerce")
    invalid_ts = int((df["start_time"].isna() | df["end_time"].isna()).sum())
    if invalid_ts:
        df = df.dropna(subset=["start_time", "end_time"]).copy()
        warnings.append(f"IPDR: Dropped {invalid_ts} row(s) with invalid start/end timestamps.")

    if df.empty:
        raise DataValidationError(
            f"{source_label} CSV has no valid records after checking timestamps and subscriber IDs."
        )

    inverted_mask = df["end_time"] < df["start_time"]
    inverted_count = int(inverted_mask.sum())
    if inverted_count:
        df.loc[inverted_mask, "end_time"] = df.loc[inverted_mask, "start_time"]
        warnings.append(
            f"IPDR: Adjusted {inverted_count} session(s) where end_time preceded start_time."
        )

    for col in ("upload_mb", "download_mb"):
        num = pd.to_numeric(df[col], errors="coerce")
        na_cnt = int(num.isna().sum())
        neg_cnt = int((num.fillna(0) < 0).sum())
        df[col] = num.fillna(0.0).clip(lower=0.0).round(3)
        if na_cnt:
            warnings.append(f"IPDR: Replaced {na_cnt} missing/non-numeric {col} value(s) with 0.")
        if neg_cnt:
            warnings.append(f"IPDR: Clamped {neg_cnt} negative {col} value(s) to 0.")

    df["total_mb"] = (df["upload_mb"] + df["download_mb"]).round(3)
    df["duration_seconds"] = (df["end_time"] - df["start_time"]).dt.total_seconds().clip(lower=0).round(1)
    df["duration_minutes"] = (df["duration_seconds"] / 60.0).round(2)

    if "session_id" not in df.columns:
        df["session_id"] = [f"IPDR_{i:04d}" for i in range(1, len(df) + 1)]
    else:
        df["session_id"] = _clean_identifier_series(df["session_id"])
        blank_ids = df["session_id"] == ""
        if blank_ids.any():
            df.loc[blank_ids, "session_id"] = [
                f"IPDR_AUTO_{i:04d}" for i in range(1, int(blank_ids.sum()) + 1)
            ]
            warnings.append(f"IPDR: Assigned synthetic session_id to {int(blank_ids.sum())} row(s).")

    for port_col in ("source_port", "destination_port"):
        if port_col in df.columns:
            df[port_col] = pd.to_numeric(df[port_col], errors="coerce").fillna(0).astype(int)

    before_dedup = len(df)
    df = df.drop_duplicates().copy()
    dedup_subset = [
        "subscriber_id",
        "start_time",
        "end_time",
        "source_ip",
        "destination_ip",
        "protocol",
        "upload_mb",
        "download_mb",
    ]
    df = df.drop_duplicates(subset=dedup_subset, keep="first").copy()
    duplicates_removed = before_dedup - len(df)
    if duplicates_removed:
        warnings.append(f"IPDR: Removed {duplicates_removed} duplicate session(s).")

    df = df.sort_values("start_time", ascending=False).reset_index(drop=True)
    stats = {
        "ipdr_raw_rows": raw_count,
        "ipdr_valid_rows": len(df),
        "ipdr_dropped_invalid": dropped_sub + invalid_ts,
        "ipdr_duplicates_removed": duplicates_removed,
    }
    return df, warnings, stats


def load_datasets(
    cdr_upload: BinaryIO | None,
    ipdr_upload: BinaryIO | None,
    sample_cdr_path: Path,
    sample_ipdr_path: Path,
) -> DataLoadResult:
    """Load and validate uploaded or sample CDR and IPDR datasets."""
    cdr_source = getattr(cdr_upload, "name", "sample_cdr.csv") if cdr_upload is not None else "sample_cdr.csv (Demo)"
    ipdr_source = getattr(ipdr_upload, "name", "sample_ipdr.csv") if ipdr_upload is not None else "sample_ipdr.csv (Demo)"

    raw_cdr = _read_csv_safely(cdr_upload if cdr_upload is not None else sample_cdr_path, "CDR")
    raw_ipdr = _read_csv_safely(ipdr_upload if ipdr_upload is not None else sample_ipdr_path, "IPDR")

    cdr_df, cdr_warnings, cdr_stats = validate_and_clean_cdr(raw_cdr, "CDR")
    ipdr_df, ipdr_warnings, ipdr_stats = validate_and_clean_ipdr(raw_ipdr, "IPDR")

    return DataLoadResult(
        cdr=cdr_df,
        ipdr=ipdr_df,
        cdr_source=cdr_source,
        ipdr_source=ipdr_source,
        warnings=cdr_warnings + ipdr_warnings,
        stats={**cdr_stats, **ipdr_stats},
    )


def get_all_phone_numbers(cdr_df: pd.DataFrame) -> list[str]:
    """Return sorted unique phone identifiers across caller and receiver columns."""
    if cdr_df.empty:
        return []
    numbers = set(cdr_df["caller"].astype(str)) | set(cdr_df["receiver"].astype(str))
    return sorted(n for n in numbers if n)


def resolve_target_subscriber(
    target_phone: str,
    cdr_df: pd.DataFrame,
    ipdr_df: pd.DataFrame,
) -> str | None:
    """Resolve a target phone number to an IPDR subscriber_id when a valid mapping exists.

    Checks explicit subscriber_id column in CDR first (if provided in custom CSVs), then falls
    back to the synthetic demo mapping (suffix digits -> SUB0xx). Returns None when unmapped.
    """
    if ipdr_df.empty or not target_phone:
        return None
    available_subs = set(ipdr_df["subscriber_id"].astype(str))

    if "subscriber_id" in cdr_df.columns:
        matched = cdr_df.loc[
            (cdr_df["caller"].astype(str) == target_phone)
            | (cdr_df["receiver"].astype(str) == target_phone),
            "subscriber_id",
        ].dropna()
        for val in matched.astype(str):
            if val in available_subs:
                return val

    if len(target_phone) >= 2 and target_phone[-2:].isdigit():
        candidate = f"SUB{int(target_phone[-2:]):03d}"
        if candidate in available_subs:
            return candidate

    return None

