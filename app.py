"""TelecomTrace — CDR & IPDR Intelligence Investigation Working Model."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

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
from src.anomaly import detect_anomalies
from src.data_loader import (
    DataValidationError,
    get_all_phone_numbers,
    load_datasets,
    resolve_target_subscriber,
)
from src.network import build_communication_graph, create_network_figure
from src.report import (
    build_report_context,
    generate_investigation_id,
    generate_pdf_report,
    render_markdown_report,
)
from src.ui import (
    inject_soc_theme,
    render_empty_state,
    render_kpi_card,
    render_section_header,
    style_plotly,
)

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SAMPLE_CDR_PATH = DATA_DIR / "sample_cdr.csv"
SAMPLE_IPDR_PATH = DATA_DIR / "sample_ipdr.csv"

NAV_PAGES = [
    "Overview",
    "CDR Analysis",
    "IPDR Analysis",
    "Contact Network",
    "Combined Timeline",
    "Anomaly Detection",
    "Investigation Report",
]

st.set_page_config(
    page_title="TelecomTrace | CDR & IPDR Intelligence",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="expanded",
)
inject_soc_theme()


def _init_session_state() -> None:
    if "uploader_nonce" not in st.session_state:
        st.session_state["uploader_nonce"] = 0
    if "demo_mode" not in st.session_state:
        st.session_state["demo_mode"] = True
    if "investigation_id" not in st.session_state:
        st.session_state["investigation_id"] = generate_investigation_id("9000000001")


def _reset_to_sample_data() -> None:
    st.session_state["uploader_nonce"] += 1
    st.session_state["demo_mode"] = True
    st.rerun()


_init_session_state()

# ---------------------------------------------------------------------------
# Sidebar: Navigation, Data Ingestion & Investigation Scope
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 📡 TelecomTrace")
    st.caption("SOC Telecom Intelligence Workbench")

    page = st.radio("Investigation Module", NAV_PAGES, key="nav_page")
    st.divider()

    st.markdown("### Data Source")
    demo_mode = st.toggle(
        "Demo Mode (Built-in Synthetic Data)",
        value=st.session_state["demo_mode"],
        help="Run immediately using built-in synthetic CDR & IPDR datasets without uploading files.",
    )
    st.session_state["demo_mode"] = demo_mode

    nonce = st.session_state["uploader_nonce"]
    cdr_upload = None
    ipdr_upload = None
    if not demo_mode:
        cdr_upload = st.file_uploader(
            "Upload CDR CSV (optional)",
            type=["csv"],
            key=f"cdr_upload_{nonce}",
            help="Required: caller, receiver, timestamp, duration_seconds, call_type, status",
        )
        ipdr_upload = st.file_uploader(
            "Upload IPDR CSV (optional)",
            type=["csv"],
            key=f"ipdr_upload_{nonce}",
            help="Required: subscriber_id, start_time, end_time, source_ip, destination_ip, protocol, upload_mb, download_mb",
        )

    if st.button("↻ Restore Sample Datasets", width="stretch"):
        _reset_to_sample_data()

# Load & validate datasets safely
try:
    with st.spinner("Validating and indexing CDR/IPDR datasets..."):
        data = load_datasets(cdr_upload, ipdr_upload, SAMPLE_CDR_PATH, SAMPLE_IPDR_PATH)
except DataValidationError as exc:
    st.error(f"Dataset validation error: {exc}")
    st.info("Verify CSV headers and formats, or click 'Restore Sample Datasets' in the sidebar.")
    st.stop()
except Exception:
    st.error("Unable to load the selected dataset. Please verify the CSV file or restore sample data.")
    st.stop()

cdr_df = data.cdr
ipdr_df = data.ipdr

all_numbers = get_all_phone_numbers(cdr_df)
if not all_numbers:
    st.error("No valid phone identifiers found in the CDR dataset.")
    st.stop()

default_idx = all_numbers.index("9000000001") if "9000000001" in all_numbers else 0

with st.sidebar:
    st.divider()
    st.markdown("### Target & Scope")
    target_phone = st.selectbox("Focus Phone Number", all_numbers, index=default_idx, key="target_phone")

    auto_sub = resolve_target_subscriber(target_phone, cdr_df, ipdr_df)
    available_subs = ["Auto / Unmapped"] + sorted(ipdr_df["subscriber_id"].astype(str).unique().tolist())
    sub_default_idx = available_subs.index(auto_sub) if auto_sub in available_subs else 0
    selected_sub_choice = st.selectbox(
        "Mapped IPDR Subscriber",
        available_subs,
        index=sub_default_idx,
        help="Synthetic demo maps phone suffixes 01-15 to SUB001-SUB015. Override manually if needed.",
    )
    target_sub = None if selected_sub_choice == "Auto / Unmapped" else selected_sub_choice

    min_dt = min(cdr_df["timestamp"].min().date(), ipdr_df["start_time"].min().date())
    max_dt = max(cdr_df["timestamp"].max().date(), ipdr_df["end_time"].max().date())
    global_dates = st.date_input(
        "Analysis Date Range",
        value=(min_dt, max_dt),
        min_value=min_dt,
        max_value=max_dt,
        key="global_date_range",
    )

    if data.warnings:
        with st.expander(f"Data Hygiene Notices ({len(data.warnings)})", expanded=False):
            for w in data.warnings:
                st.caption(f"• {w}")

# Format global date bounds for display & filtering
if isinstance(global_dates, (tuple, list)) and len(global_dates) == 2:
    date_start, date_end = global_dates[0], global_dates[1]
elif isinstance(global_dates, (tuple, list)) and len(global_dates) == 1:
    date_start = date_end = global_dates[0]
elif isinstance(global_dates, date):
    date_start = date_end = global_dates
else:
    date_start, date_end = min_dt, max_dt

date_range_tuple = (date_start, date_end)
date_range_label = f"{date_start} to {date_end}"

# Precompute scoped slices used across pages
target_cdr = filter_cdr(cdr_df, target=target_phone, date_range=date_range_tuple)
target_ipdr = (
    filter_ipdr(ipdr_df, subscriber_id=target_sub, date_range=date_range_tuple)
    if target_sub
    else ipdr_df.iloc[0:0].copy()
)

cdr_summary = compute_cdr_summary(target_cdr, target=target_phone)
ipdr_summary = compute_ipdr_summary(target_ipdr)
contact_ranking = compute_contact_ranking(target_cdr, target=target_phone)

is_demo_active = cdr_upload is None and ipdr_upload is None
source_badge = (
    '<span class="soc-badge badge-demo">Synthetic Demo Data</span>'
    if is_demo_active
    else '<span class="soc-badge badge-custom">Custom CSV Loaded</span>'
)

# Top SOC Banner
st.markdown(
    f"""
    <div class="soc-header-bar">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
            <div>
                <div class="soc-header-title">📡 TelecomTrace — Telecom Intelligence Workbench</div>
                <div class="soc-header-sub">
                    Focus Target: <span class="mono" style="color:#38bdf8;font-weight:600;">{target_phone}</span>
                    &nbsp;|&nbsp; IPDR Subscriber: <span class="mono" style="color:#818cf8;font-weight:600;">{target_sub or 'Unmapped'}</span>
                    &nbsp;|&nbsp; Window: <span class="mono">{date_range_label}</span>
                </div>
            </div>
            <div>
                {source_badge}
                <span class="soc-badge badge-guard">Evidence-Led · Analyst Review</span>
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


# ===========================================================================
# PAGE 1: OVERVIEW
# ===========================================================================
if page == "Overview":
    anomalies_overview = detect_anomalies(
        cdr_df, ipdr_df, target=target_phone, subscriber_id=target_sub, scope="Selected Target"
    )

    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        render_kpi_card(
            "Target Call Records",
            f"{cdr_summary['total_calls']:,}",
            f"Out: {cdr_summary['outgoing_calls']} | In: {cdr_summary['incoming_calls']}",
            "#38bdf8",
        )
    with k2:
        render_kpi_card(
            "Unique Contacts",
            f"{cdr_summary['unique_contacts']:,}",
            f"Peak Hour: {cdr_summary['peak_hour']}",
            "#818cf8",
        )
    with k3:
        render_kpi_card(
            "Total Call Duration",
            f"{cdr_summary['total_duration_sec'] / 60.0:,.1f} min",
            f"Avg: {cdr_summary['avg_duration_sec']:,.1f} s | Missed: {cdr_summary['missed_failed_calls']}",
            "#34d399",
        )
    with k4:
        render_kpi_card(
            "IPDR Data Sessions",
            f"{ipdr_summary['total_sessions']:,}",
            f"Top Protocol: {ipdr_summary['top_protocol']}",
            "#fbbf24",
        )
    with k5:
        render_kpi_card(
            "Total IPDR Volume",
            f"{ipdr_summary['total_data_mb']:,.1f} MB",
            f"Up: {ipdr_summary['total_upload_mb']:,.1f} | Down: {ipdr_summary['total_download_mb']:,.1f}",
            "#22d3ee",
        )

    st.markdown("<br>", unsafe_allow_html=True)
    col_l, col_r = st.columns(2)

    with col_l:
        render_section_header("Hourly Call Activity", "Incoming vs. outgoing call frequency by hour of day")
        hourly_cdr, _ = compute_cdr_trends(target_cdr, target=target_phone)
        if not hourly_cdr.empty:
            fig_hr = px.bar(
                hourly_cdr,
                x="hour",
                y="calls",
                color="target_direction",
                barmode="stack",
                labels={"hour": "Hour of Day (0-23)", "calls": "Call Count", "target_direction": "Direction"},
                color_discrete_map={"Outgoing": "#38bdf8", "Incoming": "#818cf8"},
            )
            fig_hr.update_xaxes(dtick=2)
            st.plotly_chart(style_plotly(fig_hr, 340), width="stretch")
        else:
            render_empty_state("No CDR Activity", "No call records found for the selected target and date window.")

    with col_r:
        render_section_header("Daily IPDR Data Usage", "Upload and download volume across active dates")
        ipdr_bd = compute_ipdr_breakdowns(target_ipdr)
        if not ipdr_bd["by_day"].empty:
            day_melt = ipdr_bd["by_day"].melt(
                id_vars="date", value_vars=["upload_mb", "download_mb"], var_name="direction", value_name="mb"
            )
            day_melt["direction"] = day_melt["direction"].map({"upload_mb": "Upload (MB)", "download_mb": "Download (MB)"})
            fig_ip = px.area(
                day_melt,
                x="date",
                y="mb",
                color="direction",
                labels={"date": "Date", "mb": "Volume (MB)", "direction": "Traffic"},
                color_discrete_map={"Upload (MB)": "#fbbf24", "Download (MB)": "#38bdf8"},
            )
            st.plotly_chart(style_plotly(fig_ip, 340), width="stretch")
        else:
            render_empty_state("No IPDR Sessions", "No IPDR sessions mapped to this target in the selected window.")

    col_b1, col_b2 = st.columns([1.1, 1.0])
    with col_b1:
        render_section_header("Top Frequent Contacts", "Ranked by total call volume with direction breakdown")
        if not contact_ranking.empty:
            st.dataframe(contact_ranking.head(10), width="stretch", hide_index=True)
        else:
            render_empty_state("No Contacts Found", "Adjust the date range or focus target.")

    with col_b2:
        render_section_header("Items Flagged for Analyst Review", "Rule-based & Isolation Forest baseline flags")
        if not anomalies_overview.empty:
            st.dataframe(
                anomalies_overview[["severity", "status_label", "rule_name", "record_id", "relevant_value"]].head(10),
                width="stretch",
                hide_index=True,
            )
        else:
            render_empty_state("No Flags Triggered", "All records for this target fall within baseline thresholds.")


# ===========================================================================
# PAGE 2: CDR ANALYSIS
# ===========================================================================
elif page == "CDR Analysis":
    render_section_header("Call Detail Record (CDR) Analysis", "Search, filter, rank contacts, and inspect communication patterns")

    f1, f2, f3 = st.columns([1.2, 1.0, 1.6])
    with f1:
        direction_opt = st.selectbox(
            "Call Direction",
            ["All records", "Outgoing (made by target)", "Incoming (received by target)"],
        )
    with f2:
        statuses = ["All statuses"] + sorted(cdr_df["status"].astype(str).unique().tolist())
        status_opt = st.selectbox("Call Status", statuses)
    with f3:
        cdr_search = st.text_input("Search Number / Record ID / Cell / IMEI", placeholder="e.g. 9000000008, CELL_101, CDR0018")

    cdr_filtered = filter_cdr(
        cdr_df,
        target=target_phone,
        date_range=date_range_tuple,
        direction=direction_opt,
        status_filter=status_opt,
        search_query=cdr_search,
    )
    f_summary = compute_cdr_summary(cdr_filtered, target=target_phone)

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Filtered Calls", f"{f_summary['total_calls']:,}", f"Out {f_summary['outgoing_calls']} / In {f_summary['incoming_calls']}", "#38bdf8")
    with c2:
        render_kpi_card("Unique Contacts", f"{f_summary['unique_contacts']:,}", f"Peak: {f_summary['peak_hour']}", "#818cf8")
    with c3:
        render_kpi_card("Total Duration", f"{f_summary['total_duration_sec'] / 60.0:,.1f} min", f"{f_summary['total_duration_sec']:,.0f} sec", "#34d399")
    with c4:
        render_kpi_card("Avg Duration", f"{f_summary['avg_duration_sec']:,.1f} s", f"Answered: {f_summary['answered_calls']:,}", "#22d3ee")
    with c5:
        render_kpi_card("Missed / Failed", f"{f_summary['missed_failed_calls']:,}", "Zero-duration or missed", "#f87171")

    st.markdown("<br>", unsafe_allow_html=True)
    if cdr_filtered.empty:
        render_empty_state("No Matching CDR Records", "Broaden your search query, status filter, or date window.")
    else:
        hourly_f, daily_f = compute_cdr_trends(cdr_filtered, target=target_phone)
        g1, g2 = st.columns(2)
        with g1:
            fig_h = px.bar(
                hourly_f,
                x="hour",
                y="calls",
                color="target_direction",
                barmode="group",
                title="Hourly Communication Distribution",
                labels={"hour": "Hour", "calls": "Calls", "target_direction": "Direction"},
                color_discrete_map={"Outgoing": "#38bdf8", "Incoming": "#818cf8"},
            )
            fig_h.update_xaxes(dtick=2)
            st.plotly_chart(style_plotly(fig_h, 330), width="stretch")
        with g2:
            fig_d = px.line(
                daily_f,
                x="date",
                y="calls",
                color="target_direction",
                markers=True,
                title="Daily Call Trend",
                labels={"date": "Date", "calls": "Calls", "target_direction": "Direction"},
                color_discrete_map={"Outgoing": "#38bdf8", "Incoming": "#818cf8"},
            )
            st.plotly_chart(style_plotly(fig_d, 330), width="stretch")

        ranked = compute_contact_ranking(cdr_filtered, target=target_phone)
        r1, r2 = st.columns([1.0, 1.3])
        with r1:
            fig_top = px.bar(
                ranked.head(10).sort_values("total_calls", ascending=True),
                x="total_calls",
                y="contact",
                orientation="h",
                title="Top 10 Frequent Contacts",
                labels={"total_calls": "Recorded Calls", "contact": "Contact"},
                color="total_duration_sec",
                color_continuous_scale="Blues",
            )
            st.plotly_chart(style_plotly(fig_top, 340), width="stretch")
        with r2:
            render_section_header("Contact Ranking Table")
            st.dataframe(ranked, width="stretch", hide_index=True, height=310)

        render_section_header("Filtered CDR Records", f"Showing {len(cdr_filtered):,} sortable record(s)")
        st.dataframe(cdr_filtered, width="stretch", hide_index=True)
        st.download_button(
            "⬇ Export Filtered CDR (CSV)",
            cdr_filtered.to_csv(index=False).encode("utf-8"),
            file_name=f"telecomtrace_cdr_{target_phone}.csv",
            mime="text/csv",
        )


# ===========================================================================
# PAGE 3: IPDR ANALYSIS
# ===========================================================================
elif page == "IPDR Analysis":
    render_section_header(
        "Internet Protocol Detail Record (IPDR) Analysis",
        "Inspect session frequency, bandwidth volume, endpoints, protocols, and high-volume bursts",
    )

    ip_c1, ip_c2, ip_c3, ip_c4 = st.columns([1.0, 1.2, 0.9, 1.3])
    with ip_c1:
        ipdr_scope = st.radio(
            "Dataset Scope",
            ["Mapped Target Subscriber", "All Subscribers"],
            horizontal=False,
        )
    with ip_c2:
        avail_protos = sorted(ipdr_df["protocol"].astype(str).unique().tolist())
        sel_protos = st.multiselect("Protocols", avail_protos, default=avail_protos)
    with ip_c3:
        min_mb_filter = st.number_input("Min Volume (MB)", min_value=0.0, value=0.0, step=10.0)
    with ip_c4:
        ipdr_search = st.text_input("Search IP / Port / Session ID", placeholder="e.g. 203.0.113.45, 443, IPDR0028")

    active_sub = target_sub if ipdr_scope == "Mapped Target Subscriber" else None
    if ipdr_scope == "Mapped Target Subscriber" and not target_sub:
        render_empty_state(
            "No Subscriber Mapped to Target",
            "Select a mapped IPDR subscriber in the sidebar or switch scope to 'All Subscribers'.",
        )
    else:
        ipdr_filtered = filter_ipdr(
            ipdr_df,
            subscriber_id=active_sub,
            date_range=date_range_tuple,
            protocols=sel_protos,
            search_query=ipdr_search,
            min_total_mb=float(min_mb_filter),
        )
        hi_thresh = max(150.0, float(ipdr_df["total_mb"].quantile(0.90))) if not ipdr_df.empty else 150.0
        ip_sum = compute_ipdr_summary(ipdr_filtered, high_vol_threshold_mb=hi_thresh)

        m1, m2, m3, m4, m5 = st.columns(5)
        with m1:
            render_kpi_card("Total Sessions", f"{ip_sum['total_sessions']:,}", f"High-Vol (>={hi_thresh:.0f} MB): {ip_sum['high_volume_sessions']}", "#38bdf8")
        with m2:
            render_kpi_card("Total Duration", f"{ip_sum['total_duration_min']:,.1f} min", f"Avg: {ip_sum['avg_duration_min']:,.1f} min/sess", "#818cf8")
        with m3:
            render_kpi_card("Total Data Usage", f"{ip_sum['total_data_mb']:,.1f} MB", f"Avg: {ip_sum['avg_session_mb']:,.1f} MB/sess", "#34d399")
        with m4:
            render_kpi_card("Upload / Download", f"{ip_sum['total_upload_mb']:,.1f} / {ip_sum['total_download_mb']:,.1f}", "Megabytes transferred", "#fbbf24")
        with m5:
            render_kpi_card("IP Endpoints", f"{ip_sum['unique_source_ips']} src / {ip_sum['unique_destination_ips']} dst", f"Top Protocol: {ip_sum['top_protocol']}", "#22d3ee")

        st.markdown("<br>", unsafe_allow_html=True)
        if ipdr_filtered.empty:
            render_empty_state("No Matching IPDR Sessions", "Adjust protocol filters, minimum MB, or date range.")
        else:
            bd = compute_ipdr_breakdowns(ipdr_filtered, high_vol_threshold_mb=hi_thresh)
            p1, p2 = st.columns(2)
            with p1:
                fig_proto = px.pie(
                    bd["by_protocol"],
                    names="protocol",
                    values="total_mb",
                    hole=0.45,
                    title="Data Volume by Protocol (MB)",
                )
                st.plotly_chart(style_plotly(fig_proto, 330), width="stretch")
            with p2:
                fig_hr_ip = px.bar(
                    bd["by_hour"],
                    x="hour",
                    y="total_mb",
                    hover_data=["sessions"],
                    title="Hourly Data Usage & Session Frequency",
                    labels={"hour": "Hour of Day", "total_mb": "Total Volume (MB)"},
                )
                fig_hr_ip.update_xaxes(dtick=2)
                st.plotly_chart(style_plotly(fig_hr_ip, 330), width="stretch")

            p3, p4 = st.columns(2)
            with p3:
                fig_day_ip = px.bar(
                    bd["by_day"],
                    x="date",
                    y=["upload_mb", "download_mb"],
                    title="Daily Upload vs. Download Volume",
                    labels={"date": "Date", "value": "Volume (MB)", "variable": "Direction"},
                )
                st.plotly_chart(style_plotly(fig_day_ip, 330), width="stretch")
            with p4:
                fig_dst = px.bar(
                    bd["by_destination_ip"].head(10).sort_values("total_mb", ascending=True),
                    x="total_mb",
                    y="destination_ip",
                    orientation="h",
                    hover_data=["sessions"],
                    title="Top Destination IPs by Data Volume",
                    labels={"total_mb": "Total Volume (MB)", "destination_ip": "Destination IP"},
                )
                st.plotly_chart(style_plotly(fig_dst, 330), width="stretch")

            t1, t2 = st.columns(2)
            with t1:
                render_section_header("Source IP Activity")
                st.dataframe(bd["by_source_ip"], width="stretch", hide_index=True, height=240)
            with t2:
                render_section_header(f"High-Volume Sessions (>= {hi_thresh:.1f} MB)")
                if not bd["high_volume_sessions"].empty:
                    st.dataframe(
                        bd["high_volume_sessions"][
                            ["session_id", "subscriber_id", "start_time", "destination_ip", "protocol", "total_mb", "duration_minutes"]
                        ],
                        width="stretch",
                        hide_index=True,
                        height=240,
                    )
                else:
                    render_empty_state("No High-Volume Sessions", f"No sessions exceeded {hi_thresh:.1f} MB in this slice.")

            st.caption("Analytical note: IPDR metadata captures session timing, endpoints, and volume only—it does not inspect payload content or prove user identity.")
            render_section_header("Filtered IPDR Sessions", f"Showing {len(ipdr_filtered):,} session(s)")
            st.dataframe(ipdr_filtered, width="stretch", hide_index=True)
            st.download_button(
                "⬇ Export Filtered IPDR (CSV)",
                ipdr_filtered.to_csv(index=False).encode("utf-8"),
                file_name=f"telecomtrace_ipdr_{active_sub or 'all'}.csv",
                mime="text/csv",
            )


# ===========================================================================
# PAGE 4: CONTACT NETWORK
# ===========================================================================
elif page == "Contact Network":
    render_section_header(
        "Communication Network Graph",
        "Interactive link analysis of CDR call records weighted by communication frequency",
    )
    st.info(
        "Analytical Limitation: Nodes represent phone identifiers and edges represent recorded call metadata. "
        "Communication links and centrality metrics do not establish real-world identity, relationship intent, or guilt."
    )

    n1, n2, n3, n4 = st.columns([1.3, 1.2, 0.9, 0.9])
    with n1:
        net_scope = st.selectbox("Graph Scope", ["Target Ego Network", "Full Dataset (Highlight Target)"])
    with n2:
        net_layout = st.selectbox("Graph Layout", ["Spring (Force-Directed)", "Kamada-Kawai", "Circular"])
    with n3:
        min_weight = st.slider("Min Call Weight", min_value=1, max_value=10, value=1)
    with n4:
        max_nodes = st.slider("Max Nodes", min_value=5, max_value=50, value=25)

    date_filtered_cdr = filter_cdr(cdr_df, target=None, date_range=date_range_tuple)
    G, node_stats_df, edge_stats_df = build_communication_graph(
        date_filtered_cdr,
        target=target_phone,
        scope=net_scope,
        min_edge_weight=min_weight,
        max_nodes=max_nodes,
    )

    if G.number_of_nodes() == 0:
        render_empty_state("No Network Links", "No call edges satisfy the selected date window and minimum call weight.")
    else:
        g_k1, g_k2, g_k3, g_k4 = st.columns(4)
        with g_k1:
            render_kpi_card("Graph Nodes", f"{G.number_of_nodes():,}", "Unique identifiers shown", "#38bdf8")
        with g_k2:
            render_kpi_card("Communication Links", f"{G.number_of_edges():,}", f"Min weight >= {min_weight}", "#818cf8")
        with g_k3:
            target_deg = G.degree(target_phone) if target_phone in G else 0
            render_kpi_card("Target Direct Links", f"{target_deg:,}", f"Focus: {target_phone}", "#34d399")
        with g_k4:
            top_pair = f"{edge_stats_df.iloc[0]['node_a']} ↔ {edge_stats_df.iloc[0]['node_b']}"
            render_kpi_card("Strongest Link", f"{int(edge_stats_df.iloc[0]['call_count'])} calls", top_pair, "#fbbf24")

        fig_net = create_network_figure(G, target=target_phone, layout_type=net_layout)
        st.plotly_chart(fig_net, width="stretch")

        tb1, tb2 = st.columns(2)
        with tb1:
            render_section_header("Node Activity & Centrality")
            st.dataframe(node_stats_df, width="stretch", hide_index=True, height=300)
        with tb2:
            render_section_header("Weighted Edge Summary")
            st.dataframe(edge_stats_df, width="stretch", hide_index=True, height=300)

        st.download_button(
            "⬇ Export Network Edges (CSV)",
            edge_stats_df.to_csv(index=False).encode("utf-8"),
            file_name=f"telecomtrace_network_edges_{target_phone}.csv",
            mime="text/csv",
        )


# ===========================================================================
# PAGE 5: COMBINED TIMELINE
# ===========================================================================
elif page == "Combined Timeline":
    render_section_header(
        "CDR + IPDR Combined Chronological Timeline",
        "Unified event sequencing across call records and internet sessions with full record-ID traceability",
    )
    st.info(
        "Correlation Guardrail: Records are merged only where identifiers and timestamps are valid. "
        "Overlapping or proximate timestamps between CDR and IPDR events do not by themselves establish causal connection."
    )

    tl1, tl2, tl3 = st.columns([1.4, 1.0, 1.4])
    with tl1:
        tl_types = st.multiselect(
            "Event Types",
            ["CDR Call", "IPDR Session"],
            default=["CDR Call", "IPDR Session"],
        )
    with tl2:
        tl_order = st.selectbox("Sort Order", ["Newest First", "Oldest First"])
    with tl3:
        tl_search = st.text_input("Filter Timeline (ID, IP, Phone, Protocol)", placeholder="e.g. CDR0018, TCP, 203.0.113")

    timeline_df = build_combined_timeline(
        cdr_df,
        ipdr_df,
        target=target_phone,
        subscriber_id=target_sub,
        event_types=tl_types,
        date_range=date_range_tuple,
        ascending=(tl_order == "Oldest First"),
    )

    if tl_search.strip() and not timeline_df.empty:
        q = tl_search.strip().lower()
        mask = (
            timeline_df["record_id"].str.lower().str.contains(q, regex=False)
            | timeline_df["description"].str.lower().str.contains(q, regex=False)
            | timeline_df["detail_tag"].str.lower().str.contains(q, regex=False)
        )
        timeline_df = timeline_df[mask].reset_index(drop=True)

    if timeline_df.empty:
        render_empty_state("No Timeline Events", "Select at least one event type or verify target mapping and date range.")
    else:
        t_k1, t_k2, t_k3 = st.columns(3)
        with t_k1:
            render_kpi_card("Total Events", f"{len(timeline_df):,}", f"{date_range_label}", "#38bdf8")
        with t_k2:
            render_kpi_card("CDR Call Events", f"{int((timeline_df['event_type'] == 'CDR Call').sum()):,}", f"Phone: {target_phone}", "#818cf8")
        with t_k3:
            render_kpi_card("IPDR Session Events", f"{int((timeline_df['event_type'] == 'IPDR Session').sum()):,}", f"Sub: {target_sub or 'Unmapped'}", "#34d399")

        fig_tl = px.scatter(
            timeline_df,
            x="event_time",
            y="event_type",
            color="event_type",
            hover_data=["record_id", "detail_tag", "metric_value", "description"],
            title="Chronological Event Sequence",
            labels={"event_time": "Timestamp", "event_type": "Event Source"},
            color_discrete_map={"CDR Call": "#38bdf8", "IPDR Session": "#fbbf24"},
        )
        fig_tl.update_traces(marker=dict(size=10, opacity=0.88, line=dict(width=1, color="#0f172a")))
        st.plotly_chart(style_plotly(fig_tl, 320), width="stretch")

        render_section_header("Traceable Event Log")
        st.dataframe(timeline_df, width="stretch", hide_index=True)
        st.download_button(
            "⬇ Export Combined Timeline (CSV)",
            timeline_df.to_csv(index=False).encode("utf-8"),
            file_name=f"telecomtrace_timeline_{target_phone}.csv",
            mime="text/csv",
        )


# ===========================================================================
# PAGE 6: ANOMALY DETECTION
# ===========================================================================
elif page == "Anomaly Detection":
    render_section_header(
        "Explainable Anomaly Detection",
        "Statistical baseline thresholds + Isolation Forest outlier scoring for analyst triage",
    )
    st.warning(
        "Non-Accusatory Review Notice: Flagged records indicate statistical outliers or unusual patterns "
        "('Flagged for review', 'Unusual pattern', 'Requires analyst review'). They are NOT determinations of wrongdoing."
    )

    a1, a2, a3, a4 = st.columns([1.1, 1.0, 1.0, 1.1])
    with a1:
        anom_scope = st.selectbox("Detection Scope", ["Selected Target", "Full Dataset Baseline"])
    with a2:
        use_if = st.toggle("Enable Isolation Forest ML", value=True)
    with a3:
        contam = st.slider("ML Contamination", min_value=0.02, max_value=0.15, value=0.06, step=0.01)
    with a4:
        sev_filter = st.multiselect("Severity Filter", ["High", "Medium", "Low"], default=["High", "Medium", "Low"])

    anomalies_df = detect_anomalies(
        cdr_df,
        ipdr_df,
        target=target_phone,
        subscriber_id=target_sub,
        scope=anom_scope,
        use_isolation_forest=use_if,
        contamination=contam,
    )
    if not anomalies_df.empty and sev_filter:
        anomalies_df = anomalies_df[anomalies_df["severity"].isin(sev_filter)].reset_index(drop=True)

    ak1, ak2, ak3, ak4 = st.columns(4)
    with ak1:
        render_kpi_card("Total Flagged", f"{len(anomalies_df):,}", "Requires analyst review", "#38bdf8")
    with ak2:
        hi_cnt = int((anomalies_df["severity"] == "High").sum()) if not anomalies_df.empty else 0
        render_kpi_card("High Severity", f"{hi_cnt:,}", "Immediate review priority", "#f87171")
    with ak3:
        med_cnt = int((anomalies_df["severity"] == "Medium").sum()) if not anomalies_df.empty else 0
        render_kpi_card("Medium Severity", f"{med_cnt:,}", "Notable baseline deviation", "#fbbf24")
    with ak4:
        low_cnt = int((anomalies_df["severity"] == "Low").sum()) if not anomalies_df.empty else 0
        render_kpi_card("Low Severity", f"{low_cnt:,}", "Informational pattern", "#34d399")

    st.markdown("<br>", unsafe_allow_html=True)
    if anomalies_df.empty:
        render_empty_state("No Records Flagged", "No records exceeded the active statistical or Isolation Forest thresholds.")
    else:
        ac1, ac2 = st.columns(2)
        with ac1:
            rule_counts = (
                anomalies_df.groupby(["rule_name", "severity"], as_index=False)
                .size()
                .rename(columns={"size": "count"})
            )
            fig_rules = px.bar(
                rule_counts,
                x="count",
                y="rule_name",
                color="severity",
                orientation="h",
                title="Flags by Detection Rule & Severity",
                color_discrete_map={"High": "#f87171", "Medium": "#fbbf24", "Low": "#34d399"},
            )
            st.plotly_chart(style_plotly(fig_rules, 330), width="stretch")
        with ac2:
            fig_anom_ts = px.scatter(
                anomalies_df,
                x="timestamp",
                y="rule_name",
                color="severity",
                hover_data=["record_id", "entity", "relevant_value", "threshold_used"],
                title="Flagged Events Over Time",
                color_discrete_map={"High": "#f87171", "Medium": "#fbbf24", "Low": "#34d399"},
            )
            fig_anom_ts.update_traces(marker=dict(size=10))
            st.plotly_chart(style_plotly(fig_anom_ts, 330), width="stretch")

        render_section_header("Explainable Anomaly Review Queue")
        st.dataframe(anomalies_df, width="stretch", hide_index=True)
        st.download_button(
            "⬇ Export Flagged Records (CSV)",
            anomalies_df.to_csv(index=False).encode("utf-8"),
            file_name=f"telecomtrace_anomalies_{target_phone}.csv",
            mime="text/csv",
        )


# ===========================================================================
# PAGE 7: INVESTIGATION REPORT
# ===========================================================================
elif page == "Investigation Report":
    render_section_header(
        "Investigation Dossier & Evidence Export",
        "Generate structured PDF and Markdown investigation reports with reproducible CSV evidence bundles",
    )

    rc1, rc2 = st.columns([2.0, 1.0])
    with rc1:
        inv_id_input = st.text_input("Investigation ID", value=st.session_state["investigation_id"])
        st.session_state["investigation_id"] = inv_id_input.strip() or generate_investigation_id(target_phone)
    with rc2:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("🔄 Generate New Investigation ID", width="stretch"):
            st.session_state["investigation_id"] = generate_investigation_id(target_phone)
            st.rerun()

    rep_anomalies = detect_anomalies(
        cdr_df, ipdr_df, target=target_phone, subscriber_id=target_sub, scope="Selected Target"
    )
    rep_timeline = build_combined_timeline(
        cdr_df, ipdr_df, target=target_phone, subscriber_id=target_sub, date_range=date_range_tuple
    )

    report_ctx = build_report_context(
        investigation_id=st.session_state["investigation_id"],
        target_phone=target_phone,
        subscriber_id=target_sub,
        date_range_label=date_range_label,
        cdr_source=data.cdr_source,
        ipdr_source=data.ipdr_source,
        cdr_dataset_rows=len(cdr_df),
        ipdr_dataset_rows=len(ipdr_df),
        cdr_summary=cdr_summary,
        ipdr_summary=ipdr_summary,
        top_contacts=contact_ranking,
        anomalies=rep_anomalies,
        timeline=rep_timeline,
    )

    md_report = render_markdown_report(report_ctx)
    pdf_bytes = generate_pdf_report(report_ctx)

    dl1, dl2, dl3, dl4 = st.columns(4)
    with dl1:
        st.download_button(
            "📄 Download PDF Report",
            data=pdf_bytes,
            file_name=f"{report_ctx.investigation_id}_report.pdf",
            mime="application/pdf",
            width="stretch",
        )
    with dl2:
        st.download_button(
            "📝 Download Markdown Report",
            data=md_report.encode("utf-8"),
            file_name=f"{report_ctx.investigation_id}_report.md",
            mime="text/markdown",
            width="stretch",
        )
    with dl3:
        st.download_button(
            "⬇ Download Target CDR CSV",
            data=target_cdr.to_csv(index=False).encode("utf-8"),
            file_name=f"{report_ctx.investigation_id}_cdr.csv",
            mime="text/csv",
            width="stretch",
        )
    with dl4:
        st.download_button(
            "⬇ Download Target IPDR CSV",
            data=target_ipdr.to_csv(index=False).encode("utf-8"),
            file_name=f"{report_ctx.investigation_id}_ipdr.csv",
            mime="text/csv",
            width="stretch",
        )

    with st.expander("Live Investigation Report Preview", expanded=True):
        st.markdown(md_report)

st.divider()
st.caption(
    "TelecomTrace Working Model • Synthetic demonstration datasets only • "
    "No live operator access • All automated flags and link metrics require analyst verification."
)
