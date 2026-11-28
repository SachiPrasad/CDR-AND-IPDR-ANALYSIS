"""Cybersecurity SOC / Telecom Intelligence UI styling and reusable components."""

from __future__ import annotations

import html
import plotly.graph_objects as go
import streamlit as st

SOC_COLORWAY = ["#38bdf8", "#818cf8", "#34d399", "#fbbf24", "#f87171", "#22d3ee"]


def inject_soc_theme() -> None:
    """Inject cohesive dark navy/charcoal SOC styling for TelecomTrace."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');

        html, body, [class*="css"] {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        }
        code, pre, .mono {
            font-family: 'JetBrains Mono', Consolas, monospace;
        }
        .stApp {
            background: radial-gradient(circle at 15% 10%, #111c33 0%, #090f1d 55%, #070b15 100%);
            color: #e2e8f0;
        }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0d1526 0%, #09101e 100%);
            border-right: 1px solid #1e293b;
        }
        [data-testid="stSidebar"] .stMarkdown p,
        [data-testid="stSidebar"] label {
            color: #cbd5e1 !important;
        }
        h1, h2, h3, h4 {
            color: #f1f5f9 !important;
            letter-spacing: -0.015em;
        }
        .soc-header-bar {
            background: linear-gradient(135deg, rgba(15, 23, 42, 0.92), rgba(17, 30, 54, 0.88));
            border: 1px solid #1e3a5f;
            border-left: 4px solid #38bdf8;
            border-radius: 12px;
            padding: 16px 20px;
            margin-bottom: 16px;
            box-shadow: 0 8px 24px rgba(2, 6, 23, 0.45);
        }
        .soc-header-title {
            font-size: 1.45rem;
            font-weight: 700;
            color: #f8fafc;
            margin: 0;
        }
        .soc-header-sub {
            font-size: 0.88rem;
            color: #94a3b8;
            margin-top: 4px;
        }
        .soc-badge {
            display: inline-block;
            padding: 2px 9px;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 600;
            letter-spacing: 0.04em;
            text-transform: uppercase;
            margin-right: 6px;
        }
        .badge-demo {
            background: rgba(56, 189, 248, 0.14);
            color: #38bdf8;
            border: 1px solid rgba(56, 189, 248, 0.35);
        }
        .badge-custom {
            background: rgba(52, 211, 153, 0.14);
            color: #34d399;
            border: 1px solid rgba(52, 211, 153, 0.35);
        }
        .badge-guard {
            background: rgba(251, 191, 36, 0.12);
            color: #fbbf24;
            border: 1px solid rgba(251, 191, 36, 0.3);
        }
        .kpi-card {
            background: linear-gradient(145deg, #111c33 0%, #0d1628 100%);
            border: 1px solid #1e293b;
            border-top: 2px solid #38bdf8;
            border-radius: 12px;
            padding: 14px 16px;
            min-height: 96px;
            box-shadow: 0 4px 14px rgba(2, 6, 23, 0.35);
        }
        .kpi-label {
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #94a3b8;
            margin-bottom: 6px;
        }
        .kpi-value {
            font-size: 1.55rem;
            font-weight: 700;
            color: #f8fafc;
            line-height: 1.15;
        }
        .kpi-sub {
            font-size: 0.78rem;
            color: #64748b;
            margin-top: 5px;
        }
        .section-heading {
            font-size: 1.05rem;
            font-weight: 600;
            color: #e2e8f0;
            border-bottom: 1px solid #1e293b;
            padding-bottom: 6px;
            margin: 14px 0 12px 0;
        }
        .empty-state {
            background: rgba(15, 23, 42, 0.6);
            border: 1px dashed #334155;
            border-radius: 12px;
            padding: 24px;
            text-align: center;
            color: #94a3b8;
            margin: 10px 0;
        }
        .stButton > button, .stDownloadButton > button {
            border-radius: 8px;
            border: 1px solid #2a3f5f;
            background: #13223b;
            color: #e2e8f0;
            font-weight: 500;
        }
        .stButton > button:hover, .stDownloadButton > button:hover {
            border-color: #38bdf8;
            color: #38bdf8;
        }
        [data-testid="stDataFrame"] {
            border: 1px solid #1e293b;
            border-radius: 10px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, subtitle: str = "", accent: str = "#38bdf8") -> None:
    """Render a styled SOC metric card."""
    safe_label = html.escape(str(label))
    safe_value = html.escape(str(value))
    safe_sub = html.escape(str(subtitle))
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top-color: {accent};">
            <div class="kpi-label">{safe_label}</div>
            <div class="kpi-value">{safe_value}</div>
            <div class="kpi-sub">{safe_sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_section_header(title: str, caption: str = "") -> None:
    """Render a consistent section header with optional muted subtitle."""
    st.markdown(f'<div class="section-heading">{html.escape(title)}</div>', unsafe_allow_html=True)
    if caption:
        st.caption(caption)


def render_empty_state(title: str, message: str) -> None:
    """Render an intentional empty-state card instead of broken widgets."""
    st.markdown(
        f"""
        <div class="empty-state">
            <div style="font-weight:600; color:#cbd5e1; margin-bottom:4px;">{html.escape(title)}</div>
            <div style="font-size:0.86rem;">{html.escape(message)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def style_plotly(fig: go.Figure, height: int = 360) -> go.Figure:
    """Apply consistent dark SOC Plotly styling."""
    fig.update_layout(
        template="plotly_dark",
        height=height,
        colorway=SOC_COLORWAY,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15, 23, 42, 0.45)",
        font=dict(family="Inter, sans-serif", color="#cbd5e1", size=12),
        margin=dict(l=24, r=20, t=46, b=28),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        xaxis=dict(gridcolor="rgba(148, 163, 184, 0.12)", zerolinecolor="rgba(148, 163, 184, 0.15)"),
        yaxis=dict(gridcolor="rgba(148, 163, 184, 0.12)", zerolinecolor="rgba(148, 163, 184, 0.15)"),
    )
    return fig

