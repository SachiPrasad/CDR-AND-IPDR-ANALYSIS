"""Automated verification suite for TelecomTrace."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from src.analytics import (
    build_combined_timeline,
    compute_cdr_summary,
    compute_cdr_trends,
    compute_contact_ranking,
    compute_ipdr_breakdowns,
    compute_ipdr_summary,
    filter_cdr,
    filter_ipdr,
)
from src.anomaly import FLAG_COLUMNS, detect_anomalies
from src.data_loader import (
    DataValidationError,
    get_all_phone_numbers,
    load_datasets,
    resolve_target_subscriber,
    validate_and_clean_cdr,
    validate_and_clean_ipdr,
)
from src.network import build_communication_graph, create_network_figure
from src.report import (
    build_report_context,
    generate_investigation_id,
    generate_pdf_report,
    render_markdown_report,
)

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CDR = ROOT / "data" / "sample_cdr.csv"
SAMPLE_IPDR = ROOT / "data" / "sample_ipdr.csv"


@pytest.fixture(scope="module")
def sample_data():
    return load_datasets(None, None, SAMPLE_CDR, SAMPLE_IPDR)


def test_imports_and_sample_data_loading(sample_data):
    assert len(sample_data.cdr) == 345
    assert len(sample_data.ipdr) == 420
    assert "total_mb" in sample_data.ipdr.columns
    assert "duration_minutes" in sample_data.ipdr.columns
    numbers = get_all_phone_numbers(sample_data.cdr)
    assert "9000000001" in numbers
    assert len(numbers) == 15


def test_target_selection_and_subscriber_mapping(sample_data):
    sub = resolve_target_subscriber("9000000001", sample_data.cdr, sample_data.ipdr)
    assert sub == "SUB001"
    unmapped = resolve_target_subscriber("5551234999", sample_data.cdr, sample_data.ipdr)
    assert unmapped is None

    # Explicit subscriber_id column in custom CDR takes precedence
    custom_cdr = sample_data.cdr.copy()
    custom_cdr["subscriber_id"] = "SUB007"
    assert resolve_target_subscriber("9000000001", custom_cdr, sample_data.ipdr) == "SUB007"


def test_cdr_analysis(sample_data):
    filtered = filter_cdr(sample_data.cdr, target="9000000001")
    summary = compute_cdr_summary(filtered, target="9000000001")
    assert summary["total_calls"] == 61
    assert summary["outgoing_calls"] == 48
    assert summary["incoming_calls"] == 13
    assert summary["unique_contacts"] > 0
    assert summary["total_duration_sec"] > 0

    ranking = compute_contact_ranking(filtered, target="9000000001")
    assert not ranking.empty
    assert list(ranking["rank"]) == list(range(1, len(ranking) + 1))

    hourly, daily = compute_cdr_trends(filtered, target="9000000001")
    assert not hourly.empty
    assert not daily.empty

    # Search filter works cleanly
    search_hits = filter_cdr(sample_data.cdr, target="9000000001", search_query="Missed")
    assert all("missed" in str(s).lower() for s in search_hits["status"])


def test_ipdr_analysis(sample_data):
    sub_ipdr = filter_ipdr(sample_data.ipdr, subscriber_id="SUB001")
    summary = compute_ipdr_summary(sub_ipdr)
    assert summary["total_sessions"] == 25
    assert summary["total_data_mb"] > 0
    assert summary["total_duration_min"] > 0

    bd = compute_ipdr_breakdowns(sample_data.ipdr, high_vol_threshold_mb=200.0)
    assert not bd["by_protocol"].empty
    assert not bd["by_source_ip"].empty
    assert not bd["by_destination_ip"].empty
    assert not bd["high_volume_sessions"].empty
    assert all(bd["high_volume_sessions"]["total_mb"] >= 200.0)


def test_network_graph(sample_data):
    G, node_df, edge_df = build_communication_graph(
        sample_data.cdr, target="9000000001", scope="Target Ego Network"
    )
    assert G.number_of_nodes() > 1
    assert "9000000001" in G.nodes()
    assert not node_df.empty
    assert not edge_df.empty

    fig = create_network_figure(G, target="9000000001", layout_type="Spring (Force-Directed)")
    assert len(fig.data) >= 2

    G_full, _, _ = build_communication_graph(
        sample_data.cdr, target="9000000001", scope="Full Dataset (Highlight Target)"
    )
    assert G_full.number_of_nodes() == 15


def test_combined_timeline(sample_data):
    tl = build_combined_timeline(
        sample_data.cdr,
        sample_data.ipdr,
        target="9000000001",
        subscriber_id="SUB001",
        ascending=True,
    )
    assert len(tl) == 61 + 25
    assert set(tl["event_type"].unique()) == {"CDR Call", "IPDR Session"}
    assert tl["event_time"].is_monotonic_increasing

    # Filtering to CDR only excludes IPDR
    tl_cdr = build_combined_timeline(
        sample_data.cdr,
        sample_data.ipdr,
        target="9000000001",
        subscriber_id="SUB001",
        event_types=["CDR Call"],
    )
    assert set(tl_cdr["event_type"].unique()) == {"CDR Call"}


def test_anomaly_detection(sample_data):
    flags_all = detect_anomalies(sample_data.cdr, sample_data.ipdr, scope="Full Dataset Baseline")
    assert not flags_all.empty
    assert list(flags_all.columns) == FLAG_COLUMNS
    # Ensure non-accusatory review language
    allowed_labels = {"Flagged for review", "Unusual pattern", "Requires analyst review"}
    assert set(flags_all["status_label"].unique()).issubset(allowed_labels)
    assert not flags_all["reason"].str.contains("criminal", case=False).any()

    flags_target = detect_anomalies(
        sample_data.cdr,
        sample_data.ipdr,
        target="9000000001",
        subscriber_id="SUB001",
        scope="Selected Target",
    )
    assert not flags_target.empty


def test_report_and_exports(sample_data):
    target_cdr = filter_cdr(sample_data.cdr, target="9000000001")
    target_ipdr = filter_ipdr(sample_data.ipdr, subscriber_id="SUB001")
    anomalies = detect_anomalies(
        sample_data.cdr, sample_data.ipdr, target="9000000001", subscriber_id="SUB001"
    )
    timeline = build_combined_timeline(
        sample_data.cdr, sample_data.ipdr, target="9000000001", subscriber_id="SUB001"
    )
    ctx = build_report_context(
        investigation_id=generate_investigation_id("9000000001"),
        target_phone="9000000001",
        subscriber_id="SUB001",
        date_range_label="2026-11-01 to 2026-11-27",
        cdr_source="sample_cdr.csv (Demo)",
        ipdr_source="sample_ipdr.csv (Demo)",
        cdr_dataset_rows=len(sample_data.cdr),
        ipdr_dataset_rows=len(sample_data.ipdr),
        cdr_summary=compute_cdr_summary(target_cdr, target="9000000001"),
        ipdr_summary=compute_ipdr_summary(target_ipdr),
        top_contacts=compute_contact_ranking(target_cdr, target="9000000001"),
        anomalies=anomalies,
        timeline=timeline,
    )

    md = render_markdown_report(ctx)
    assert ctx.investigation_id in md
    assert "9000000001" in md
    assert "SUB001" in md
    assert "Analytical Scope & Limitations" in md

    pdf_bytes = generate_pdf_report(ctx)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1500

    csv_bytes = target_cdr.to_csv(index=False).encode("utf-8")
    assert b"caller,receiver" in csv_bytes


def test_malformed_and_missing_data_handling():
    # Missing required columns
    bad_cdr = pd.DataFrame({"caller": ["9000000001"], "timestamp": ["2026-11-01 10:00:00"]})
    with pytest.raises(DataValidationError, match="missing required column"):
        validate_and_clean_cdr(bad_cdr)

    bad_ipdr = pd.DataFrame({"subscriber_id": ["SUB001"]})
    with pytest.raises(DataValidationError, match="missing required column"):
        validate_and_clean_ipdr(bad_ipdr)

    # Empty CSV buffer
    empty_buf = io.BytesIO(b"")
    with pytest.raises(DataValidationError):
        load_datasets(empty_buf, None, SAMPLE_CDR, SAMPLE_IPDR)

    # Invalid timestamps, negative durations, and duplicates are cleaned safely
    dirty_cdr = pd.DataFrame(
        {
            "caller": ["9000000001", "9000000001", "9000000001", "9000000002"],
            "receiver": ["9000000002", "9000000002", "9000000002", "9000000001"],
            "timestamp": ["2026-11-01 10:00:00", "2026-11-01 10:00:00", "not-a-date", "2026-11-01 11:00:00"],
            "duration_seconds": ["-15", "-15", "30", "bad"],
            "call_type": ["Outgoing", "Outgoing", "Outgoing", None],
            "status": ["Answered", "Answered", "Answered", "Missed"],
        }
    )
    cleaned_cdr, warnings, stats = validate_and_clean_cdr(dirty_cdr)
    assert len(cleaned_cdr) == 2
    assert stats["cdr_duplicates_removed"] == 1
    assert stats["cdr_dropped_invalid"] == 1
    assert (cleaned_cdr["duration_seconds"] >= 0).all()
    assert len(warnings) >= 3

    dirty_ipdr = pd.DataFrame(
        {
            "subscriber_id": ["SUB001", "SUB001", "SUB002"],
            "start_time": ["2026-11-01 12:00:00", "2026-11-01 12:00:00", "bad-time"],
            "end_time": ["2026-11-01 11:00:00", "2026-11-01 11:00:00", "2026-11-01 13:00:00"],
            "source_ip": ["10.0.0.1", "10.0.0.1", "10.0.0.2"],
            "destination_ip": ["198.51.100.1", "198.51.100.1", "198.51.100.2"],
            "protocol": ["tcp", "tcp", "udp"],
            "upload_mb": ["-5", "-5", "10"],
            "download_mb": ["20", "20", "bad"],
        }
    )
    cleaned_ipdr, ip_warnings, ip_stats = validate_and_clean_ipdr(dirty_ipdr)
    assert len(cleaned_ipdr) == 1
    assert ip_stats["ipdr_duplicates_removed"] == 1
    assert ip_stats["ipdr_dropped_invalid"] == 1
    assert cleaned_ipdr.iloc[0]["duration_seconds"] == 0.0
    assert cleaned_ipdr.iloc[0]["upload_mb"] == 0.0
    assert len(ip_warnings) >= 3


def test_streamlit_app_renders_all_pages():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25)
    at.run()
    assert not at.exception

    pages = [
        "CDR Analysis",
        "IPDR Analysis",
        "Contact Network",
        "Combined Timeline",
        "Anomaly Detection",
        "Investigation Report",
    ]
    for p in pages:
        at.sidebar.radio[0].set_value(p).run()
        assert not at.exception, f"Exception while rendering page '{p}': {at.exception}"

