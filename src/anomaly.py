"""Explainable statistical and Isolation Forest anomaly detection for TelecomTrace."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler


FLAG_COLUMNS = [
    "severity",
    "status_label",
    "source",
    "rule_name",
    "reason",
    "timestamp",
    "record_id",
    "entity",
    "relevant_value",
    "threshold_used",
]


def detect_anomalies(
    cdr_df: pd.DataFrame,
    ipdr_df: pd.DataFrame,
    target: str | None = None,
    subscriber_id: str | None = None,
    scope: str = "Selected Target",
    use_isolation_forest: bool = True,
    contamination: float = 0.06,
) -> pd.DataFrame:
    """Run explainable statistical rules and optional Isolation Forest baseline scoring.

    Models and baseline statistics are computed across the full loaded datasets so thresholds
    reflect normal dataset behavior, then results are filtered to the requested scope.
    """
    flags: list[dict[str, object]] = []

    if not cdr_df.empty:
        flags.extend(_detect_cdr_statistical(cdr_df))
        if use_isolation_forest and len(cdr_df) >= 20:
            flags.extend(_detect_cdr_isolation_forest(cdr_df, contamination=contamination))

    if not ipdr_df.empty:
        flags.extend(_detect_ipdr_statistical(ipdr_df))
        if use_isolation_forest and len(ipdr_df) >= 20:
            flags.extend(_detect_ipdr_isolation_forest(ipdr_df, contamination=contamination))

    if not flags:
        return pd.DataFrame(columns=FLAG_COLUMNS)

    flags_df = pd.DataFrame(flags, columns=FLAG_COLUMNS)

    if scope == "Selected Target" and target:
        allowed_entities = {target}
        if subscriber_id:
            allowed_entities.add(subscriber_id)

        # Keep flags where entity matches target/subscriber OR record involves target
        target_cdr_ids = set(
            cdr_df.loc[
                (cdr_df["caller"].astype(str) == target) | (cdr_df["receiver"].astype(str) == target),
                "record_id",
            ].astype(str)
        )
        target_ipdr_ids = (
            set(ipdr_df.loc[ipdr_df["subscriber_id"].astype(str) == subscriber_id, "session_id"].astype(str))
            if subscriber_id and not ipdr_df.empty
            else set()
        )
        allowed_records = target_cdr_ids | target_ipdr_ids
        flags_df = flags_df[
            flags_df["entity"].astype(str).isin(allowed_entities)
            | flags_df["record_id"].astype(str).isin(allowed_records)
        ].copy()

    if flags_df.empty:
        return pd.DataFrame(columns=FLAG_COLUMNS)

    severity_rank = {"High": 0, "Medium": 1, "Low": 2}
    flags_df["_sev_rank"] = flags_df["severity"].map(severity_rank).fillna(3)
    flags_df = (
        flags_df.sort_values(["_sev_rank", "timestamp"], ascending=[True, False])
        .drop(columns=["_sev_rank"])
        .reset_index(drop=True)
    )
    return flags_df


def _detect_cdr_statistical(cdr_df: pd.DataFrame) -> list[dict[str, object]]:
    flags: list[dict[str, object]] = []

    # 1. Unusually long calls vs dataset baseline
    answered = cdr_df[cdr_df["duration_seconds"] > 0]
    if not answered.empty:
        mean_dur = float(answered["duration_seconds"].mean())
        std_dur = float(answered["duration_seconds"].std() or 0.0)
        q75 = float(answered["duration_seconds"].quantile(0.75))
        q25 = float(answered["duration_seconds"].quantile(0.25))
        iqr_upper = q75 + 1.5 * (q75 - q25)
        long_thresh = round(max(480.0, min(mean_dur + 2.0 * std_dur, iqr_upper * 1.15)), 1)

        long_calls = answered[answered["duration_seconds"] > long_thresh]
        for _, r in long_calls.iterrows():
            dur = float(r["duration_seconds"])
            severity = "High" if dur >= long_thresh * 1.25 else "Medium"
            flags.append(
                {
                    "severity": severity,
                    "status_label": "Flagged for review",
                    "source": "CDR",
                    "rule_name": "Unusually Long Call Duration",
                    "reason": (
                        f"Call duration ({dur:.0f}s) exceeds dataset baseline "
                        f"(mean {mean_dur:.0f}s, std {std_dur:.0f}s)."
                    ),
                    "timestamp": r["timestamp"],
                    "record_id": str(r["record_id"]),
                    "entity": str(r["caller"]),
                    "relevant_value": f"{dur:.0f} s",
                    "threshold_used": f"> {long_thresh:.1f} s",
                }
            )

    # 2. Unusually frequent calls (daily volume spike per identifier)
    caller_daily = (
        cdr_df.assign(call_date=cdr_df["timestamp"].dt.date)
        .groupby(["caller", "call_date"], as_index=False)
        .agg(
            call_count=("record_id", "count"),
            first_ts=("timestamp", "max"),
            sample_record=("record_id", "first"),
        )
    )
    if not caller_daily.empty:
        daily_mean = float(caller_daily["call_count"].mean())
        daily_std = float(caller_daily["call_count"].std() or 0.0)
        daily_thresh = max(4, int(np.ceil(daily_mean + 2.0 * daily_std)))
        burst_days = caller_daily[caller_daily["call_count"] >= daily_thresh]
        for _, r in burst_days.iterrows():
            cnt = int(r["call_count"])
            flags.append(
                {
                    "severity": "High" if cnt >= daily_thresh + 2 else "Medium",
                    "status_label": "Unusual pattern",
                    "source": "CDR",
                    "rule_name": "Unusually Frequent Daily Calls",
                    "reason": (
                        f"Identifier {r['caller']} initiated {cnt} calls on {r['call_date']}, "
                        f"above dataset daily baseline (mean {daily_mean:.1f}/day)."
                    ),
                    "timestamp": r["first_ts"],
                    "record_id": str(r["sample_record"]),
                    "entity": str(r["caller"]),
                    "relevant_value": f"{cnt} calls/day",
                    "threshold_used": f">= {daily_thresh} calls/day",
                }
            )

    # 3. Repeated short / missed calls between same pair
    short_calls = cdr_df[cdr_df["duration_seconds"] <= 15].copy()
    if not short_calls.empty:
        pair_short = (
            short_calls.groupby(["caller", "receiver"], as_index=False)
            .agg(
                short_count=("record_id", "count"),
                latest_ts=("timestamp", "max"),
                latest_record=("record_id", "first"),
            )
        )
        short_thresh = 3
        repeated = pair_short[pair_short["short_count"] >= short_thresh]
        for _, r in repeated.iterrows():
            cnt = int(r["short_count"])
            flags.append(
                {
                    "severity": "Medium" if cnt >= 4 else "Low",
                    "status_label": "Requires analyst review",
                    "source": "CDR",
                    "rule_name": "Repeated Short / Missed Calls",
                    "reason": (
                        f"{cnt} short or missed call attempts (<=15s) recorded from "
                        f"{r['caller']} to {r['receiver']}."
                    ),
                    "timestamp": r["latest_ts"],
                    "record_id": str(r["latest_record"]),
                    "entity": str(r["caller"]),
                    "relevant_value": f"{cnt} short calls",
                    "threshold_used": f">= {short_thresh} calls <= 15 s",
                }
            )

    return flags


def _detect_ipdr_statistical(ipdr_df: pd.DataFrame) -> list[dict[str, object]]:
    flags: list[dict[str, object]] = []

    # 4. High-volume data sessions
    q95_vol = float(ipdr_df["total_mb"].quantile(0.95))
    q99_vol = float(ipdr_df["total_mb"].quantile(0.99))
    vol_thresh = round(max(150.0, q95_vol), 1)
    high_vol = ipdr_df[ipdr_df["total_mb"] > vol_thresh]
    for _, r in high_vol.iterrows():
        vol = float(r["total_mb"])
        flags.append(
            {
                "severity": "High" if vol >= max(300.0, q99_vol) else "Medium",
                "status_label": "Flagged for review",
                "source": "IPDR",
                "rule_name": "High-Volume Data Session",
                "reason": (
                    f"Session transferred {vol:.1f} MB ({r['upload_mb']:.1f} MB up / "
                    f"{r['download_mb']:.1f} MB down) to {r['destination_ip']}."
                ),
                "timestamp": r["start_time"],
                "record_id": str(r["session_id"]),
                "entity": str(r["subscriber_id"]),
                "relevant_value": f"{vol:.1f} MB",
                "threshold_used": f"> {vol_thresh:.1f} MB (95th pct baseline)",
            }
        )

    # 5. Unusual session duration (extreme long or high-volume short burst)
    mean_dur = float(ipdr_df["duration_minutes"].mean())
    std_dur = float(ipdr_df["duration_minutes"].std() or 0.0)
    q95_dur = float(ipdr_df["duration_minutes"].quantile(0.95))
    dur_thresh = round(max(112.0, min(mean_dur + 2.0 * std_dur, q95_dur)), 1)

    long_sessions = ipdr_df[ipdr_df["duration_minutes"] > dur_thresh]
    for _, r in long_sessions.iterrows():
        dur = float(r["duration_minutes"])
        flags.append(
            {
                "severity": "Low",
                "status_label": "Unusual pattern",
                "source": "IPDR",
                "rule_name": "Unusual Session Duration",
                "reason": (
                    f"Session remained active for {dur:.1f} minutes, exceeding the "
                    f"dataset 95th percentile duration ({q95_dur:.1f} min)."
                ),
                "timestamp": r["start_time"],
                "record_id": str(r["session_id"]),
                "entity": str(r["subscriber_id"]),
                "relevant_value": f"{dur:.1f} min",
                "threshold_used": f"> {dur_thresh:.1f} min",
            }
        )

    burst_sessions = ipdr_df[(ipdr_df["duration_minutes"] <= 5.0) & (ipdr_df["total_mb"] >= 50.0)]
    for _, r in burst_sessions.iterrows():
        flags.append(
            {
                "severity": "Medium",
                "status_label": "Requires analyst review",
                "source": "IPDR",
                "rule_name": "Short-Duration High-Throughput Session",
                "reason": (
                    f"Transferred {r['total_mb']:.1f} MB in only {r['duration_minutes']:.1f} minutes "
                    f"over {r['protocol']}."
                ),
                "timestamp": r["start_time"],
                "record_id": str(r["session_id"]),
                "entity": str(r["subscriber_id"]),
                "relevant_value": f"{r['total_mb']:.1f} MB / {r['duration_minutes']:.1f} min",
                "threshold_used": "<= 5.0 min & >= 50.0 MB",
            }
        )

    return flags


def _detect_cdr_isolation_forest(cdr_df: pd.DataFrame, contamination: float) -> list[dict[str, object]]:
    df = cdr_df.copy()
    df["hour"] = df["timestamp"].dt.hour
    daily_counts = (
        df.assign(d=df["timestamp"].dt.date)
        .groupby(["caller", "d"])["record_id"]
        .transform("count")
    )
    df["caller_daily_calls"] = daily_counts
    df["is_missed"] = (df["duration_seconds"] <= 0).astype(float)

    features = ["duration_seconds", "hour", "caller_daily_calls", "is_missed"]
    X = StandardScaler().fit_transform(df[features].astype(float))
    model = IsolationForest(contamination=contamination, random_state=42, n_estimators=150)
    preds = model.fit_predict(X)
    scores = model.decision_function(X)

    medians = df[features].median()
    stds = df[features].std().replace(0, 1.0)
    z_df = ((df[features] - medians) / stds).abs()

    flags: list[dict[str, object]] = []
    for idx, pred in enumerate(preds):
        if pred != -1:
            continue
        row = df.iloc[idx]
        top_feat = str(z_df.iloc[idx].idxmax())
        z_val = float(z_df.iloc[idx][top_feat])
        score = float(scores[idx])
        flags.append(
            {
                "severity": "Medium" if score < -0.08 else "Low",
                "status_label": "Requires analyst review",
                "source": "CDR (ML Baseline)",
                "rule_name": "Isolation Forest CDR Outlier",
                "reason": (
                    f"Multivariate call profile differs from dataset baseline; largest deviation "
                    f"in {top_feat} ({row[top_feat]:.1f}, z={z_val:.1f})."
                ),
                "timestamp": row["timestamp"],
                "record_id": str(row["record_id"]),
                "entity": str(row["caller"]),
                "relevant_value": f"score {score:.3f}",
                "threshold_used": f"IF score < 0 (contamination={contamination:.2f})",
            }
        )
    return flags


def _detect_ipdr_isolation_forest(ipdr_df: pd.DataFrame, contamination: float) -> list[dict[str, object]]:
    df = ipdr_df.copy()
    df["hour"] = df["start_time"].dt.hour
    df["upload_ratio"] = np.where(df["total_mb"] > 0, df["upload_mb"] / df["total_mb"], 0.0)

    features = ["upload_mb", "download_mb", "duration_minutes", "hour", "upload_ratio"]
    X = StandardScaler().fit_transform(df[features].astype(float))
    model = IsolationForest(contamination=contamination, random_state=42, n_estimators=150)
    preds = model.fit_predict(X)
    scores = model.decision_function(X)

    medians = df[features].median()
    stds = df[features].std().replace(0, 1.0)
    z_df = ((df[features] - medians) / stds).abs()

    flags: list[dict[str, object]] = []
    for idx, pred in enumerate(preds):
        if pred != -1:
            continue
        row = df.iloc[idx]
        top_feat = str(z_df.iloc[idx].idxmax())
        z_val = float(z_df.iloc[idx][top_feat])
        score = float(scores[idx])
        flags.append(
            {
                "severity": "Medium" if score < -0.08 else "Low",
                "status_label": "Requires analyst review",
                "source": "IPDR (ML Baseline)",
                "rule_name": "Isolation Forest IPDR Outlier",
                "reason": (
                    f"Session behavior deviates from dataset baseline; primary divergence "
                    f"in {top_feat} ({row[top_feat]:.2f}, z={z_val:.1f})."
                ),
                "timestamp": row["start_time"],
                "record_id": str(row["session_id"]),
                "entity": str(row["subscriber_id"]),
                "relevant_value": f"score {score:.3f}",
                "threshold_used": f"IF score < 0 (contamination={contamination:.2f})",
            }
        )
    return flags

