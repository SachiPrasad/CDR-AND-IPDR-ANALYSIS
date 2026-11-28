# TelecomTrace Investigation Report

- **Investigation ID:** {investigation_id}
- **Report Generated:** {generated_at}
- **Selected Target (CDR):** {target_phone}
- **Mapped Subscriber (IPDR):** {subscriber_id}
- **Analysis Date Range:** {date_range}

---

## 1. Dataset Summary
- **CDR Source:** {cdr_source} ({cdr_total_rows} valid records)
- **IPDR Source:** {ipdr_source} ({ipdr_total_rows} valid sessions)

## 2. CDR Findings (Target Scope)
- **Total Call Records:** {cdr_total_calls} (Outgoing: {cdr_outgoing}, Incoming: {cdr_incoming})
- **Unique Contacts:** {cdr_unique_contacts}
- **Total Call Duration:** {cdr_total_min} minutes (Average: {cdr_avg_sec} seconds)
- **Missed / Zero-Duration Calls:** {cdr_missed_calls}
- **Peak Activity Hour:** {cdr_peak_hour}

## 3. IPDR Findings (Target Scope)
- **Total Internet Sessions:** {ipdr_total_sessions}
- **Total Session Duration:** {ipdr_total_min} minutes (Average: {ipdr_avg_min} min/session)
- **Upload / Download / Total Volume:** {ipdr_upload_mb} MB / {ipdr_download_mb} MB / {ipdr_total_mb} MB
- **Unique Source / Destination IPs:** {ipdr_src_ips} / {ipdr_dst_ips}
- **Dominant Protocol:** {ipdr_top_protocol}
- **High-Volume Sessions:** {ipdr_high_vol_count} (Threshold: >= {ipdr_high_vol_thresh} MB)

## 4. Top Contacts
{top_contacts_section}

## 5. Anomaly & Review Findings
{anomalies_section}

## 6. Combined Timeline Summary
{timeline_section}

## 7. Analytical Scope & Limitations
{limitations_section}

