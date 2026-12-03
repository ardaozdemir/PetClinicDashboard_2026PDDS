import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
from dash import Dash, Input, Output, dcc, html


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
WHERE a.status = 'completed'
"""

# Each row represents one service provided during a completed appointment.
with sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True) as conn:
    services = pd.read_sql_query(query, conn)

# Extract the weekday from the appointment start timestamp.
services["start_time"] = pd.to_datetime(services["start_time"])
services["weekday"] = services["start_time"].dt.day_name()

weekdays = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday",
]


# ============================================================
# 2. Filter records and calculate service frequency
# ============================================================

def summarize_services(weekday):
    """Count service records by category for the selected weekday."""
    filtered = services

    if weekday != "All days":
        filtered = services[services["weekday"] == weekday]

    # Keep the same categories even if a category has no records that day.
    categories = services["category"].dropna().unique()

    summary = (
        filtered.groupby("category").size()
        .reindex(categories, fill_value=0)
        .rename("frequency")
        .reset_index()
        .sort_values("frequency", ascending=True)
    )

    return summary


# ============================================================
# 3. Create the horizontal bar chart
# ============================================================

def create_chart(weekday):
    """Rank service categories by frequency."""
    summary = summarize_services(weekday)

    fig = px.bar(
        summary,
        x="frequency",
        y="category",
        orientation="h",
        text="frequency",
        labels={
            "frequency": "Service records",
            "category": "Service category",
        },
        title=f"Service frequency — {weekday}",
        color_discrete_sequence=["#277C80"],
    )

    fig.update_traces(
        textposition="auto",
        hovertemplate="%{y}<br>Service records: %{x}<extra></extra>",
    )
    fig.update_layout(
        template="plotly_white",
        height=440,
        margin=dict(l=20, r=30, t=55, b=45),
    )
    fig.update_yaxes(
        title=None,
        categoryorder="array",
        categoryarray=summary["category"].tolist(),
    )
    fig.update_xaxes(rangemode="tozero")

    return fig


# ============================================================
# 4. Define the Dash application layout
# ============================================================

app = Dash(__name__)

app.layout = html.Div(
    [
        html.H2("Veterinary Service Demand"),
        html.P("Compare services performed during completed appointments by weekday."),
        html.Label("Select weekday", htmlFor="weekday-filter"),
        dcc.Dropdown(
            id="weekday-filter",
            options=[
                {"label": day, "value": day}
                for day in ["All days"] + weekdays
            ],
            value="All days",
            clearable=False,
            style={"maxWidth": "300px", "marginTop": "8px"},
        ),
        dcc.Graph(id="service-chart"),
        html.P(
            "Source: synthetic clinic data, January–October 2026. "
            "A single appointment may include multiple services.",
            style={"fontSize": "13px", "color": "#666"},
        ),
    ],
    style={
        "maxWidth": "1000px",
        "margin": "35px auto",
        "padding": "0 24px",
        "fontFamily": "Arial, sans-serif",
    },
)


# ============================================================
# 5. Update the chart when the user changes the weekday
# ============================================================

@app.callback(
    Output("service-chart", "figure"),
    Input("weekday-filter", "value"),
)
def update_chart(weekday):
    return create_chart(weekday)


# ============================================================
# 6. Run this visualization as a standalone Dash application
# ============================================================

if __name__ == "__main__":
    app.run(debug=True)
