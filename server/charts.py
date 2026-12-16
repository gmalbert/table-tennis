"""Plotly theming + serialization helpers.

The Streamlit frontend themes Plotly figures at render time (it replaces the
``#000001``-style placeholder colors plotly.py 6 emits with the theme's
chart categorical colors and applies the light-theme layout template).
React renders figures with plain plotly.js, so the same theme is baked in
here server-side to keep charts visually identical.
"""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

# Streamlit light-theme chart tokens (extracted from the running app).
CATEGORICAL_COLORS = [
    "#0068c9",
    "#83c9ff",
    "#ff2b2b",
    "#ffabab",
    "#29b09d",
    "#7defa1",
    "#ff8700",
    "#ffd16a",
    "#6d3fc0",
    "#d5dae5",
]

# plotly.py 6 emits sentinel colors for unstyled traces; map them to the
# Streamlit light-theme categorical palette exactly like its frontend does.
_PLACEHOLDER_MAP = {
    "#000001": CATEGORICAL_COLORS[0],
    "#000002": CATEGORICAL_COLORS[1],
    "#000003": CATEGORICAL_COLORS[2],
    "#000004": CATEGORICAL_COLORS[3],
    "#000005": CATEGORICAL_COLORS[4],
    "#000006": CATEGORICAL_COLORS[5],
    "#000007": CATEGORICAL_COLORS[6],
    "#000008": CATEGORICAL_COLORS[7],
    "#000009": CATEGORICAL_COLORS[8],
    "#000010": CATEGORICAL_COLORS[9],
}

_FONT_FAMILY = '"Source Sans", sans-serif'


def streamlit_template() -> go.layout.Template:
    """Recreate Streamlit's default light-theme Plotly template."""
    return go.layout.Template(
        layout=go.Layout(
            font=dict(family=_FONT_FAMILY, size=12, color="#808495"),
            paper_bgcolor="#ffffff",
            plot_bgcolor="#ffffff",
            colorway=CATEGORICAL_COLORS,
            title=dict(font=dict(family=_FONT_FAMILY, size=16, color="#31333F")),
            xaxis=dict(
                gridcolor="#e6eaf1",
                zerolinecolor="#e6eaf1",
                linecolor="#e6eaf1",
                tickfont=dict(size=12, color="#808495"),
                title=dict(font=dict(size=14, color="#808495"), standoff=20),
            ),
            yaxis=dict(
                gridcolor="#e6eaf1",
                zerolinecolor="#e6eaf1",
                linecolor="#e6eaf1",
                tickfont=dict(size=12, color="#808495"),
                title=dict(font=dict(size=14, color="#808495"), standoff=24),
            ),
            hoverlabel=dict(
                bgcolor="#ffffff",
                bordercolor="rgba(49, 51, 63, 0.2)",
                font=dict(family=_FONT_FAMILY, size=12, color="#808495"),
            ),
            legend=dict(
                font=dict(size=12, color="#262730"),
                bordercolor="rgba(0,0,0,0)",
            ),
        )
    )


_TEMPLATE = streamlit_template()


def _replace_placeholders(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: _replace_placeholders(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_replace_placeholders(value) for value in node]
    if isinstance(node, str):
        lowered = node.strip().lower()
        return _PLACEHOLDER_MAP.get(lowered, node)
    return node


def themed_figure(fig: go.Figure) -> go.Figure:
    """Apply the Streamlit light theme to a figure built by page code."""
    fig.update_layout(template=_TEMPLATE)
    # Page code copies Streamlit's tight fixed margins (t=10, b=10, …), which
    # clip long tick labels / axis titles. Let plotly reserve the extra room.
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True)
    payload = _replace_placeholders(fig.to_plotly_json())
    themed = go.Figure(payload)
    return themed


def fig_json(fig: go.Figure) -> dict[str, Any]:
    """Serialize a themed figure to a JSON dict for the React PlotlyChart."""
    import json

    themed = themed_figure(fig)
    payload = json.loads(themed.to_json())
    payload.setdefault("config", {})
    payload["config"].update({"displaylogo": False, "responsive": True})
    return payload