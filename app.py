"""Run the integrated clinic dashboard with python app.py."""

import sqlite3
from contextlib import closing

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, dcc, html
from dash.exceptions import PreventUpdate

from scripts import demand_vs_coverage as demand
from scripts import service_demand as services
from scripts import species_coverage as species
from scripts.time_blocks import TIME_BLOCKS, get_time_block



PERIODS = demand.PERIOD_RANGES


# The standalone workload module opens a different database at import time.
# Keep the integrated view read-only and use the same 160-hour assumption.
MONTHLY_HOURS = 160
THRESHOLD = 90
COLORS = ["#285E4B", "#6FAF95", "#A6C49C", "#AAB4B1", "#86A99C"]


def monthly_workload():
    with closing(sqlite3.connect(demand.DB_PATH.as_uri() + "?mode=ro", uri=True)) as db:
        rows = pd.read_sql_query("""
            SELECT substr(a.start_time, 1, 7) AS month, v.vet_name,
                   SUM((julianday(a.end_time) - julianday(a.start_time)) * 24) AS hours
            FROM Appointment a JOIN Veterinarian v USING (vet_id)
            WHERE lower(trim(a.status)) = 'completed' AND a.end_time IS NOT NULL
            GROUP BY month, v.vet_name
        """, db)
    hours = rows.pivot(index="month", columns="vet_name", values="hours")
    return hours.fillna(0) * 100 / MONTHLY_HOURS


def field(label, key, options, value):
    return html.Div([
        html.Label(label, htmlFor=key),
        dcc.Dropdown(id=key, options=list(options), value=value,
                     clearable=False, searchable=False),
    ], className="clinic-field")


def graph(key):
    return dcc.Graph(id=key, responsive=True, config={"displayModeBar": False})


def panel(number, title, children):
    return html.Section([
        html.H2([html.Span(number), title]), *children,
    ], className="clinic-panel")


def block_demand(appointments, blocks):
    """Average daily counts over every calendar day, including zero-visit days."""
    daily = (appointments[appointments["status"].eq("completed")]
             .groupby(["date", "time"])
             .agg(appointments=("app_id", "nunique"), vets=("vet_id", "nunique")))
    frames = []
    for period, (start, end) in PERIODS.items():
        dates = pd.date_range(start, end)
        grid = pd.MultiIndex.from_product([dates, blocks], names=["date", "time_block"])
        counts = daily.rename_axis(grid.names).reindex(grid, fill_value=0).reset_index()
        counts["weekday"] = counts["date"].dt.day_name()
        cols = ["appointments", "vets"]
        for group in [["weekday", "time_block"], ["time_block"]]:
            means = counts.groupby(group)[cols].mean().reset_index()
            if "weekday" not in means:
                means["weekday"] = "All Weekdays"
            means["period"] = period
            means["appts_per_vet"] = means.appointments.div(
                means.vets.where(means.vets > 0)).fillna(0).round(1)
            frames.append(means.rename(columns={
                "appointments": "avg_appointments", "vets": "avg_assigned_vets"
            }).round(1))
    return pd.concat(frames, ignore_index=True)


def create_app():
    app = Dash(__name__, title="Pet Clinic | Workforce planning", update_title=None)
    appointments = species.load_appointments(species.DB_PATH)
    appointments["time"] = appointments["start_time"].map(get_time_block)
    times = TIME_BLOCKS
    # The standalone View 01 callback validates clicks against these module settings.
    demand.TIME_BLOCKS = list(times)
    demand.DEFAULT_SELECTED_BLOCK = times[-1]
    workload = monthly_workload()
    all_vets = "All veterinarians"
    app.layout = html.Main([
        html.Header([
            html.H1("Veterinary workforce planning"),
            field("Analysis period · All views", "dvc-period-dropdown",
                  PERIODS, next(iter(PERIODS))),
        ], className="clinic-header"),
        html.Div([
            panel("01", "Appointment demand & vet coverage", [
                html.Div([
                    field("Weekday", "dvc-weekday-dropdown", demand.WEEKDAY_OPTIONS, "Monday"),
                    field("Time block", "dvc-timeblock-dropdown", ["All", *times],
                          demand.DEFAULT_SELECTED_BLOCK),
                ], className="clinic-fields"),
                graph("dvc-demand-coverage-chart"),
                html.Footer([
                    html.H3("Appointments per assigned vet"),
                    html.Div(id="dvc-ratio-cards-container"),
                    html.Div(id="dvc-selected-block-banner"),
                ]),
            ]),
            panel("02", "Veterinarian workload over time", [
                html.Div([field("Veterinarian", "vet-filter", [all_vets, *workload.columns],
                                all_vets)], className="clinic-fields"),
                graph("workload-chart"),
                html.Footer([
                    html.H3("Workload estimate · 160 hours per vet per month"),
                    html.P("Completed appointment hours divided by assumed working hours. "
                           "The clinic average includes all veterinarians."),
                    html.Div(id="decision-note"),
                ]),
            ]),
            panel("03", "Service demand & specialty coverage",
                  [services.build_layout(compact=True)]),
            panel("04", "Species demand & vet coverage", [
                html.Div([
                    field("Weekday", "weekday", species.WEEKDAYS, "Monday"),
                    field("Time block", "start-time", times, times[-1]),
                    field("Show", "species-mode", [
                        {"label": "Avg. visits", "value": "average_visits"},
                        {"label": "Vets observed", "value": "vets"},
                    ], "average_visits"),
                ], className="clinic-fields"),
                graph("species-chart"),
                html.Footer([
                    html.H3(id="block-title"),
                    html.Div(id="block-details"),
                ]),
            ]),
        ], className="clinic-grid"),
    ], className="clinic-dashboard")

    demand.register_callbacks(app, block_demand(appointments, times))
    services.register_callbacks(app, periods=PERIODS)

    @app.callback(
        Output("workload-chart", "figure"), Output("decision-note", "children"),
        Input("vet-filter", "value"), Input("dvc-period-dropdown", "value"),
    )
    def update_workload(selected_vet, period):
        start, end = PERIODS[period]
        months = pd.period_range(start, end, freq="M")
        values = workload.reindex(months.astype(str), fill_value=0)
        labels = months.strftime("%b").tolist()
        fig = go.Figure()
        for index, vet in enumerate(values):
            active = selected_vet in (all_vets, vet)
            fig.add_scatter(
                x=labels, y=values[vet].round(2).tolist(), name=vet, mode="lines+markers",
                line=dict(color=COLORS[index % len(COLORS)], width=3 if active else 1.7),
                opacity=1 if active else 0.22, marker_size=6,
                hovertemplate="%{y:.1f}%<extra>%{fullData.name}</extra>",
            )
        fig.add_scatter(x=labels, y=values.mean(axis=1).round(2).tolist(),
                        name="Clinic average", mode="lines",
                        line=dict(color="#4B4B4B", dash="dash"))
        fig.add_hline(y=THRESHOLD, line_dash="dot", line_color="#D49A68",
                      annotation_text=f"{THRESHOLD}% workload threshold",
                      annotation_position="top left", annotation_font_color="#B86926")
        selected = values if selected_vet == all_vets else values[[selected_vet]]
        peak = selected.max().max()
        count = (selected >= THRESHOLD).any(axis=1).sum()
        note = (f"Peak monthly workload · {peak:.1f}%   ·   "
                f"Months at or above {THRESHOLD}% · {count} of {len(months)}")
        fig.update_layout(
            template="plotly_white", hovermode="x unified",
            yaxis=dict(range=[0, max(100, peak + 5, values.max().max())],
                       ticksuffix="%", dtick=20),
            title_text="", margin=dict(t=15, l=54, b=32, r=12),
            font=dict(size=11), xaxis_title=None, yaxis_title=None,
            legend=dict(orientation="h", y=-0.16, yanchor="top", font=dict(size=10)),
        )
        return fig, note

    @app.callback(Output("start-time", "value"), Input("species-chart", "clickData"),
                  prevent_initial_call=True)
    def select_slot(click):
        points = (click or {}).get("points", [])
        if not points or points[0].get("x") not in times:
            raise PreventUpdate
        return points[0]["x"]

    @app.callback(
        Output("species-chart", "figure"), Output("block-title", "children"),
        Output("block-details", "children"),
        Input("dvc-period-dropdown", "value"), Input("weekday", "value"),
        Input("start-time", "value"), Input("species-mode", "value"),
    )
    def update_species(period, weekday, slot, metric):
        summary, days = species.summarize_coverage(appointments, *PERIODS[period], weekday, times)
        fig = species.block_heatmap(summary, times, slot, days, metric=metric)
        fig.update_xaxes(tickfont_size=11)
        fig.update_layout(margin=dict(l=65, r=12, t=8, b=48))
        fig.update_traces(colorbar_y=-0.17, colorbar_thickness=7, selector=dict(type="heatmap"))
        return fig, f"Visit details · {weekday} {slot}", species.block_details(summary, slot, days)

    return app


if __name__ == "__main__":
    create_app().run(debug=False)
