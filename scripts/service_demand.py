import sqlite3
from pathlib import Path

if __package__:
    from .time_blocks import TIME_BLOCKS, get_time_block
else:
    from time_blocks import TIME_BLOCKS, get_time_block

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, State, ctx, dcc, html


# ============================================================
# 1. Load data from the SQLite database
# ============================================================

# The database is located in the data folder of the project.
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "pet_clinic.db"

query = """
SELECT
    a.app_id,
    a.start_time,
    s.category
FROM Appointment AS a
JOIN AppointmentService AS aps ON a.app_id = aps.app_id
JOIN Service AS s ON aps.service_id = s.service_id
WHERE LOWER(TRIM(a.status)) = 'completed'
"""

vet_query = """
SELECT
    vet_id,
    vet_name,
    specialty
FROM Veterinarian
"""

with sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True) as conn:
    services = pd.read_sql_query(query, conn)
    vets = pd.read_sql_query(vet_query, conn)

# Extract date, weekday and time block.
services["start_time"] = pd.to_datetime(services["start_time"])
services["date"] = services["start_time"].dt.normalize()
services["weekday"] = services["start_time"].dt.day_name()

services["time_block"] = services["start_time"].map(get_time_block)

# Map veterinarians to individual specialties.
vets["specialty"] = vets["specialty"].str.split(",")
vets = vets.explode("specialty")
vets["specialty"] = vets["specialty"].str.strip()

weekdays = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday",
]


# ============================================================
# 2. Filter records and calculate service frequency
# ============================================================

def summarize_services(
    weekday="All days",
    time_block="All",
    start_date=None,
    end_date=None,
):
    """Calculate service demand and specialty coverage."""

    filtered = services.copy()

    # Apply date and local filters.
    if start_date:
        filtered = filtered[
            filtered["date"] >= pd.Timestamp(start_date)
        ]

    if end_date:
        filtered = filtered[
            filtered["date"] <= pd.Timestamp(end_date)
        ]

    if weekday != "All days":
        filtered = filtered[filtered["weekday"] == weekday]

    if time_block != "All":
        filtered = filtered[filtered["time_block"] == time_block]

    # Count service records by category.
    categories = services["category"].dropna().unique()

    summary = (
        filtered.groupby("category").size()
        .reindex(categories, fill_value=0)
        .rename("frequency")
        .reset_index()
    )

    # Count qualified veterinarians across the clinic.
    qualified_vets = (
        vets.groupby("specialty")["vet_id"].nunique()
    )

    summary["qualified_vets"] = (
        summary["category"]
        .map(qualified_vets)
        .fillna(0)
        .astype(int)
    )

    # Calculate services per qualified veterinarian.
    summary["services_per_vet"] = (
        summary["frequency"]
        / summary["qualified_vets"].replace(0, float("nan"))
    ).round(1)

    return summary.sort_values("frequency", ascending=True)


# ============================================================
# 3. Create the horizontal bar chart
# ============================================================

def create_chart(
    weekday="All days",
    time_block="All",
    metric="frequency",
    start_date=None,
    end_date=None,
    selected_category=None,
):
    """Compare service demand and specialty coverage."""

    summary = summarize_services(
        weekday, time_block, start_date, end_date
    )

    summary = summary.sort_values(metric, ascending=True, na_position="first")

    # Highlight the highest services per qualified vet.
    highest_ratio = summary["services_per_vet"].max()

    colors = [
        "#D97706"
        if ratio == highest_ratio and highest_ratio > 0
        else "#265C42"
        for ratio in summary["services_per_vet"]
    ]

    metric_label = "Services"
    text_format = ",.0f"

    fig = go.Figure()

    # Horizontal bars.
    fig.add_trace(
        go.Bar(
            x=summary["frequency"],
            y=summary["category"],
            orientation="h",
            marker=dict(
                color=colors,
                line=dict(width=0),
                cornerradius=6,
            ),
            width=0.5,
            text=[
                f"{value:{text_format}}"
                for value in summary["frequency"]
            ],
            textposition="outside",
            cliponaxis=False,
            customdata=summary[
                ["frequency", "qualified_vets", "services_per_vet"]
            ],
            hovertemplate=(
                "<b>%{y}</b><br>"
                "Services: %{customdata[0]:,.0f}<br>"
                "Qualified vets: %{customdata[1]:.0f}<br>"
                "Services / vet: %{customdata[2]:.1f}"
                "<extra></extra>"
            ),
        )
    )

    # Column headers.
    headers = [
        (0.00, metric_label, "left"),
        (0.76, "Vets", "center"),
        (0.93, "Per vet", "center"),
    ]

    for x, label, anchor in headers:
        fig.add_annotation(
            x=x,
            y=1.02,
            yanchor="bottom",
            xref="paper",
            yref="paper",
            text=f"<b>{label}</b>",
            showarrow=False,
            xanchor=anchor,
            font=dict(size=11, color="#526B66"),
        )

    # Display specialty coverage and services per vet.
    for row in summary.itertuples():

        highlight = (
            row.services_per_vet == highest_ratio
            and highest_ratio > 0
        )

        color = "#D97706" if highlight else "#265C42"

        ratio_text = (
            f"{row.services_per_vet:,.1f}"
            if pd.notna(row.services_per_vet)
            else "N/A"
        )

        fig.add_annotation(
            x=0.76,
            y=row.category,
            xref="paper",
            yref="y",
            text=f"<b>{row.qualified_vets}</b>",
            showarrow=False,
            xanchor="center",
            font=dict(
                size=13,
                color="#D97706" if highlight else "#111827",
            ),
        )

        fig.add_annotation(
            x=0.93,
            y=row.category,
            xref="paper",
            yref="y",
            text=f"<b>{ratio_text}</b>",
            showarrow=False,
            xanchor="center",
            font=dict(size=13, color=color),
        )

    # Vertical column separators.
    for x in [0.66, 0.85]:
        fig.add_shape(
            type="line",
            x0=x,
            x1=x,
            y0=0,
            y1=1.15,
            xref="paper",
            yref="paper",
            line=dict(color="#E5E7EB", width=1),
        )

    max_value = summary["frequency"].max()

    fig.update_layout(
        template="plotly_white",
        height=420,
        margin=dict(l=4, r=10, t=30, b=25),
        showlegend=False,
        font=dict(
            family="Arial, sans-serif",
            size=11,
            color="#334155",
        ),
        xaxis=dict(
            domain=[0, 0.63],
            range=[0, max_value * 1.32 if max_value > 0 else 1],
            showgrid=True,
            gridcolor="#EDF3EF",
            zeroline=False,
            fixedrange=True,
        ),
        yaxis=dict(
            ticksuffix="  ",
            categoryorder="array",
            categoryarray=summary["category"].tolist(),
            automargin=True,
            showgrid=False,
            fixedrange=True,
        ),
        plot_bgcolor="white",
        paper_bgcolor="white",
    )

    return fig

# ============================================================
# 4. Display qualified veterinarians
# ============================================================

def create_vet_details(selected_category):

    qualified = vets[
        vets["specialty"] == selected_category
    ].drop_duplicates("vet_id")

    names = ", ".join(qualified["vet_name"]) or "No registered specialist"
    return html.Div([
        html.H3(f"Qualified veterinarians ({len(qualified)}) · {selected_category}"),
        html.Div(names, className="sd-names"),
    ], className="sd-selection")


# ============================================================
# 5. Dashboard layout
# ============================================================

def service_filter(label, component_id, options, value, class_name="sd-filter"):
    return html.Div([
        html.Label(label, htmlFor=component_id),
        dcc.Dropdown(id=component_id, options=options, value=value,
                     clearable=False, searchable=False),
    ], className=class_name)


def build_layout(compact=False):

    return html.Div(
        [
            html.H2("Service demand & specialty coverage", className="sd-title") if not compact else None,
            dcc.Store(id="sd-selected-category"),
            html.Div(
                [
                    service_filter("Weekday", "sd-weekday", [
                        {"label": "All", "value": "All days"},
                        *[{"label": day, "value": day} for day in weekdays],
                    ], "All days"),
                    service_filter("Time block", "sd-time-block",
                                   ["All", *TIME_BLOCKS], "All"),
                    service_filter("Order by", "sd-metric", [
                        {"label": "Service frequency", "value": "frequency"},
                        {"label": "Services per vet" if compact else "Services per qualified vet", "value": "services_per_vet"},
                    ], "services_per_vet", "sd-order"),
                ],
                className="sd-controls",
            ),
            html.Div([
                html.Span("Highest services per qualified vet", className="sd-legend"),
            ], className="sd-guide"),

            # Main visualization
            dcc.Graph(
                id="sd-chart",
                responsive=True,
                config={"displayModeBar": False},
            ),

            html.P([
                html.Strong("Click a bar"),
                " to see qualified vets for that service.",
            ], className="sd-hint"),

            # Qualified veterinarian details
            html.Div(id="sd-vet-details", **{"aria-live": "polite"}),

            html.P(
                "The vet count includes all registered specialists for the category. Per vet divides "
                "filtered service volume by that count, regardless of shift.",
                className="sd-note",
            ) if not compact else None,
        ],
        className="sd-view" if compact else "sd-view sd-standalone",
    )


# ============================================================
# 6. Dashboard callbacks
# ============================================================

def register_callbacks(app, periods=None):

    @app.callback(
        Output("sd-chart", "figure"),
        Output("sd-vet-details", "children"),
        Output("sd-selected-category", "data"),
        Input("sd-weekday", "value"),
        Input("sd-time-block", "value"),
        Input("sd-metric", "value"),
        Input("sd-chart", "clickData"),
        *([Input("dvc-period-dropdown", "value")] if periods else []),
        State("sd-selected-category", "data"),
    )
    def update_chart(
        weekday,
        time_block,
        metric,
        click_data,
        *selection,
    ):
        selected_category = selection[-1]
        start, end = periods[selection[0]] if periods else (None, None)
        summary = summarize_services(weekday, time_block, start, end)

        # Identify the highest services per qualified vet.
        valid = summary.dropna(subset=["services_per_vet"])

        if not valid.empty and valid["services_per_vet"].max() > 0:

            highest_category = valid.loc[
                valid["services_per_vet"].idxmax(),
                "category",
            ]

        else:
            highest_category = None

        # Select a category when the user clicks a bar.
        if ctx.triggered_id == "sd-chart" and click_data:

            selected_category = click_data["points"][0]["y"]

        # Reset to the highest ratio when filters change.
        elif ctx.triggered_id in [
            "sd-weekday",
            "sd-time-block",
            "dvc-period-dropdown",
        ]:
            selected_category = highest_category

        # Default selection on initial load.
        elif selected_category is None:
            selected_category = highest_category

        # Update the chart.
        fig = create_chart(
            weekday=weekday,
            time_block=time_block,
            metric=metric,
            start_date=start,
            end_date=end,
            selected_category=selected_category,
        )

        # Update veterinarian details.
        if selected_category is not None:
            details = create_vet_details(selected_category)
        else:
            details = html.P(
                "No completed services for the selected filters."
            )

        return fig, details, selected_category


# ============================================================
# 7. Run as a standalone Dash application
# ============================================================

if __name__ == "__main__":

    app = Dash(__name__, assets_folder=str(DB_PATH.parents[1] / "assets"))

    app.layout = build_layout()

    register_callbacks(app)

    app.run(debug=True)