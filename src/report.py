"""Investigation report builder (Markdown template + PDF export via fpdf2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import uuid

from fpdf import FPDF, XPos, YPos
import pandas as pd

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "investigation_report.md"

LIMITATIONS_LIST = [
    "All included sample datasets are synthetic and designed solely for academic demonstration.",
    "Communication links and IPDR sessions describe recorded metadata only; they do not establish real-world identity, intent, or guilt.",
    "IP/session records do not contain message payload or browsing content and may be shared across NAT/CGNAT subscribers.",
    "Combined timeline ordering reflects chronological timestamps only; matching timestamps alone do not prove causal linkage.",
    "Statistical thresholds and Isolation Forest scores highlight unusual patterns that require independent analyst verification.",
]


@dataclass
class ReportContext:
    """Structured investigation findings compiled for PDF and Markdown rendering."""

    investigation_id: str
    generated_at: str
    target_phone: str
    subscriber_id: str
    date_range: str
    cdr_source: str
    ipdr_source: str
    cdr_dataset_rows: int
    ipdr_dataset_rows: int
    cdr_summary: dict
    ipdr_summary: dict
    top_contacts: pd.DataFrame
    anomalies: pd.DataFrame
    timeline: pd.DataFrame


def generate_investigation_id(target_phone: str | None = None) -> str:
    """Create a traceable, deterministic-prefix investigation reference ID."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    suffix = uuid.uuid4().hex[:5].upper()
    tag = target_phone[-4:] if target_phone and len(target_phone) >= 4 else "ALL"
    return f"TT-{stamp}-{tag}-{suffix}"


def _ascii_safe(text: object) -> str:
    """Normalize text for built-in Helvetica PDF rendering."""
    s = str(text)
    replacements = {
        "→": "->",
        "↔": "<->",
        "—": "-",
        "–": "-",
        "•": "*",
        "’": "'",
        "“": '"',
        "”": '"',
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    return s.encode("latin-1", "replace").decode("latin-1")


def build_report_context(
    investigation_id: str,
    target_phone: str,
    subscriber_id: str | None,
    date_range_label: str,
    cdr_source: str,
    ipdr_source: str,
    cdr_dataset_rows: int,
    ipdr_dataset_rows: int,
    cdr_summary: dict,
    ipdr_summary: dict,
    top_contacts: pd.DataFrame,
    anomalies: pd.DataFrame,
    timeline: pd.DataFrame,
) -> ReportContext:
    return ReportContext(
        investigation_id=investigation_id,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        target_phone=target_phone or "All Identifiers",
        subscriber_id=subscriber_id or "Not Mapped",
        date_range=date_range_label,
        cdr_source=cdr_source,
        ipdr_source=ipdr_source,
        cdr_dataset_rows=cdr_dataset_rows,
        ipdr_dataset_rows=ipdr_dataset_rows,
        cdr_summary=cdr_summary,
        ipdr_summary=ipdr_summary,
        top_contacts=top_contacts,
        anomalies=anomalies,
        timeline=timeline,
    )


def render_markdown_report(ctx: ReportContext) -> str:
    """Render a structured Markdown investigation report using the report template."""
    if TEMPLATE_PATH.exists():
        template = TEMPLATE_PATH.read_text(encoding="utf-8")
    else:
        template = (
            "# TelecomTrace Investigation Report\n"
            "ID: {investigation_id}\nGenerated: {generated_at}\n"
            "Target: {target_phone}\nSubscriber: {subscriber_id}\nRange: {date_range}\n"
        )

    if ctx.top_contacts.empty:
        contacts_md = "_No contact records observed in the selected scope._"
    else:
        lines = ["| Rank | Contact | Calls | Out | In | Missed | Duration (s) |", "|---:|---|---:|---:|---:|---:|---:|"]
        for _, r in ctx.top_contacts.head(10).iterrows():
            lines.append(
                f"| {int(r['rank'])} | {r['contact']} | {int(r['total_calls'])} | "
                f"{int(r['outgoing'])} | {int(r['incoming'])} | {int(r['missed'])} | {r['total_duration_sec']:.0f} |"
            )
        contacts_md = "\n".join(lines)

    if ctx.anomalies.empty:
        anomalies_md = "_No records exceeded anomaly thresholds in the selected scope._"
    else:
        lines = [
            f"Total flagged items for analyst review: **{len(ctx.anomalies)}**\n",
            "| Severity | Status | Rule | Record ID | Value | Threshold |",
            "|---|---|---|---|---|---|",
        ]
        for _, r in ctx.anomalies.head(20).iterrows():
            lines.append(
                f"| {r['severity']} | {r['status_label']} | {r['rule_name']} | "
                f"{r['record_id']} | {r['relevant_value']} | {r['threshold_used']} |"
            )
        anomalies_md = "\n".join(lines)

    if ctx.timeline.empty:
        timeline_md = "_No timeline events recorded in the selected scope._"
    else:
        cdr_events = int((ctx.timeline["event_type"] == "CDR Call").sum())
        ipdr_events = int((ctx.timeline["event_type"] == "IPDR Session").sum())
        earliest = ctx.timeline["event_time"].min()
        latest = ctx.timeline["event_time"].max()
        lines = [
            f"- **Total Timeline Events:** {len(ctx.timeline)} ({cdr_events} CDR Call, {ipdr_events} IPDR Session)",
            f"- **Observed Window:** {earliest} to {latest}\n",
            "| Timestamp | Type | Record ID | Summary |",
            "|---|---|---|---|",
        ]
        for _, r in ctx.timeline.head(15).iterrows():
            lines.append(f"| {r['event_time']} | {r['event_type']} | {r['record_id']} | {r['description']} |")
        timeline_md = "\n".join(lines)

    limitations_md = "\n".join(f"- {item}" for item in LIMITATIONS_LIST)

    return template.format(
        investigation_id=ctx.investigation_id,
        generated_at=ctx.generated_at,
        target_phone=ctx.target_phone,
        subscriber_id=ctx.subscriber_id,
        date_range=ctx.date_range,
        cdr_source=ctx.cdr_source,
        cdr_total_rows=f"{ctx.cdr_dataset_rows:,}",
        ipdr_source=ctx.ipdr_source,
        ipdr_total_rows=f"{ctx.ipdr_dataset_rows:,}",
        cdr_total_calls=f"{ctx.cdr_summary.get('total_calls', 0):,}",
        cdr_outgoing=f"{ctx.cdr_summary.get('outgoing_calls', 0):,}",
        cdr_incoming=f"{ctx.cdr_summary.get('incoming_calls', 0):,}",
        cdr_unique_contacts=f"{ctx.cdr_summary.get('unique_contacts', 0):,}",
        cdr_total_min=f"{ctx.cdr_summary.get('total_duration_sec', 0.0) / 60.0:,.1f}",
        cdr_avg_sec=f"{ctx.cdr_summary.get('avg_duration_sec', 0.0):,.1f}",
        cdr_missed_calls=f"{ctx.cdr_summary.get('missed_failed_calls', 0):,}",
        cdr_peak_hour=ctx.cdr_summary.get("peak_hour", "N/A"),
        ipdr_total_sessions=f"{ctx.ipdr_summary.get('total_sessions', 0):,}",
        ipdr_total_min=f"{ctx.ipdr_summary.get('total_duration_min', 0.0):,.1f}",
        ipdr_avg_min=f"{ctx.ipdr_summary.get('avg_duration_min', 0.0):,.1f}",
        ipdr_upload_mb=f"{ctx.ipdr_summary.get('total_upload_mb', 0.0):,.2f}",
        ipdr_download_mb=f"{ctx.ipdr_summary.get('total_download_mb', 0.0):,.2f}",
        ipdr_total_mb=f"{ctx.ipdr_summary.get('total_data_mb', 0.0):,.2f}",
        ipdr_src_ips=f"{ctx.ipdr_summary.get('unique_source_ips', 0):,}",
        ipdr_dst_ips=f"{ctx.ipdr_summary.get('unique_destination_ips', 0):,}",
        ipdr_top_protocol=ctx.ipdr_summary.get("top_protocol", "N/A"),
        ipdr_high_vol_count=f"{ctx.ipdr_summary.get('high_volume_sessions', 0):,}",
        ipdr_high_vol_thresh=f"{ctx.ipdr_summary.get('high_volume_threshold_mb', 150.0):,.1f}",
        top_contacts_section=contacts_md,
        anomalies_section=anomalies_md,
        timeline_section=timeline_md,
        limitations_section=limitations_md,
    )


class _InvestigationPDF(FPDF):
    def header(self) -> None:
        self.set_fill_color(11, 18, 32)
        self.rect(0, 0, 210, 22, "F")
        self.set_xy(12, 6)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(56, 189, 248)
        self.cell(
            0,
            6,
            "TelecomTrace | CDR & IPDR Intelligence Investigation Report",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        self.set_x(12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(148, 163, 184)
        self.cell(
            0,
            5,
            "Analytical Prototype - Synthetic Data Only - Evidence-Led Analyst Review",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        self.ln(6)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 8, f"TelecomTrace Investigation Dossier | Page {self.page_no()}/{{nb}}", align="C")

    def section_title(self, title: str) -> None:
        self.ln(3)
        self.set_x(self.l_margin)
        self.set_font("Helvetica", "B", 11)
        self.set_text_color(15, 23, 42)
        self.set_fill_color(226, 232, 240)
        self.cell(
            self.epw,
            7,
            f"  {_ascii_safe(title)}",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            fill=True,
        )
        self.ln(1.5)

    def key_value_line(self, key: str, value: object) -> None:
        self.set_x(self.l_margin)
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(30, 41, 59)
        self.cell(52, 5.5, _ascii_safe(f"{key}:"), new_x=XPos.RIGHT, new_y=YPos.TOP)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(51, 65, 85)
        self.multi_cell(
            self.epw - 52,
            5.5,
            _ascii_safe(value),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )


def generate_pdf_report(ctx: ReportContext) -> bytes:
    """Compile a clean multi-section investigation dossier as PDF bytes."""
    pdf = _InvestigationPDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Case Metadata
    pdf.section_title("1. Investigation Metadata & Dataset Summary")
    pdf.key_value_line("Investigation ID", ctx.investigation_id)
    pdf.key_value_line("Generated Timestamp", ctx.generated_at)
    pdf.key_value_line("Selected Target (CDR)", ctx.target_phone)
    pdf.key_value_line("Mapped Subscriber (IPDR)", ctx.subscriber_id)
    pdf.key_value_line("Date Range", ctx.date_range)
    pdf.key_value_line("CDR Dataset", f"{ctx.cdr_source} ({ctx.cdr_dataset_rows:,} valid records)")
    pdf.key_value_line("IPDR Dataset", f"{ctx.ipdr_source} ({ctx.ipdr_dataset_rows:,} valid sessions)")

    # CDR Findings
    pdf.section_title("2. CDR Findings (Target Scope)")
    cs = ctx.cdr_summary
    pdf.key_value_line("Total Calls", f"{cs.get('total_calls', 0):,} (Outgoing: {cs.get('outgoing_calls', 0):,} | Incoming: {cs.get('incoming_calls', 0):,})")
    pdf.key_value_line("Unique Contacts", f"{cs.get('unique_contacts', 0):,}")
    pdf.key_value_line("Call Duration", f"{cs.get('total_duration_sec', 0.0) / 60.0:,.1f} min total | {cs.get('avg_duration_sec', 0.0):,.1f} sec avg")
    pdf.key_value_line("Missed / Zero-Dur Calls", f"{cs.get('missed_failed_calls', 0):,}")
    pdf.key_value_line("Peak Call Hour", cs.get("peak_hour", "N/A"))

    # IPDR Findings
    pdf.section_title("3. IPDR Findings (Target Scope)")
    ip = ctx.ipdr_summary
    pdf.key_value_line("Total Sessions", f"{ip.get('total_sessions', 0):,}")
    pdf.key_value_line("Session Duration", f"{ip.get('total_duration_min', 0.0):,.1f} min total | {ip.get('avg_duration_min', 0.0):,.1f} min avg")
    pdf.key_value_line(
        "Data Transfer Volume",
        f"{ip.get('total_data_mb', 0.0):,.2f} MB total (Up: {ip.get('total_upload_mb', 0.0):,.2f} MB | Down: {ip.get('total_download_mb', 0.0):,.2f} MB)",
    )
    pdf.key_value_line("Unique IP Endpoints", f"Source IPs: {ip.get('unique_source_ips', 0):,} | Destination IPs: {ip.get('unique_destination_ips', 0):,}")
    pdf.key_value_line("Top Protocol", ip.get("top_protocol", "N/A"))
    pdf.key_value_line(
        "High-Volume Sessions",
        f"{ip.get('high_volume_sessions', 0):,} (>= {ip.get('high_volume_threshold_mb', 150.0):,.1f} MB)",
    )

    # Top Contacts
    pdf.section_title("4. Top Contacts Ranking")
    if ctx.top_contacts.empty:
        pdf.set_font("Helvetica", "I", 9)
        pdf.cell(0, 6, "No contact records observed for this target.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(15, 23, 42)
        headers = [("Rank", 14), ("Contact", 44), ("Total", 20), ("Out", 18), ("In", 18), ("Missed", 20), ("Duration(s)", 30)]
        for h, w in headers:
            pdf.cell(w, 6, h, border=1, new_x=XPos.RIGHT, new_y=YPos.TOP)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(51, 65, 85)
        for _, r in ctx.top_contacts.head(10).iterrows():
            pdf.set_x(pdf.l_margin)
            pdf.cell(14, 5.5, str(int(r["rank"])), border=1, new_x=XPos.RIGHT, new_y=YPos.TOP)
            pdf.cell(44, 5.5, _ascii_safe(r["contact"]), border=1, new_x=XPos.RIGHT, new_y=YPos.TOP)
            pdf.cell(20, 5.5, str(int(r["total_calls"])), border=1, new_x=XPos.RIGHT, new_y=YPos.TOP)
            pdf.cell(18, 5.5, str(int(r["outgoing"])), border=1, new_x=XPos.RIGHT, new_y=YPos.TOP)
            pdf.cell(18, 5.5, str(int(r["incoming"])), border=1, new_x=XPos.RIGHT, new_y=YPos.TOP)
            pdf.cell(20, 5.5, str(int(r["missed"])), border=1, new_x=XPos.RIGHT, new_y=YPos.TOP)
            pdf.cell(30, 5.5, f"{r['total_duration_sec']:.0f}", border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # Anomaly Findings
    pdf.section_title("5. Anomaly Findings (Analyst Review Required)")
    if ctx.anomalies.empty:
        pdf.set_font("Helvetica", "I", 9)
        pdf.cell(0, 6, "No records exceeded statistical or Isolation Forest thresholds.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(51, 65, 85)
        pdf.cell(0, 5.5, f"Total items flagged for review: {len(ctx.anomalies)} (showing up to 15)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)
        for _, r in ctx.anomalies.head(15).iterrows():
            line = (
                f"[{r['severity']} | {r['status_label']}] {r['rule_name']} | "
                f"ID: {r['record_id']} | Time: {r['timestamp']} | "
                f"Val: {r['relevant_value']} (Thresh: {r['threshold_used']}) - {r['reason']}"
            )
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "", 8.2)
            pdf.multi_cell(pdf.epw, 4.6, _ascii_safe(line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(0.6)

    # Timeline Summary
    pdf.section_title("6. Combined CDR/IPDR Timeline Summary")
    if ctx.timeline.empty:
        pdf.set_font("Helvetica", "I", 9)
        pdf.cell(0, 6, "No timeline events recorded in the selected scope.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        cdr_cnt = int((ctx.timeline["event_type"] == "CDR Call").sum())
        ipdr_cnt = int((ctx.timeline["event_type"] == "IPDR Session").sum())
        pdf.key_value_line("Total Timeline Events", f"{len(ctx.timeline):,} ({cdr_cnt:,} CDR Call | {ipdr_cnt:,} IPDR Session)")
        pdf.key_value_line("Chronological Span", f"{ctx.timeline['event_time'].min()} to {ctx.timeline['event_time'].max()}")
        pdf.ln(1)
        pdf.set_font("Helvetica", "", 8.2)
        for _, r in ctx.timeline.head(12).iterrows():
            line = f"{r['event_time']} | {r['event_type']} | {r['record_id']} | {r['description']}"
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(pdf.epw, 4.5, _ascii_safe(line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # Limitations
    pdf.section_title("7. Analytical Scope & Limitations")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(51, 65, 85)
    for item in LIMITATIONS_LIST:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 4.8, _ascii_safe(f"* {item}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    return bytes(pdf.output())

