"""
Veterinarian Workload Over Time
Reads the SQLite database directly. No separate CSV or data file is needed.

Put this Python file in the SAME folder as:
pet_clinic_January–October 2026 data_1205.db

Install packages once:
    python -m pip install pandas plotly dash

Run:
    python veterinarian_workload_from_db_only.py

Then open:
    http://127.0.0.1:8050/

The script also creates a standalone HTML file in the same folder:
    Veterinarian_Workload_Plotly.html
"""

from pathlib import Path
import sqlite3
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import plot
from dash import Dash, dcc, html, Input, Output

# ------------------------------------------------------------
# 1. Settings
# ------------------------------------------------------------
DB_FILE = "pet_clinic_January–October 2026 data_1205.db"
AVAILABLE_HOURS_PER_VET_PER_MONTH = 160  # Estimated assumption
THRESHOLD = 90
MONTH_NUMBERS = list(range(1, 11))
MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May",
                "Jun", "Jul", "Aug", "Sep", "Oct"]

# Muted green/grey palette similar to the reference picture
PALETTE = ["#285E4B", "#6FAF95", "#A6C49C", "#AAB4B1", "#86A99C"]


# ------------------------------------------------------------
# 2. Read data directly from SQLite
# ------------------------------------------------------------
def load_data():
    db_path = Path(__file__).resolve().parent / DB_FILE

    if not db_path.exists():
        raise FileNotFoundError(
            f"Database not found:\n{db_path}\n\n"
            "Make sure this .py file is in the same folder as the .db file, "
            "and that the database filename is exactly:\n" + DB_FILE
        )

    sql = """
        SELECT
            a.app_id,
            a.start_time,
            a.end_time,
            a.status,
            a.vet_id,
            v.vet_name,
            (julianday(a.end_time) - julianday(a.start_time)) * 24.0
                AS booked_hours
        FROM Appointment AS a
        INNER JOIN Veterinarian AS v
            ON a.vet_id = v.vet_id
        WHERE a.status = 'Completed'
          AND a.start_time >= '2026-01-01'
          AND a.start_time < '2026-11-01'
          AND a.start_time IS NOT NULL
          AND a.end_time IS NOT NULL
        ORDER BY a.start_time, v.vet_name;
    """

    with sqlite3.connect(db_path) as connection:
        appointments = pd.read_sql_query(sql, connection)

    if appointments.empty:
        raise ValueError(
            "No completed appointments were found between January and October 2026."
        )

    appointments["start_time"] = pd.to_datetime(appointments["start_time"])
    appointments["month_number"] = appointments["start_time"].dt.month

    veterinarians = sorted(appointments["vet_name"].dropna().unique().tolist())

    # Sum completed appointment duration for each veterinarian/month.
    monthly_hours = (
        appointments.pivot_table(
            index="month_number",
            columns="vet_name",
            values="booked_hours",
            aggfunc="sum",
            fill_value=0,
        )
        .reindex(MONTH_NUMBERS, fill_value=0)
        .reindex(columns=veterinarians, fill_value=0)
    )
    monthly_hours.index = MONTH_LABELS

    # Workload (%) = booked appointment hours / estimated available hours * 100
    workload = monthly_hours / AVAILABLE_HOURS_PER_VET_PER_MONTH * 100

    # Equal-weight clinic average of the veterinarians' monthly percentages.
    clinic_average = workload.mean(axis=1)

    return veterinarians, monthly_hours, workload, clinic_average, len(appointments)


VETS, MONTHLY_HOURS, WORKLOAD, CLINIC_AVERAGE, COMPLETED_COUNT = load_data()
VET_COLORS = {
    vet: PALETTE[index % len(PALETTE)]
    for index, vet in enumerate(VETS)
}


# ------------------------------------------------------------
# 3. Build the Plotly chart
# ------------------------------------------------------------
def create_figure(selected_vet="All veterinarians"):
    fig = go.Figure()

    for vet in VETS:
        selected = selected_vet == "All veterinarians" or selected_vet == vet

        fig.add_trace(
            go.Scatter(
                x=MONTH_LABELS,
                y=WORKLOAD[vet].round(2).tolist(),
                mode="lines+markers",
                name=vet,
                line=dict(
                    color=VET_COLORS[vet],
                    width=3 if selected else 1.7,
                ),
                marker=dict(size=6),
                opacity=1.0 if selected else 0.22,
                hovertemplate=(
                    f"<b>{vet}</b><br>"
                    "Month: %{x}<br>"
                    "Workload: %{y:.1f}%"
                    "<extra></extra>"
                ),
            )
        )

    # Clinic-wide average reference line
    fig.add_trace(
        go.Scatter(
            x=MONTH_LABELS,
            y=CLINIC_AVERAGE.round(2).tolist(),
            mode="lines",
            name="Clinic average",
            line=dict(color="#4B4B4B", width=2.2, dash="dash"),
            hovertemplate=(
                "Month: %{x}<br>"
                "Clinic average: %{y:.1f}%"
                "<extra></extra>"
            ),
        )
    )

    # 90% workload threshold
    fig.add_hline(
        y=THRESHOLD,
        line_dash="dot",
        line_color="#D49A68",
        line_width=2,
        annotation_text="90% workload threshold",
        annotation_position="top left",
        annotation_font=dict(color="#C18A59", size=12),
    )

    # Add an annotation only if a veterinarian reaches the threshold.
    exceedances = [
        (vet, month, float(value))
        for vet in VETS
        for month, value in zip(MONTH_LABELS, WORKLOAD[vet].tolist())
        if value >= THRESHOLD
    ]

    if exceedances:
        vet, month, value = exceedances[0]
        fig.add_annotation(
            x=month,
            y=value,
            text=f"{vet} at/above threshold",
            showarrow=True,
            arrowhead=2,
            ax=45,
            ay=-45,
            bgcolor="#F5E8D8",
            bordercolor="#E8D4BF",
            font=dict(size=11, color="#8A6748"),
        )

    fig.update_layout(
        title=dict(
            text="Veterinarian Workload Over Time",
            x=0.02,
            xanchor="left",
            font=dict(size=23, color="#252525"),
        ),
        xaxis=dict(
            title="Month",
            categoryorder="array",
            categoryarray=MONTH_LABELS,
            showgrid=False,
            zeroline=False,
        ),
        yaxis=dict(
            title="Workload (%)",
            range=[0, 100],
            ticksuffix="%",
            dtick=10,
            gridcolor="#E8E8E8",
            zeroline=False,
        ),
        template="plotly_white",
        hovermode="x unified",
        height=550,
        margin=dict(l=70, r=35, t=95, b=110),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.22,
            x=0,
            title_text="",
        ),
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(family="Arial, sans-serif", color="#333333", size=12),
    )

    return fig


# ------------------------------------------------------------
# 4. Create a standalone HTML Plotly visualization
# ------------------------------------------------------------
def save_standalone_html():
    figure = create_figure()

    # Add a Plotly dropdown menu to highlight one veterinarian.
    buttons = [
        dict(
            label="All veterinarians",
            method="restyle",
            args=[{"opacity": [1.0] * (len(VETS) + 1)}],
        )
    ]

    for index, vet in enumerate(VETS):
        opacity_values = [0.22] * len(VETS) + [1.0]
        opacity_values[index] = 1.0
        buttons.append(
            dict(
                label=vet,
                method="restyle",
                args=[{"opacity": opacity_values}],
            )
        )

    figure.update_layout(
        updatemenus=[
            dict(
                buttons=buttons,
                direction="down",
                showactive=True,
                x=0.0,
                xanchor="left",
                y=1.16,
                yanchor="top",
                bgcolor="white",
                bordercolor="#E5E5E5",
                font=dict(size=11),
            )
        ]
    )

    output_html = Path(__file__).resolve().parent / "Veterinarian_Workload_Plotly.html"
    plot(
        figure,
        filename=str(output_html),
        auto_open=False,
        include_plotlyjs=True,
        config={"displayModeBar": True, "responsive": True},
    )
    print(f"Standalone Plotly HTML created: {output_html}")


# ------------------------------------------------------------
# 5. Create the interactive Dash dashboard
# ------------------------------------------------------------
app = Dash(__name__)
app.title = "Veterinarian Workload Over Time"

app.layout = html.Div(
    style={
        "fontFamily": "Arial, sans-serif",
        "maxWidth": "1150px",
        "margin": "25px auto",
        "padding": "0 22px",
        "color": "#252525",
    },
    children=[
        html.H2("02 — Veterinarian Workload Over Time"),

        html.Div(
            style={
                "display": "flex",
                "justifyContent": "space-between",
                "alignItems": "center",
                "gap": "20px",
                "flexWrap": "wrap",
            },
            children=[
                html.Div(
                    children=[
                        html.Label("Veterinarian:"),
                        dcc.Dropdown(
                            id="vet-filter",
                            options=[
                                {
                                    "label": "All veterinarians",
                                    "value": "All veterinarians",
                                }
                            ] + [
                                {"label": vet, "value": vet}
                                for vet in VETS
                            ],
                            value="All veterinarians",
                            clearable=False,
                            style={"width": "300px"},
                        ),
                    ]
                ),
                html.Div(
                    "Jan – Oct 2026",
                    style={"color": "#777777"},
                ),
            ],
        ),

        dcc.Graph(
            id="workload-chart",
            figure=create_figure(),
            config={"displayModeBar": True, "responsive": True},
        ),

        html.Hr(style={"border": "0", "borderTop": "1px solid #EAEAEA"}),

        html.H4("Workload calculation"),

        html.Div(
            "Booked appointment hours ÷ Available working hours × 100%",
            style={
                "fontSize": "18px",
                "textAlign": "center",
                "padding": "10px",
            },
        ),

        html.Div(
            (
                f"Estimated denominator: {AVAILABLE_HOURS_PER_VET_PER_MONTH} "
                "available working hours per veterinarian per month. "
                "This is an assumption, not actual staff schedule data. "
                "Only appointments with status = Completed are included; "
                "Canceled appointments are excluded."
            ),
            style={
                "fontSize": "12px",
                "color": "#777777",
                "marginTop": "8px",
            },
        ),

        html.Div(
            id="decision-note",
            style={
                "marginTop": "18px",
                "padding": "14px",
                "backgroundColor": "#F5F7F5",
                "borderRadius": "7px",
            },
        ),
    ],
)


@app.callback(
    Output("workload-chart", "figure"),
    Output("decision-note", "children"),
    Input("vet-filter", "value"),
)
def update_dashboard(selected_vet):
    figure = create_figure(selected_vet)

    selected_vets = VETS if selected_vet == "All veterinarians" else [selected_vet]
    selected_workload = WORKLOAD[selected_vets]

    highest_workload = float(selected_workload.max().max())
    months_at_threshold = int(
        (selected_workload >= THRESHOLD).any(axis=1).sum()
    )

    if months_at_threshold > 0:
        message = (
            f"{selected_vet}: workload reaches or exceeds {THRESHOLD}% "
            f"in {months_at_threshold} month(s). Review actual work schedules "
            "and staffing capacity before making a hiring decision."
        )
    else:
        message = (
            f"{selected_vet}: no selected veterinarian reaches the "
            f"{THRESHOLD}% threshold. The highest monthly workload is "
            f"{highest_workload:.1f}% under the 160-hour-per-month assumption. "
            "This is an estimated workload measure, not a confirmed staffing "
            "capacity assessment."
        )

    return figure, message


# ------------------------------------------------------------
# 6. Run
# ------------------------------------------------------------
if __name__ == "__main__":
    save_standalone_html()

    print(f"Completed appointments analyzed: {COMPLETED_COUNT}")
    print(f"Veterinarians found: {len(VETS)}")
    print(f"Assumed available hours: {AVAILABLE_HOURS_PER_VET_PER_MONTH} per month")
    print("Starting Dash at http://127.0.0.1:8050/")

    app.run(debug=False)
