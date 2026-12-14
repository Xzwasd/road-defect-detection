
"""Interactive charts for the RoadVision analytics dashboard."""

import plotly.express as px
import plotly.graph_objects as go

from shared.classes import CLASSES


BLUE = "#2563EB"
GRAY = "#A1A1AA"

# Цвета классов в соответствии с легендой приложения.
CLASS_COLORS = {
    class_name: class_info.color
    for class_name, class_info in CLASSES.items()
}


def plot_detections_by_class(statistics):
    """Display detections by defect class."""

    fig = go.Figure()

    for class_info in CLASSES.values():
        class_name = class_info.label
        values = statistics.get(class_name, {})

        fig.add_trace(
            go.Bar(
                name=class_name,
                x=[values.get("count", 0)],
                y=[class_name],
                orientation="h",
                marker_color=class_info.color,
                showlegend=True,
                hovertemplate=(
                    "<b>%{y}</b><br>"
                    "Объектов: %{x}<br>"
                    "<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        height=300,
        barmode="group",
        showlegend=True,
        legend_title="Тип дефекта",
        xaxis_title="Количество обнаруженных объектов",
        yaxis_title=None,
        margin=dict(l=10, r=20, t=10, b=10),
        template="plotly_white",
    )

    fig.update_yaxes(autorange="reversed")

    return fig


def plot_detection_ratio(statistics):
    """Display the ratio of images with and without detections."""

    fig = go.Figure(
        data=[
            go.Pie(
                labels=["С обнаружениями", "Без обнаружений"],
                values=[
                    statistics["with_detections"],
                    statistics["without_detections"],
                ],
                hole=0.68,
                marker=dict(colors=[BLUE, GRAY]),
                textinfo="value",
                hovertemplate=(
                    "%{label}<br>"
                    "Фотографий: %{value}<br>"
                    "Доля: %{percent}"
                    "<extra></extra>"
                ),
            )
        ]
    )

    fig.update_layout(
        height=260,
        showlegend=True,
        margin=dict(l=10, r=10, t=10, b=10),
        annotations=[
            dict(
                text=str(statistics["total"]),
                x=0.5,
                y=0.5,
                font_size=25,
                showarrow=False,
            )
        ],
        template="plotly_white",
    )

    return fig


def plot_confidence_distribution(statistics):
    """Display model confidence distribution."""

    fig = go.Figure(
        data=[
            go.Bar(
                x=statistics["intervals"],
                y=statistics["counts"],
                marker_color=BLUE,
                customdata=statistics["percentages"],
                hovertemplate=(
                    "Интервал: %{x}<br>"
                    "Количество объектов: %{y}<br>"
                    "Доля от общего числа: %{customdata:.1f}%"
                    "<extra></extra>"
                ),
            )
        ]
    )

    fig.update_layout(
        height=260,
        margin=dict(l=10, r=10, t=10, b=10),
        xaxis_title="Уверенность модели",
        yaxis_title="Количество объектов",
        template="plotly_white",
    )

    return fig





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
        for class_info in CLASSES.values():
            class_name = class_info.label

            fig.add_trace(
                go.Bar(
                    name=class_name,
                    x=[
                        image["class_counts"].get(class_name, 0)
                        for image in statistics
                    ],
                    y=[
                        image["image_name"]
                        for image in statistics
                    ],
                    orientation="h",
                    marker_color=class_info.color,
                    showlegend=True,
                    hovertemplate=(
                        "<b>%{y}</b><br>"
                        f"{class_name}: %{{x}}"
                        "<extra></extra>"
                    ),
                )
            )

        # Подписываем общее количество объектов у каждого снимка.
        for image in statistics:
            fig.add_annotation(
                x=image["total"],
                y=image["image_name"],
                text=str(image["total"]),
                showarrow=False,
                xshift=15,
                xanchor="left",
            )

        max_total = max(
            image["total"] for image in statistics
        )

        fig.update_xaxes(
            range=[0, max_total * 1.2 + 1]
        )

    fig.update_layout(
        barmode="stack",
        height=max(300, len(statistics) * 65),
        showlegend=True,
        legend_title="Тип дефекта",
        xaxis_title="Количество обнаруженных объектов",
        yaxis_title="Снимок",
        margin=dict(l=10, r=50, t=10, b=10),
        template="plotly_white",
    )

    fig.update_yaxes(autorange="reversed")

    return fig