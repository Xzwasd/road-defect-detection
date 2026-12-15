"""Interactive charts for the RoadVision analytics dashboard."""

import plotly.graph_objects as go

from shared.classes import CLASSES


# Chart fills are softer than the high-contrast outlines on annotated photographs.
BLUE = "#95B7E5"
GRAY = "#C4C8D1"
CLASS_FILLS = {
    0: "#B3ABDD",
    1: "#8CCFC5",
    2: "#EEC28E",
    3: "#ADB5C6",
    4: "#EAA19B",
}


def apply_layout(fig, height=300):
    """Apply common chart layout."""

    fig.update_layout(
        height=height,
        margin=dict(l=20, r=30, t=15, b=35),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family="Segoe UI, sans-serif",
            size=13,
        ),
        hoverlabel=dict(
            font=dict(
                family="Segoe UI, sans-serif",
                size=13,
            )
        ),
    )

    fig.update_xaxes(
        showgrid=True,
        gridcolor="rgba(128,128,128,0.18)",
        zeroline=False,
    )

    fig.update_yaxes(
        showgrid=False,
        zeroline=False,
    )

    return fig


def plot_detections_by_class(statistics):
    """Display detections by defect class."""

    fig = go.Figure()

    for class_id in (4, 2, 0, 1, 3):
        class_name = CLASSES[class_id].label
        values = statistics.get(class_name, {})
        count = values.get("count", 0)

        fig.add_trace(
            go.Bar(
                name=class_name,
                x=[count],
                y=[class_name],
                orientation="h",
                marker_color=CLASS_FILLS[class_id],
                customdata=[[class_id, values["percentage"], values["images_count"]]],
                text=[str(count)],
                textposition="outside",
                showlegend=False,
                hovertemplate=(
                    "<b>%{y}</b><br>"
                    "Объектов: %{x} · %{customdata[1]:.1f}%<br>"
                    "Снимков: %{customdata[2]}<br>"
                    "<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        showlegend=False,
        xaxis_title="Количество объектов",
        yaxis_title=None,
        clickmode="event+select",
        bargap=0.4,
    )

    maximum = max((row["count"] for row in statistics.values()), default=0)
    fig.update_xaxes(range=[0, max(1, maximum * 1.17)], dtick=1 if maximum < 6 else None)
    fig.update_yaxes(autorange="reversed")

    return apply_layout(fig, 320)


def plot_detection_ratio(statistics):
    """Display the ratio of images with and without detections."""

    fig = go.Figure(
        data=[
            go.Pie(
                labels=[
                    "С обнаружениями",
                    "Без обнаружений",
                ],
                values=[
                    statistics["with_detections"],
                    statistics["without_detections"],
                ],
                hole=0.68,
                marker=dict(
                    colors=[BLUE, GRAY],
                    line=dict(width=1, color="rgba(128,128,128,0.15)"),
                ),
                textinfo="value",
                textfont=dict(color="#26334A"),
                hovertemplate=(
                    "<b>%{label}</b><br>"
                    "Фотографий: %{value}<br>"
                    "Доля: %{percent}"
                    "<extra></extra>"
                ),
            )
        ]
    )

    fig.update_layout(
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.15,
            xanchor="center",
            x=0.5,
        ),
        annotations=[
            dict(
                text=str(statistics["total"]),
                x=0.5,
                y=0.5,
                font_size=27,
                showarrow=False,
            )
        ],
    )

    return apply_layout(fig, 290)


def plot_confidence_distribution(statistics):
    """Display model confidence distribution."""

    fig = go.Figure(
        data=[
            go.Bar(
                x=statistics["intervals"],
                y=statistics["counts"],
                marker_color=BLUE,
                marker_line_width=0,
                customdata=statistics["percentages"],
                hovertemplate=(
                    "<b>Уверенность: %{x}%</b><br>"
                    "Количество объектов: %{y}<br>"
                    "Доля: %{customdata:.1f}%"
                    "<extra></extra>"
                ),
            )
        ]
    )

    fig.update_layout(
        xaxis_title="Уверенность модели, %",
        yaxis_title="Количество объектов",
    )

    return apply_layout(fig, 290)


def _image_label(image):
    return f"№{image['image_number']} · {image['image_name']}"


def plot_top_images(statistics):
    """Display five images with the highest detection counts."""

    fig = go.Figure()

    if not statistics:
        fig.add_annotation(
            text="Нет снимков с обнаруженными объектами",
            x=0.5,
            y=0.5,
            showarrow=False,
        )

    else:
        for class_id in (4, 2, 0, 1, 3):
            class_name = CLASSES[class_id].label

            fig.add_trace(
                go.Bar(
                    name=class_name,
                    x=[
                        image["class_counts"].get(class_name, 0)
                        for image in statistics
                    ],
                    y=[
                        _image_label(image)
                        for image in statistics
                    ],
                    orientation="h",
                    marker_color=CLASS_FILLS[class_id],
                    customdata=[
                        [
                            image["output_path"],
                            image["image_number"],
                            image["total"],
                        ]
                        for image in statistics
                    ],
                    hovertemplate=(
                        "<b>%{y}</b><br>"
                        f"{class_name}: %{{x}}"
                        "<br>Всего объектов: %{customdata[2]}"
                        "<br>Нажмите для выбора снимка"
                        "<extra></extra>"
                    ),
                )
            )

        for image in statistics:
            fig.add_annotation(
                x=image["total"],
                y=_image_label(image),
                text=str(image["total"]),
                showarrow=False,
                xshift=15,
                xanchor="left",
            )

        max_total = max(
            image["total"]
            for image in statistics
        )

        fig.update_xaxes(
            range=[0, max_total * 1.2 + 1]
        )

    fig.update_layout(
        barmode="stack",
        legend=dict(itemclick=False, itemdoubleclick=False, traceorder="normal",
                    orientation="h", y=-0.30),
        showlegend=True,
        xaxis_title="Количество объектов",
        yaxis_title=None,
        clickmode="event+select",
        bargap=0.35,
    )

    labels = [_image_label(image) for image in statistics]
    fig.update_yaxes(autorange="reversed", tickmode="array", tickvals=labels,
                     ticktext=[s if len(s) <= 23 else s[:15] + "…" + s[-7:] for s in labels])

    return apply_layout(
        fig,
        max(330, len(statistics) * 72),
    )
