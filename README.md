# TelecomTrace — CDR & IPDR Intelligence Investigation Workbench

[![CI](https://github.com/SachiPrasad/CDR-AND-IPDR-ANALYSIS/actions/workflows/ci.yml/badge.svg)](https://github.com/SachiPrasad/CDR-AND-IPDR-ANALYSIS/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.38%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e.svg)](LICENSE)

**TelecomTrace** is an interactive cybersecurity and telecom intelligence analytics workbench built with **Streamlit**, **Plotly**, **NetworkX**, **scikit-learn**, and **FPDF2** for exploring **synthetic** Call Detail Records (CDR) and Internet Protocol Detail Records (IPDR).

It is engineered for academic and cybersecurity demonstrations—showcasing evidence-led link analysis, chronological event reconstruction, explainable anomaly detection, and downloadable investigation dossiers without using real personal telecom data.

---

## Architecture

```mermaid
flowchart LR
    A["CSV Ingestion & Validation\n(src/data_loader.py)"] --> B["CDR & IPDR Analytics\n(src/analytics.py)"]
    A --> C["Communication Graph\n(src/network.py / NetworkX)"]
    A --> D["Explainable Anomaly Engine\n(src/anomaly.py / Isolation Forest)"]
    B --> E["Combined Chronological Timeline"]
    B --> F["Investigation Report Builder\n(src/report.py / FPDF2 + Markdown)"]
    C --> G["SOC Streamlit UI\n(app.py + src/ui.py)"]
    D --> F
    E --> F
    F --> G
```

---

## Key Capabilities

- **Cybersecurity SOC Interface:** Dark navy/charcoal theme, sidebar module navigation, custom KPI cards, unified Plotly charts, data hygiene alerts, and intentional empty states.
- **Demo Mode & Safe CSV Ingestion:** Launches immediately with built-in synthetic datasets (`data/sample_cdr.csv`, `data/sample_ipdr.csv`), validates uploaded UTF-8 CSVs (missing columns, invalid timestamps, negative values, duplicates), and provides a one-click **Restore Sample Datasets** control.
- **CDR Analysis:** Target-relative incoming/outgoing call stats, unique contacts, total/average call duration, missed/failed counts, contact ranking, hourly/daily communication trends, search, sortable table, and CSV export.
- **IPDR Analysis:** Session frequency, duration metrics, upload/download/total MB, source/destination IP breakdowns, protocol analysis, high-volume session identification, hourly/daily usage, search, and CSV export.
- **Communication Network Graph:** Interactive NetworkX + Plotly graph with `Target Ego Network` and `Full Dataset (Highlight Target)` scopes, selectable layouts (`Spring`, `Kamada-Kawai`, `Circular`), call-frequency edge weights, activity-scaled node sizes, and hover telemetry.
- **Combined CDR/IPDR Timeline:** Chronological event merging with event-type, sort-order, date, and text filters, record-ID traceability, and correlation guardrails.
- **Explainable Anomaly Detection:** Statistical baseline thresholds (long calls, daily call bursts, repeated short/missed calls, high-volume sessions, unusual/burst session durations) combined with `IsolationForest` outlier scoring—using non-accusatory review labels (`Flagged for review`, `Unusual pattern`, `Requires analyst review`).
- **Investigation Report & Evidence Exports:** Downloadable **PDF** dossier (`fpdf2`), **Markdown** report rendered from `templates/investigation_report.md`, and filtered **CSV** evidence exports.

---

## Project Structure

```text
CDR-AND-IPDR-ANALYSIS/
├── .devcontainer/
│   └── devcontainer.json               # Codespaces / Dev Container config
├── .github/workflows/
│   └── ci.yml                          # Automated pytest CI workflow
├── app.py                              # Streamlit SOC entry point
├── RUN_DEMO.bat                        # One-click Windows launcher
├── requirements.txt                    # Python dependencies
├── LICENSE                             # MIT License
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
Double-click `RUN_DEMO.bat` inside the extracted project folder. It installs dependencies if needed and opens TelecomTrace at `http://localhost:8501`.

### Option 2: PowerShell / Terminal
```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

### Run Automated Tests
```powershell
python -m pytest -v
```

---

## CSV Schema Reference (Custom Uploads)

- **Required CDR Columns:** `caller, receiver, timestamp, duration_seconds, call_type, status`  
  *(Optional retained: `record_id, cell_id, imei, imsi, subscriber_id`)*
- **Required IPDR Columns:** `subscriber_id, start_time, end_time, source_ip, destination_ip, protocol, upload_mb, download_mb`  
  *(Optional retained: `session_id, source_port, destination_port`)*
- **Synthetic Demo Mapping:** Phone suffixes `01`–`15` map to `SUB001`–`SUB015` solely for demonstration. Custom datasets can include a `subscriber_id` column in CDR or use the sidebar's **Mapped IPDR Subscriber** selector.

---

## Analytical Scope & Limitations

- Uses local **synthetic** datasets only; there is no connection to any live telecom network or operator system.
- Communication graph links and centrality metrics describe recorded metadata and **do not** establish real-world identity, relationship intent, or guilt.
- IPDR metadata does not contain message payload or browsing content; IP addresses may be shared behind carrier-grade NAT (CGNAT).
- Chronological proximity on the combined timeline does **not** prove causal linkage between a call and an IP session.
- Anomaly flags (`Flagged for review`, `Unusual pattern`, `Requires analyst review`) are decision-support prompts requiring human analyst verification.
