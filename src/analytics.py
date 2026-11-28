"""CDR, IPDR, and combined timeline analytical computations for TelecomTrace."""

from __future__ import annotations

from datetime import date
from typing import Iterable

import pandas as pd


def _normalize_date_bounds(
    date_range: tuple[date, date] | list[date] | date | None,
) -> tuple[date | None, date | None]:
    if date_range is None:
        return None, None
    if isinstance(date_range, (tuple, list)):
        if len(date_range) == 2:
            return date_range[0], date_range[1]
        if len(date_range) == 1:
            return date_range[0], date_range[0]
        return None, None
    return date_range, date_range


def get_target_cdr(cdr_df: pd.DataFrame, target: str | None) -> pd.DataFrame:
    """Filter CDR rows involving the focus target and annotate target-relative direction."""
    if cdr_df.empty:
        out = cdr_df.copy()
        out["target_direction"] = pd.Series(dtype=str)
        out["counterparty"] = pd.Series(dtype=str)
        return out

    if not target:
        out = cdr_df.copy()
        out["target_direction"] = out["call_type"].astype(str)
        out["counterparty"] = out["receiver"].astype(str)
        return out

    mask = (cdr_df["caller"].astype(str) == target) | (cdr_df["receiver"].astype(str) == target)
    out = cdr_df.loc[mask].copy()
    is_out = out["caller"].astype(str) == target
    out["target_direction"] = is_out.map({True: "Outgoing", False: "Incoming"})
    out["counterparty"] = out["receiver"].where(is_out, out["caller"]).astype(str)
    return out


def filter_cdr(
    cdr_df: pd.DataFrame,
    target: str | None = None,
    date_range: tuple[date, date] | list[date] | date | None = None,
    direction: str = "All records",
    status_filter: str = "All statuses",
    search_query: str = "",
) -> pd.DataFrame:
    """Apply target, date range, direction, status, and text search filters to CDR data."""
    df = get_target_cdr(cdr_df, target)
    if df.empty:
        return df

    start_d, end_d = _normalize_date_bounds(date_range)
    if start_d and end_d:
        df = df[(df["timestamp"].dt.date >= start_d) & (df["timestamp"].dt.date <= end_d)]

    if direction == "Outgoing (made by target)":
        df = df[df["target_direction"] == "Outgoing"]
    elif direction == "Incoming (received by target)":
        df = df[df["target_direction"] == "Incoming"]

    if status_filter != "All statuses":
        df = df[df["status"].astype(str).str.lower() == status_filter.lower()]

    query = search_query.strip().lower()
    if query:
        search_cols = [c for c in ("record_id", "caller", "receiver", "counterparty", "cell_id", "imei", "imsi", "status") if c in df.columns]
        match_mask = pd.Series(False, index=df.index)
        for col in search_cols:
            match_mask |= df[col].astype(str).str.lower().str.contains(query, regex=False, na=False)
        df = df[match_mask]

    return df.sort_values("timestamp", ascending=False).reset_index(drop=True)


def compute_cdr_summary(cdr_df: pd.DataFrame, target: str | None = None) -> dict[str, float | int | str]:
    """Compute core CDR call statistics for the selected dataset slice."""
    df = get_target_cdr(cdr_df, target) if "target_direction" not in cdr_df.columns else cdr_df
    if df.empty:
        return {
            "total_calls": 0,
            "outgoing_calls": 0,
            "incoming_calls": 0,
            "unique_contacts": 0,
            "total_duration_sec": 0.0,
            "avg_duration_sec": 0.0,
            "missed_failed_calls": 0,
            "answered_calls": 0,
            "peak_hour": "N/A",
        }

    outgoing_calls = int((df["target_direction"] == "Outgoing").sum())
    incoming_calls = int((df["target_direction"] == "Incoming").sum())
    if target:
        unique_contacts = int(df["counterparty"].nunique())
    else:
        unique_contacts = int(pd.concat([df["caller"], df["receiver"]]).astype(str).nunique())

    total_duration_sec = float(df["duration_seconds"].sum())
    avg_duration_sec = float(df["duration_seconds"].mean())
    missed_mask = (
        df["status"].astype(str).str.lower().isin({"missed", "failed", "dropped", "rejected", "unanswered"})
        | (df["duration_seconds"] <= 0)
    )
    missed_failed_calls = int(missed_mask.sum())
    answered_calls = int(len(df) - missed_failed_calls)
    peak_hr = int(df["timestamp"].dt.hour.value_counts().idxmax())

    return {
        "total_calls": int(len(df)),
        "outgoing_calls": outgoing_calls,
        "incoming_calls": incoming_calls,
        "unique_contacts": unique_contacts,
        "total_duration_sec": round(total_duration_sec, 1),
        "avg_duration_sec": round(avg_duration_sec, 1),
        "missed_failed_calls": missed_failed_calls,
        "answered_calls": answered_calls,
        "peak_hour": f"{peak_hr:02d}:00",
    }


def compute_contact_ranking(cdr_df: pd.DataFrame, target: str | None) -> pd.DataFrame:
    """Rank contacts by call frequency, direction split, missed count, and duration."""
    df = get_target_cdr(cdr_df, target)
    if df.empty or not target:
        return pd.DataFrame(
            columns=[
                "rank",
                "contact",
                "total_calls",
                "outgoing",
                "incoming",
                "missed",
                "total_duration_sec",
                "avg_duration_sec",
                "first_seen",
                "last_seen",
            ]
        )

    df = df.copy()
    df["is_outgoing"] = (df["target_direction"] == "Outgoing").astype(int)
    df["is_incoming"] = (df["target_direction"] == "Incoming").astype(int)
    df["is_missed"] = (
        df["status"].astype(str).str.lower().isin({"missed", "failed", "dropped", "rejected"})
        | (df["duration_seconds"] <= 0)
    ).astype(int)

    grouped = (
        df.groupby("counterparty", as_index=False)
        .agg(
            total_calls=("record_id", "count"),
            outgoing=("is_outgoing", "sum"),
            incoming=("is_incoming", "sum"),
            missed=("is_missed", "sum"),
            total_duration_sec=("duration_seconds", "sum"),
            avg_duration_sec=("duration_seconds", "mean"),
            first_seen=("timestamp", "min"),
            last_seen=("timestamp", "max"),
        )
        .rename(columns={"counterparty": "contact"})
        .sort_values(["total_calls", "total_duration_sec"], ascending=[False, False])
        .reset_index(drop=True)
    )
    grouped.insert(0, "rank", range(1, len(grouped) + 1))
    grouped["total_duration_sec"] = grouped["total_duration_sec"].round(1)
    grouped["avg_duration_sec"] = grouped["avg_duration_sec"].round(1)
    return grouped


def compute_cdr_trends(cdr_df: pd.DataFrame, target: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute hourly (0-23) and daily communication trends."""
    df = get_target_cdr(cdr_df, target) if "target_direction" not in cdr_df.columns else cdr_df
    if df.empty:
        return pd.DataFrame(columns=["hour", "target_direction", "calls"]), pd.DataFrame(
            columns=["date", "target_direction", "calls", "duration_min"]
        )

    tmp = df.copy()
    tmp["hour"] = tmp["timestamp"].dt.hour
    tmp["date"] = tmp["timestamp"].dt.date.astype(str)

    hourly = (
        tmp.groupby(["hour", "target_direction"], as_index=False)
        .size()
        .rename(columns={"size": "calls"})
        .sort_values("hour")
    )
    daily = (
        tmp.groupby(["date", "target_direction"], as_index=False)
        .agg(calls=("record_id", "count"), duration_sec=("duration_seconds", "sum"))
        .sort_values("date")
    )
    daily["duration_min"] = (daily["duration_sec"] / 60.0).round(2)
    return hourly, daily


def filter_ipdr(
    ipdr_df: pd.DataFrame,
    subscriber_id: str | None = None,
    date_range: tuple[date, date] | list[date] | date | None = None,
    protocols: Iterable[str] | None = None,
    search_query: str = "",
    min_total_mb: float = 0.0,
) -> pd.DataFrame:
    """Filter IPDR sessions by subscriber, date range, protocol, minimum MB, and search."""
    if ipdr_df.empty:
        return ipdr_df.copy()

    df = ipdr_df.copy()
    if subscriber_id:
        df = df[df["subscriber_id"].astype(str) == subscriber_id]

    start_d, end_d = _normalize_date_bounds(date_range)
    if start_d and end_d:
        df = df[(df["start_time"].dt.date >= start_d) & (df["start_time"].dt.date <= end_d)]

    if protocols:
        allowed = {str(p).upper() for p in protocols}
        df = df[df["protocol"].astype(str).str.upper().isin(allowed)]

    if min_total_mb > 0:
        df = df[df["total_mb"] >= min_total_mb]

    query = search_query.strip().lower()
    if query:
        search_cols = [
            c
            for c in (
                "session_id",
                "subscriber_id",
                "source_ip",
                "destination_ip",
                "protocol",
                "source_port",
                "destination_port",
            )
            if c in df.columns
        ]
        match_mask = pd.Series(False, index=df.index)
        for col in search_cols:
            match_mask |= df[col].astype(str).str.lower().str.contains(query, regex=False, na=False)
        df = df[match_mask]

    return df.sort_values("start_time", ascending=False).reset_index(drop=True)


def compute_ipdr_summary(
    ipdr_df: pd.DataFrame,
    high_vol_threshold_mb: float | None = None,
) -> dict[str, float | int | str]:
    """Compute core IPDR volume, session, duration, and endpoint KPIs."""
    if ipdr_df.empty:
        return {
            "total_sessions": 0,
            "total_duration_min": 0.0,
            "avg_duration_min": 0.0,
            "total_upload_mb": 0.0,
            "total_download_mb": 0.0,
            "total_data_mb": 0.0,
            "avg_session_mb": 0.0,
            "unique_source_ips": 0,
            "unique_destination_ips": 0,
            "top_protocol": "N/A",
            "high_volume_threshold_mb": 150.0,
            "high_volume_sessions": 0,
        }

    threshold = (
        float(high_vol_threshold_mb)
        if high_vol_threshold_mb is not None
        else max(150.0, float(ipdr_df["total_mb"].quantile(0.90)))
    )
    high_vol_count = int((ipdr_df["total_mb"] >= threshold).sum())

    return {
        "total_sessions": int(len(ipdr_df)),
        "total_duration_min": round(float(ipdr_df["duration_minutes"].sum()), 1),
        "avg_duration_min": round(float(ipdr_df["duration_minutes"].mean()), 1),
        "total_upload_mb": round(float(ipdr_df["upload_mb"].sum()), 2),
        "total_download_mb": round(float(ipdr_df["download_mb"].sum()), 2),
        "total_data_mb": round(float(ipdr_df["total_mb"].sum()), 2),
        "avg_session_mb": round(float(ipdr_df["total_mb"].mean()), 2),
        "unique_source_ips": int(ipdr_df["source_ip"].nunique()),
        "unique_destination_ips": int(ipdr_df["destination_ip"].nunique()),
        "top_protocol": str(ipdr_df["protocol"].value_counts().idxmax()),
        "high_volume_threshold_mb": round(threshold, 1),
        "high_volume_sessions": high_vol_count,
    }


def compute_ipdr_breakdowns(
    ipdr_df: pd.DataFrame,
    high_vol_threshold_mb: float | None = None,
) -> dict[str, pd.DataFrame]:
    """Compute protocol, IP endpoint, hourly, daily, and high-volume session breakdowns."""
    if ipdr_df.empty:
        empty = pd.DataFrame()
        return {
            "by_protocol": empty,
            "by_source_ip": empty,
            "by_destination_ip": empty,
            "by_hour": empty,
            "by_day": empty,
            "high_volume_sessions": empty,
        }

    by_protocol = (
        ipdr_df.groupby("protocol", as_index=False)
        .agg(
            sessions=("session_id", "count"),
            upload_mb=("upload_mb", "sum"),
            download_mb=("download_mb", "sum"),
            total_mb=("total_mb", "sum"),
            avg_duration_min=("duration_minutes", "mean"),
        )
        .sort_values("total_mb", ascending=False)
    )

    by_source_ip = (
        ipdr_df.groupby("source_ip", as_index=False)
        .agg(
            sessions=("session_id", "count"),
            total_mb=("total_mb", "sum"),
            upload_mb=("upload_mb", "sum"),
            download_mb=("download_mb", "sum"),
            avg_duration_min=("duration_minutes", "mean"),
        )
        .sort_values(["sessions", "total_mb"], ascending=[False, False])
    )

    by_destination_ip = (
        ipdr_df.groupby("destination_ip", as_index=False)
        .agg(
            sessions=("session_id", "count"),
            total_mb=("total_mb", "sum"),
            upload_mb=("upload_mb", "sum"),
            download_mb=("download_mb", "sum"),
            avg_duration_min=("duration_minutes", "mean"),
        )
        .sort_values(["total_mb", "sessions"], ascending=[False, False])
    )

    tmp = ipdr_df.copy()
    tmp["hour"] = tmp["start_time"].dt.hour
    tmp["date"] = tmp["start_time"].dt.date.astype(str)

    by_hour = (
        tmp.groupby("hour", as_index=False)
        .agg(sessions=("session_id", "count"), total_mb=("total_mb", "sum"))
        .sort_values("hour")
    )
    by_day = (
        tmp.groupby("date", as_index=False)
        .agg(
            sessions=("session_id", "count"),
            upload_mb=("upload_mb", "sum"),
            download_mb=("download_mb", "sum"),
            total_mb=("total_mb", "sum"),
            duration_min=("duration_minutes", "sum"),
        )
        .sort_values("date")
    )

    threshold = (
        float(high_vol_threshold_mb)
        if high_vol_threshold_mb is not None
        else max(150.0, float(ipdr_df["total_mb"].quantile(0.90)))
    )
    high_vol = (
        ipdr_df[ipdr_df["total_mb"] >= threshold]
        .sort_values("total_mb", ascending=False)
        .reset_index(drop=True)
    )

    return {
        "by_protocol": by_protocol.round(2),
        "by_source_ip": by_source_ip.round(2),
        "by_destination_ip": by_destination_ip.round(2),
        "by_hour": by_hour.round(2),
        "by_day": by_day.round(2),
        "high_volume_sessions": high_vol,
    }


def build_combined_timeline(
    cdr_df: pd.DataFrame,
    ipdr_df: pd.DataFrame,
    target: str | None = None,
    subscriber_id: str | None = None,
    event_types: Iterable[str] | None = None,
    date_range: tuple[date, date] | list[date] | date | None = None,
    ascending: bool = False,
) -> pd.DataFrame:
    """Build a unified chronological timeline across valid CDR and IPDR records.

    Correlates records only when identifiers and timestamps are valid. Does not infer
    causality from overlapping timestamps alone.
    """
    columns = [
        "event_time",
        "event_type",
        "record_id",
        "source_dataset",
        "entity",
        "detail_tag",
        "metric_value",
        "description",
    ]

    frames: list[pd.DataFrame] = []
    allowed_types = set(event_types) if event_types is not None else {"CDR Call", "IPDR Session"}

    start_d, end_d = _normalize_date_bounds(date_range)

    if "CDR Call" in allowed_types and not cdr_df.empty:
        c_df = get_target_cdr(cdr_df, target)
        c_df = c_df.dropna(subset=["timestamp"])
        if start_d and end_d:
            c_df = c_df[(c_df["timestamp"].dt.date >= start_d) & (c_df["timestamp"].dt.date <= end_d)]
        if not c_df.empty:
            c_events = pd.DataFrame(
                {
                    "event_time": c_df["timestamp"],
                    "event_type": "CDR Call",
                    "record_id": c_df["record_id"].astype(str),
                    "source_dataset": "CDR",
                    "entity": target if target else c_df["caller"].astype(str),
                    "detail_tag": c_df["target_direction"].astype(str) + " / " + c_df["status"].astype(str),
                    "metric_value": c_df["duration_seconds"].astype(float).round(1).astype(str) + " s",
                    "description": c_df.apply(
                        lambda r: (
                            f"{r['target_direction']} call: {r['caller']} -> {r['receiver']} "
                            f"({int(r['duration_seconds'])}s, {r['status']})"
                        ),
                        axis=1,
                    ),
                }
            )
            frames.append(c_events)

    if "IPDR Session" in allowed_types and not ipdr_df.empty and (subscriber_id or not target):
        i_df = ipdr_df.copy()
        if subscriber_id:
            i_df = i_df[i_df["subscriber_id"].astype(str) == subscriber_id]
        i_df = i_df.dropna(subset=["start_time"])
        if start_d and end_d:
            i_df = i_df[(i_df["start_time"].dt.date >= start_d) & (i_df["start_time"].dt.date <= end_d)]
        if not i_df.empty:
            i_events = pd.DataFrame(
                {
                    "event_time": i_df["start_time"],
                    "event_type": "IPDR Session",
                    "record_id": i_df["session_id"].astype(str),
                    "source_dataset": "IPDR",
                    "entity": i_df["subscriber_id"].astype(str),
                    "detail_tag": i_df["protocol"].astype(str),
                    "metric_value": i_df["total_mb"].astype(float).round(2).astype(str) + " MB",
                    "description": i_df.apply(
                        lambda r: (
                            f"{r['protocol']} session [{r['subscriber_id']}]: "
                            f"{r['source_ip']} -> {r['destination_ip']} "
                            f"({r['total_mb']:.2f} MB, {r['duration_minutes']:.1f} min)"
                        ),
                        axis=1,
                    ),
                }
            )
            frames.append(i_events)

    if not frames:
        return pd.DataFrame(columns=columns)

    timeline = pd.concat(frames, ignore_index=True)
    timeline = timeline.sort_values("event_time", ascending=ascending).reset_index(drop=True)
    return timeline

