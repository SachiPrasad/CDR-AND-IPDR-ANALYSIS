# TelecomTrace — CDR & IPDR Intelligence Investigation Workbench

**TelecomTrace** is an interactive cybersecurity and telecom analytics prototype built with Streamlit, Plotly, NetworkX, scikit-learn, and FPDF2 for exploring **synthetic** Call Detail Records (CDR) and Internet Protocol Detail Records (IPDR).

It is designed for academic working-model demonstrations, illustrating evidence-led link analysis, timeline reconstruction, explainable anomaly detection, and investigation dossier generation without exposing personal telecom data.

---

## Features

- **Cybersecurity SOC Interface:** Dark navy/charcoal theme, sidebar module navigation, KPI cards, unified Plotly charts, data hygiene alerts, and empty/loading states.
- **Demo Mode & Custom CSV Ingestion:** Launches immediately with synthetic sample datasets (`data/sample_cdr.csv`, `data/sample_ipdr.csv`), supports custom UTF-8 CSV uploads with schema/timestamp/duplicate validation, and includes a working **Restore Sample Datasets** control.
- **CDR Analysis:** Outgoing/incoming call statistics, unique contacts, total & average call duration, missed/failed counts, contact ranking, hourly/daily communication trends, search, sortable record table, and CSV export.
- **IPDR Analysis:** Session frequency, total/average duration, upload/download volume, source/destination IP analysis, protocol breakdown, high-volume session detection, hourly/daily usage, search, and CSV export.
- **Communication Network Graph:** Interactive NetworkX + Plotly graph with target ego-network or full-dataset view, selectable layouts, edge weights by call frequency, node sizes by activity, hover telemetry, and explicit analytical disclaimers.
- **Combined CDR/IPDR Timeline:** Chronological event merging with event-type/date/search filters, full record-ID traceability, and strict correlation guardrails.
- **Explainable Anomaly Detection:** Statistical baseline thresholds (IQR/Z-score/burst/short-call rules) combined with `IsolationForest` outlier scoring, reporting Severity, Status Label (`Flagged for review`, `Unusual pattern`, `Requires analyst review`), Rule Name, Reason, Timestamp, Record ID, Relevant Value, and Threshold Used.
- **Investigation Report & Exports:** Downloadable **PDF** dossier (`fpdf2`), **Markdown** report rendered from `templates/investigation_report.md`, and filtered **CSV** exports.

---

## Project Structure

```text
TelecomTrace_Working_Model/
├── app.py                              # Streamlit SOC entry point
├── RUN_DEMO.bat                        # One-click Windows launcher
├── requirements.txt                    # Python dependencies
├── README.md                           # Documentation
├── data/
│   ├── sample_cdr.csv                  # Synthetic CDR dataset (345 records)
│   └── sample_ipdr.csv                 # Synthetic IPDR dataset (420 sessions)
├── src/
│   ├── __init__.py
│   ├── analytics.py                    # CDR, IPDR & combined timeline logic
│   ├── anomaly.py                      # Statistical + Isolation Forest rules
│   ├── data_loader.py                  # Safe CSV ingestion & validation
│   ├── network.py                      # NetworkX graph & Plotly renderer
│   ├── report.py                       # PDF & Markdown dossier builder
│   └── ui.py                           # SOC dark theme & reusable UI cards
├── templates/
│   └── investigation_report.md         # Markdown investigation report template
└── tests/
    └── test_telecomtrace.py            # Automated pytest verification suite
```

---

## Quick Start on Windows

### Option 1: One-Click Launcher
Double-click `RUN_DEMO.bat` inside the project folder. It installs required packages if needed and opens TelecomTrace in your browser at `http://localhost:8501`.

### Option 2: PowerShell / Terminal
1. Install **Python 3.10+** (tested on Python 3.13).
2. Open PowerShell in `TelecomTrace_Working_Model`:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

3. Open `http://localhost:8501` in your browser.

---

## Running Automated Tests

```powershell
python -m pytest -v
```

---

## CSV Schema Reference (Custom Uploads)

### Required CDR Columns
`caller, receiver, timestamp, duration_seconds, call_type, status`  
Optional columns retained: `record_id, cell_id, imei, imsi, subscriber_id`

### Required IPDR Columns
`subscriber_id, start_time, end_time, source_ip, destination_ip, protocol, upload_mb, download_mb`  
Optional columns retained: `session_id, source_port, destination_port`

### Synthetic Demo Mapping
The built-in synthetic datasets map phone number suffixes `01` through `15` (e.g., `9000000001`) to subscriber IDs `SUB001` through `SUB015` solely for demonstration. Custom datasets can include a `subscriber_id` column in CDR or use the sidebar's **Mapped IPDR Subscriber** selector.

---

## Analytical Scope & Limitations

- Uses local **synthetic** datasets only; there is no connection to any live telecom network or operator system.
- Communication graph links and centrality metrics describe recorded metadata and **do not** establish real-world identity, relationship intent, or guilt.
- IPDR metadata does not contain message payload or browsing content; IP addresses may be shared behind carrier-grade NAT (CGNAT).
- Chronological proximity on the combined timeline does **not** prove causal linkage between a call and an IP session.
- Anomaly flags (`Flagged for review`, `Unusual pattern`, `Requires analyst review`) are decision-support prompts requiring human analyst verification.
