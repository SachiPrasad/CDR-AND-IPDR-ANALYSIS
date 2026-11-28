"""Communication network graph builder and Plotly visualizer using NetworkX."""

from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd
import plotly.graph_objects as go


def build_communication_graph(
    cdr_df: pd.DataFrame,
    target: str | None = None,
    scope: str = "Target Ego Network",
    min_edge_weight: int = 1,
    max_nodes: int = 25,
) -> tuple[nx.Graph, pd.DataFrame, pd.DataFrame]:
    """Construct an undirected weighted communication graph from CDR records.

    Returns (graph, node_stats_df, edge_stats_df).
    """
    G = nx.Graph()
    if cdr_df.empty:
        return G, pd.DataFrame(), pd.DataFrame()

    df = cdr_df.copy()
    df["caller_str"] = df["caller"].astype(str)
    df["receiver_str"] = df["receiver"].astype(str)
    df = df[df["caller_str"] != df["receiver_str"]]

    if scope == "Target Ego Network" and target:
        df = df[(df["caller_str"] == target) | (df["receiver_str"] == target)]

    if df.empty:
        return G, pd.DataFrame(), pd.DataFrame()

    # Aggregate undirected edge metrics
    pair_u = df[["caller_str", "receiver_str"]].min(axis=1)
    pair_v = df[["caller_str", "receiver_str"]].max(axis=1)
    df["u"] = pair_u
    df["v"] = pair_v
    df["is_missed"] = (
        df["status"].astype(str).str.lower().isin({"missed", "failed", "dropped", "rejected"})
        | (df["duration_seconds"] <= 0)
    ).astype(int)

    edge_agg = (
        df.groupby(["u", "v"], as_index=False)
        .agg(
            call_count=("record_id", "count"),
            total_duration_sec=("duration_seconds", "sum"),
            missed_count=("is_missed", "sum"),
        )
        .sort_values("call_count", ascending=False)
    )
    edge_agg = edge_agg[edge_agg["call_count"] >= min_edge_weight]

    if edge_agg.empty:
        return G, pd.DataFrame(), pd.DataFrame()

    for _, row in edge_agg.iterrows():
        G.add_edge(
            row["u"],
            row["v"],
            weight=int(row["call_count"]),
            total_duration_sec=round(float(row["total_duration_sec"]), 1),
            missed_count=int(row["missed_count"]),
        )

    # Limit graph size to most active nodes while always preserving target
    if G.number_of_nodes() > max_nodes:
        activity = {n: sum(d["weight"] for _, _, d in G.edges(n, data=True)) for n in G.nodes()}
        keep = [n for n, _ in sorted(activity.items(), key=lambda x: x[1], reverse=True)[:max_nodes]]
        if target and target in G and target not in keep:
            keep[-1] = target
        G = G.subgraph(keep).copy()

    # Compute per-node stats from the full filtered df restricted to graph nodes
    node_set = set(G.nodes())
    out_counts = df[df["caller_str"].isin(node_set)].groupby("caller_str").size().to_dict()
    in_counts = df[df["receiver_str"].isin(node_set)].groupby("receiver_str").size().to_dict()
    dur_out = df[df["caller_str"].isin(node_set)].groupby("caller_str")["duration_seconds"].sum().to_dict()
    dur_in = df[df["receiver_str"].isin(node_set)].groupby("receiver_str")["duration_seconds"].sum().to_dict()

    centrality = nx.degree_centrality(G) if G.number_of_nodes() > 1 else {n: 1.0 for n in G.nodes()}

    node_rows = []
    for node in sorted(G.nodes()):
        total_calls = sum(d["weight"] for _, _, d in G.edges(node, data=True))
        total_dur = round(float(dur_out.get(node, 0.0) + dur_in.get(node, 0.0)), 1)
        is_target = node == target
        is_neighbor = bool(target and G.has_edge(target, node))
        role = "Focus Target" if is_target else ("Direct Contact" if is_neighbor else "Secondary Node")
        G.nodes[node]["total_calls"] = total_calls
        G.nodes[node]["outgoing"] = int(out_counts.get(node, 0))
        G.nodes[node]["incoming"] = int(in_counts.get(node, 0))
        G.nodes[node]["total_duration_sec"] = total_dur
        G.nodes[node]["degree"] = int(G.degree(node))
        G.nodes[node]["centrality"] = round(float(centrality.get(node, 0.0)), 3)
        G.nodes[node]["role"] = role
        node_rows.append(
            {
                "identifier": node,
                "role": role,
                "degree_contacts": int(G.degree(node)),
                "recorded_calls": int(total_calls),
                "outgoing": int(out_counts.get(node, 0)),
                "incoming": int(in_counts.get(node, 0)),
                "total_duration_min": round(total_dur / 60.0, 1),
                "degree_centrality": round(float(centrality.get(node, 0.0)), 3),
            }
        )

    edge_rows = []
    for u, v, d in G.edges(data=True):
        touches_target = bool(target and (u == target or v == target))
        edge_rows.append(
            {
                "node_a": u,
                "node_b": v,
                "call_count": int(d["weight"]),
                "total_duration_min": round(d["total_duration_sec"] / 60.0, 1),
                "missed_calls": int(d["missed_count"]),
                "touches_target": touches_target,
            }
        )

    node_stats_df = pd.DataFrame(node_rows).sort_values("recorded_calls", ascending=False).reset_index(drop=True)
    edge_stats_df = pd.DataFrame(edge_rows).sort_values("call_count", ascending=False).reset_index(drop=True)
    return G, node_stats_df, edge_stats_df


def create_network_figure(
    G: nx.Graph,
    target: str | None = None,
    layout_type: str = "Spring (Force-Directed)",
) -> go.Figure:
    """Render an interactive Plotly network graph with weighted edges and target highlighting."""
    fig = go.Figure()
    if G.number_of_nodes() == 0:
        return fig

    if layout_type == "Circular":
        pos = nx.circular_layout(G)
    elif layout_type == "Kamada-Kawai" and G.number_of_nodes() >= 3:
        try:
            pos = nx.kamada_kawai_layout(G)
        except Exception:
            pos = nx.spring_layout(G, seed=42, k=0.9)
    else:
        pos = nx.spring_layout(G, seed=42, k=1.2 / max(1.0, np.sqrt(G.number_of_nodes())))

    if target and target in pos and layout_type != "Circular":
        # Center the focus target slightly for cleaner SOC readability
        tx, ty = pos[target]
        pos = {n: (xy[0] - tx, xy[1] - ty) for n, xy in pos.items()}

    max_weight = max((d["weight"] for _, _, d in G.edges(data=True)), default=1)

    # Draw edges grouped by target-connectivity & thickness for clean visuals
    mid_x, mid_y, mid_hover = [], [], []
    for u, v, d in G.edges(data=True):
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        weight = d["weight"]
        touches_target = bool(target and (u == target or v == target))
        line_width = 1.2 + 4.8 * (weight / max_weight)
        line_color = "rgba(56, 189, 248, 0.72)" if touches_target else "rgba(100, 116, 139, 0.35)"

        fig.add_trace(
            go.Scatter(
                x=[x0, x1, None],
                y=[y0, y1, None],
                mode="lines",
                line=dict(width=line_width, color=line_color),
                hoverinfo="skip",
                showlegend=False,
            )
        )
        mid_x.append((x0 + x1) / 2.0)
        mid_y.append((y0 + y1) / 2.0)
        mid_hover.append(
            f"<b>{u} ↔ {v}</b><br>"
            f"Recorded calls: {weight}<br>"
            f"Total duration: {d['total_duration_sec'] / 60.0:.1f} min<br>"
            f"Missed/zero-dur: {d['missed_count']}"
        )

    # Edge hover midpoint markers (subtle, transparent)
    if mid_x:
        fig.add_trace(
            go.Scatter(
                x=mid_x,
                y=mid_y,
                mode="markers",
                marker=dict(size=8, color="rgba(56, 189, 248, 0.01)"),
                hovertext=mid_hover,
                hoverinfo="text",
                name="Communication Links",
                showlegend=False,
            )
        )

    # Draw nodes
    nodes = list(G.nodes())
    max_calls = max((G.nodes[n].get("total_calls", 1) for n in nodes), default=1)
    node_x = [pos[n][0] for n in nodes]
    node_y = [pos[n][1] for n in nodes]
    node_sizes = []
    node_colors = []
    node_borders = []
    node_hover = []
    node_labels = []

    for n in nodes:
        attrs = G.nodes[n]
        calls = attrs.get("total_calls", 1)
        role = attrs.get("role", "Node")
        if n == target:
            node_sizes.append(36)
            node_colors.append("#38bdf8")
            node_borders.append("#f8fafc")
        elif role == "Direct Contact":
            node_sizes.append(18 + 14 * (calls / max_calls))
            node_colors.append("#818cf8")
            node_borders.append("#cbd5e1")
        else:
            node_sizes.append(14 + 12 * (calls / max_calls))
            node_colors.append("#475569")
            node_borders.append("#94a3b8")

        short_label = n if len(n) <= 12 else f"...{n[-6:]}"
        node_labels.append(short_label)
        node_hover.append(
            f"<b>{n}</b> ({role})<br>"
            f"Connected contacts: {attrs.get('degree', 0)}<br>"
            f"Total recorded calls: {calls}<br>"
            f"Outgoing / Incoming: {attrs.get('outgoing', 0)} / {attrs.get('incoming', 0)}<br>"
            f"Total duration: {attrs.get('total_duration_sec', 0.0) / 60.0:.1f} min<br>"
            f"Degree centrality: {attrs.get('centrality', 0.0):.3f}"
        )

    fig.add_trace(
        go.Scatter(
            x=node_x,
            y=node_y,
            mode="markers+text",
            text=node_labels,
            textposition="top center",
            textfont=dict(size=11, color="#e2e8f0"),
            marker=dict(
                size=node_sizes,
                color=node_colors,
                line=dict(width=1.8, color=node_borders),
            ),
            hovertext=node_hover,
            hoverinfo="text",
            showlegend=False,
        )
    )

    fig.update_layout(
        template="plotly_dark",
        height=560,
        margin=dict(l=16, r=16, t=24, b=16),
        xaxis=dict(visible=False, showgrid=False, zeroline=False),
        yaxis=dict(visible=False, showgrid=False, zeroline=False),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15, 23, 42, 0.45)",
        hovermode="closest",
    )
    return fig

