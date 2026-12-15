"""Interactive charts for the RoadVision analytics dashboard."""

import plotly.graph_objects as go

from shared.classes import CLASSES


# Chart fills are softer than the high-contrast outlines on annotated photographs.
BLUE = "#84ACE0"
GRAY = "#C4C8D1"
CLASS_FILLS = {
    0: "#B3ABDD",
    1: "#8CCFC5",
    2: "#EEC28E",
    3: "#ADB5C6",
    4: "#EAA19B",
}


def apply_layout(fig):
    """Use one responsive canvas size for each dashboard panel."""
    fig.update_layout(
        template="none", height=238, margin=dict(l=8, r=14, t=6, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Segoe UI, sans-serif", size=13),
        hoverlabel=dict(font=dict(family="Segoe UI, sans-serif", size=13)),
        showlegend=False, dragmode=False,
    )
    for axis in (fig.update_xaxes, fig.update_yaxes):
        axis(automargin=True, fixedrange=True, zeroline=False, showgrid=False,
             tickfont_size=12, showline=False)
    return fig


def _bars(fig, maximum):
    apply_layout(fig)
    fig.update_layout(clickmode="event+select", barcornerradius=7, bargap=.54)
    fig.update_xaxes(range=[0, max(1, maximum * 1.24)], visible=False)
    fig.update_yaxes(autorange="reversed", ticks="outside", ticklen=10,
                     tickcolor="rgba(0,0,0,0)")
    return fig


def plot_detections_by_class(statistics):
    fig = go.Figure()
    for class_id in (4, 2, 0, 1, 3):
        name = CLASSES[class_id].label
        values = statistics[name]
        count = values["count"]
        fig.add_bar(
            name=name, x=[count], y=[name], orientation="h",
            marker_color=CLASS_FILLS[class_id], cliponaxis=False,
            customdata=[[class_id, values["percentage"], values["images_count"]]],
            text=[f"  {count}"], textposition="outside", textfont_size=13,
            hovertemplate=(
                "<b>%{y}</b><br>Объектов: %{x} · %{customdata[1]:.1f}%"
                "<br>Снимков: %{customdata[2]}<extra></extra>"
            ),
        )
    return _bars(fig, max(row["count"] for row in statistics.values()))


def plot_detection_ratio(statistics):
    positive = statistics["with_detections"]
    total = statistics["total"]
    share = positive / total if total else 0
    fig = go.Figure(go.Pie(
        labels=["С обнаружениями", "Без обнаружений"],
        values=[positive, statistics["without_detections"]],
        hole=.76, sort=False, direction="clockwise",
        marker_colors=[BLUE, GRAY], textinfo="none",
        hovertemplate="<b>%{label}</b><br>Снимков: %{value} · %{percent}<extra></extra>",
    ))
    apply_layout(fig)
    fig.update_layout(
        showlegend=True,
        legend=dict(orientation="h", xanchor="center", x=.5, yanchor="top", y=-.04,
                    itemclick=False, itemdoubleclick=False, font_size=12),
        annotations=[
            dict(text=f"<b>{share:.1%}</b>", x=.5, y=.55, font_size=26, showarrow=False),
            dict(text="с дефектами", x=.5, y=.40, font_size=12, showarrow=False),
        ],
    )
    return fig


def plot_confidence_distribution(statistics):
    """Connect bin centres. Hover still reports the exact original interval."""
    counts = statistics["counts"]
    fig = go.Figure(go.Scatter(
        x=list(range(5, 100, 10)), y=counts, mode="lines+markers", cliponaxis=False,
        line=dict(color="#739FD9", width=3), marker=dict(size=7, color="#739FD9"),
        fill="tozeroy", fillgradient=dict(
            type="vertical", colorscale=[[0, "rgba(115,159,217,.02)"],
                                         [1, "rgba(115,159,217,.36)"]],
        ),
        customdata=list(zip(statistics["intervals"], statistics["percentages"], strict=True)),
        hovertemplate=(
            "<b>Уверенность: %{customdata[0]}%</b><br>Объектов: %{y}"
            "<br>Доля: %{customdata[1]:.1f}%<extra></extra>"
        ),
    ))
    apply_layout(fig)
    peak = max(counts, default=0)
    fig.update_xaxes(range=[0, 103], tickmode="array", tickvals=list(range(0, 101, 20)),
                     ticktext=[f"{x}%" for x in range(0, 101, 20)], ticklabelstandoff=7)
    fig.update_yaxes(range=[0, max(1, peak * 1.15)], showgrid=True, griddash="dot",
                     ticklabelstandoff=6,
                     dtick=1 if peak < 6 else None, nticks=6)
    return fig


def plot_top_images(statistics):
    """Use stable photo numbers for display and the internal path for selection."""
    fig = go.Figure()
    labels = [f"№{image['image_number']}" for image in statistics]
    for class_id in (4, 2, 0, 1, 3):
        name = CLASSES[class_id].label
        fig.add_bar(
            name=name, x=[image["class_counts"].get(name, 0) for image in statistics],
            y=labels, orientation="h", marker_color=CLASS_FILLS[class_id],
            customdata=[[image["output_path"], image["image_number"], image["total"]]
                        for image in statistics],
            hovertemplate=(
                "<b>%{y}</b><br>" + name + ": %{x}"
                "<br>Всего объектов: %{customdata[2]}<extra></extra>"
            ),
        )
    for label, image in zip(labels, statistics, strict=True):
        fig.add_annotation(x=image["total"], y=label, text=str(image["total"]),
                           showarrow=False, xshift=8, xanchor="left")
    fig.update_layout(barmode="stack")
    fig.update_yaxes(tickmode="array", tickvals=labels, ticktext=labels)
    return _bars(fig, max((image["total"] for image in statistics), default=0))
