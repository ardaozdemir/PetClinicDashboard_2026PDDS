"""
Veterinarian Workload Over Time
Integrated workload view for the PetClinicDashboard_2026PDDS app.

Expected project structure:
    app.py
    veterinarian_workload_from_db_only.py
    data/
        pet_clinic.db

The shared analysis-period values are supplied by app.py through
register_callbacks(app, periods=...). Period end dates are treated as
exclusive, matching the main dashboard's date-filter convention.
"""

from pathlib import Path
import sqlite3
import calendar
from datetime import date

import pandas as pd
import plotly.graph_objects as go
from dash import dcc, html, Input, Output


# ------------------------------------------------------------
# 1. Settings
# ------------------------------------------------------------
PROJECT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_DIR / "data" / "pet_clinic.db"

AVAILABLE_HOURS_PER_VET_PER_MONTH = 160  # Estimated assumption, not roster data
THRESHOLD = 90
ALL_VETS = "All veterinarians"
PALETTE = ["#285E4B", "#6FAF95", "#A6C49C", "#AAB4B1", "#86A99C"]


# ------------------------------------------------------------
# 2. Data loading and workload calculation
# ------------------------------------------------------------
def _get_veterinarians():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DB_PATH}. "
            "Place the updated database at data/pet_clinic.db."
        )
    with sqlite3.connect(DB_PATH) as connection:
        rows = connection.execute(
            "SELECT vet_name FROM Veterinarian ORDER BY vet_name"
        ).fetchall()
    return [row[0] for row in rows if row[0]]


def _load_completed_appointments(start_date, end_date):
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DB_PATH}. "
            "Place the updated database at data/pet_clinic.db."
        )

    # Include the entire end date by using the following day
    exclusive_end_date = (
        pd.Timestamp(end_date) + pd.Timedelta(days=1)
    ).strftime("%Y-%m-%d")

    sql = """
        SELECT
            a.app_id,
            a.start_time,
            a.end_time,
            a.vet_id,
            v.vet_name,
            (julianday(a.end_time) - julianday(a.start_time)) * 24.0
                AS booked_hours
        FROM Appointment AS a
        INNER JOIN Veterinarian AS v ON a.vet_id = v.vet_id
        WHERE a.status = 'Completed'
          AND a.start_time >= ?
          AND a.start_time < ?
          AND a.start_time IS NOT NULL
          AND a.end_time IS NOT NULL
          AND a.end_time > a.start_time
        ORDER BY a.start_time, v.vet_name
    """

    with sqlite3.connect(DB_PATH) as connection:
        df = pd.read_sql_query(
            sql,
            connection,
            params=(start_date, exclusive_end_date)
        )

    if not df.empty:
        df["start_time"] = pd.to_datetime(df["start_time"])
        df["booked_hours"] = pd.to_numeric(
            df["booked_hours"], errors="coerce"
        ).fillna(0)

        df = df[df["booked_hours"] > 0].copy()
        df["month_start"] = (
            df["start_time"].dt.to_period("M").dt.to_timestamp()
        )

    return df



def _month_periods(start_date, end_date):
    """Return calendar months intersecting [start_date, end_date)."""
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    if end <= start:
        raise ValueError("The analysis period end date must be after its start date.")

    first_month = start.to_period("M").to_timestamp()
    last_month = (end - pd.Timedelta(days=1)).to_period("M").to_timestamp()
    return pd.date_range(first_month, last_month, freq="MS")


def calculate_workload(start_date, end_date):
    """
    Calculate completed appointment hours and estimated workload percentages.

    Monthly denominator is prorated by the number of calendar days included
    in the selected analysis period. For a complete calendar month it is
    160 hours per veterinarian.
    """
    veterinarians = _get_veterinarians()
    appointments = _load_completed_appointments(start_date, end_date)
    months = _month_periods(start_date, end_date)

    if appointments.empty:
        monthly_hours = pd.DataFrame(0.0, index=months, columns=veterinarians)
    else:
        monthly_hours = (
            appointments.pivot_table(
                index="month_start",
                columns="vet_name",
                values="booked_hours",
                aggfunc="sum",
                fill_value=0,
            )
            .reindex(index=months, columns=veterinarians, fill_value=0)
        )

    # Prorate the estimated 160-hour monthly capacity for partial months.
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    available_hours = []
    for month_start in months:
        days_in_month = calendar.monthrange(month_start.year, month_start.month)[1]
        month_end = month_start + pd.offsets.MonthBegin(1)
        overlap_start = max(start, month_start)
        overlap_end = min(end, month_end)
        included_days = max(0, (overlap_end - overlap_start).days)
        available_hours.append(
            AVAILABLE_HOURS_PER_VET_PER_MONTH * included_days / days_in_month
        )

    denominator = pd.Series(available_hours, index=months).replace(0, pd.NA)
    workload = monthly_hours.div(denominator, axis=0) * 100
    clinic_average = workload.mean(axis=1)

    month_labels = [month.strftime("%b %Y") for month in months]
    monthly_hours.index = month_labels
    workload.index = month_labels
    clinic_average.index = month_labels

    return veterinarians, monthly_hours, workload, clinic_average, len(appointments)


# ------------------------------------------------------------
# 3. Plotly figure
# ------------------------------------------------------------
def create_figure(start_date, end_date, selected_vet=ALL_VETS):
    veterinarians, monthly_hours, workload, clinic_average, _ = calculate_workload(
        start_date, end_date
    )
    fig = go.Figure()

    for index, vet in enumerate(veterinarians):
        selected = selected_vet == ALL_VETS or selected_vet == vet
        values = workload[vet].fillna(0).round(2).tolist()
        fig.add_trace(
            go.Scatter(
                x=workload.index.tolist(),
                y=values,
                mode="lines+markers",
                name=vet,
                line=dict(
                    color=PALETTE[index % len(PALETTE)],
                    width=3 if selected else 1.7,
                ),
                marker=dict(size=6),
                opacity=1.0 if selected else 0.22,
                customdata=monthly_hours[vet].round(2).tolist(),
                hovertemplate=(
                    f"<b>{vet}</b><br>"
                    "Month: %{x}<br>"
                    "Workload: %{y:.1f}%<br>"
                    "Completed hours: %{customdata:.1f}<extra></extra>"
                ),
            )
        )

    fig.add_trace(
        go.Scatter(
            x=workload.index.tolist(),
            y=clinic_average.fillna(0).round(2).tolist(),
            mode="lines",
            name="Clinic average",
            line=dict(color="#4B4B4B", width=2.2, dash="dash"),
            hovertemplate="Month: %{x}<br>Clinic average: %{y:.1f}%<extra></extra>",
        )
    )

    fig.add_hline(
        y=THRESHOLD,
        line_dash="dot",
        line_color="#D49A68",
        line_width=2,
        annotation_text="90% workload threshold",
        annotation_position="top left",
    )

    fig.update_layout(
        title=dict(text="Veterinarian Workload Over Time", x=0.02, xanchor="left"),
        xaxis=dict(title="Month", showgrid=False, zeroline=False),
        yaxis=dict(title="Workload (%)", ticksuffix="%", dtick=10, rangemode="tozero",
                   gridcolor="#E8E8E8", zeroline=False),
        template="plotly_white",
        hovermode="x unified",
        height=470,
        margin=dict(l=65, r=25, t=75, b=95),
        legend=dict(orientation="h", yanchor="top", y=-0.22, x=0, title_text=""),
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(family="Arial, sans-serif", color="#333333", size=12),
    )
    return fig


def update_dashboard(selected_vet=ALL_VETS, start_date="2026-01-01",
                     end_date="2026-11-01"):
    """Standalone-compatible helper; end_date is exclusive."""
    fig = create_figure(start_date, end_date, selected_vet)
    veterinarians, _, workload, _, completed_count = calculate_workload(
        start_date, end_date
    )
    selected_vets = veterinarians if selected_vet == ALL_VETS else [selected_vet]
    selected_vets = [vet for vet in selected_vets if vet in workload.columns]

    if not selected_vets or workload.empty:
        note = "No completed appointments were found in the selected analysis period."
    else:
        selected_workload = workload[selected_vets]
        highest = float(selected_workload.max().max()) if not selected_workload.empty else 0
        over_threshold = int(
            (selected_workload >= THRESHOLD).any(axis=1).sum()
        )
        subject = selected_vet if selected_vet != ALL_VETS else "The clinic"
        if over_threshold:
            note = (
                f"{subject}: workload reaches or exceeds {THRESHOLD}% "
                f"in {over_threshold} month(s). Review actual work schedules "
                "and staffing capacity before making a hiring decision."
            )
        else:
            note = (
                f"{subject}: no selected veterinarian reaches the {THRESHOLD}% "
                f"threshold. The highest monthly workload is {highest:.1f}% "
                "under the estimated 160-hour-per-month assumption."
            )
        note += (
            f" Completed appointments analyzed: {completed_count}. "
            "This is an estimated workload measure, not a confirmed staffing "
            "capacity assessment."
        )
    return fig, note


# ------------------------------------------------------------
# 4. Integration API used by app.py
# ------------------------------------------------------------
def build_layout(compact=True):
    return html.Div(
        [
            html.Div(
                [
                    html.Label("Veterinarian:", htmlFor="vet-filter"),
                    dcc.Dropdown(
                        id="vet-filter",
                        options=[{"label": ALL_VETS, "value": ALL_VETS}]
                        + [{"label": vet, "value": vet} for vet in _get_veterinarians()],
                        value=ALL_VETS,
                        clearable=False,
                        style={"maxWidth": "340px"},
                    ),
                ],
                className="clinic-fields",
            ),
            dcc.Graph(id="workload-chart", config={"displayModeBar": False,
                                                   "responsive": True}),
            html.Footer(
                [
                    html.P(
                        "Workload = completed appointment hours ÷ estimated "
                        "available working hours × 100%."
                    ),
                    html.P(
                        "Estimated capacity: 160 available hours per veterinarian "
                        "per full calendar month, prorated for partial months. "
                        "This is an assumption, not actual staff schedule data. "
                        "Only Completed appointments are included; Canceled "
                        "appointments are excluded."
                    ),
                    html.Div(id="decision-note"),
                ]
            ),
        ],
        className="workload-view",
    )


def register_callbacks(app, periods):
    @app.callback(
        Output("workload-chart", "figure"),
        Output("decision-note", "children"),
        Input("vet-filter", "value"),
        Input("dvc-period-dropdown", "value"),
    )
    def _update_workload_view(selected_vet, selected_period):
        start_date, end_date = periods[selected_period]
        return update_dashboard(
            selected_vet,
            start_date=str(start_date),
            end_date=str(end_date),
        )


# Optional aliases retained for compatibility with older code.
VETS = _get_veterinarians()
