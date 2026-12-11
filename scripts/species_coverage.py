"""Run this standalone Dash view with python scripts/species_coverage.py."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, ctx, dcc, html
from dash.exceptions import PreventUpdate


DB_PATH = Path(__file__).resolve().parents[1] / "data" / "pet_clinic.db"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
INK = "#182e2a"


def load_appointments(database):
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        appointments = pd.read_sql_query(
            """
            SELECT a.app_id, a.start_time, a.vet_id, lower(trim(a.status)) AS status,
                   COALESCE(NULLIF(TRIM(p.species), ''), 'Unknown') AS species
            FROM Appointment AS a
            LEFT JOIN Pet AS p ON p.pet_id = a.pet_id
            """,
            connection,
            parse_dates=["start_time"],
        )
    appointments = appointments.dropna(subset=["start_time"]).copy()
    appointments["date"] = appointments["start_time"].dt.normalize()
    appointments["weekday"] = appointments["start_time"].dt.dayofweek
    appointments["time"] = appointments["start_time"].dt.strftime("%H:%M")
    return appointments


def summarize_coverage(appointments, first, last, weekday, times):
    weekday_number = WEEKDAYS.index(weekday)
    days = int((pd.date_range(first, last).dayofweek == weekday_number).sum())
    completed = appointments.loc[
        appointments["status"].eq("completed") & appointments["date"].between(first, last)
    ]
    species = completed.groupby("species")["app_id"].nunique().sort_values(ascending=False).index
    blocks = pd.MultiIndex.from_product([species, times], names=["species", "time"])
    matching = completed.loc[completed["weekday"].eq(weekday_number)]
    summary = matching.groupby(["species", "time"]).agg(
        visits=("app_id", "nunique"), vets=("vet_id", "nunique"),
    ).reindex(blocks, fill_value=0)
    summary["average_visits"] = summary["visits"] / (days or float("nan"))
    return summary, days


def block_heatmap(summary, times, selected_time, days, *, metric):
    figure = go.Figure(layout=dict(template="plotly_white", height=300, font=dict(color=INK),
                                   margin=dict(l=72, r=15, t=10, b=72)))
    if not days or summary.empty:
        figure.update_xaxes(visible=False)
        figure.update_yaxes(visible=False)
        message = "This weekday falls outside the selected dates." if not days else "No completed appointments."
        figure.add_annotation(x=0.5, y=0.5, xref="paper", yref="paper", text=message, showarrow=False)
        return figure

    species = summary.index.get_level_values("species").unique().tolist()
    values = summary[metric].unstack("time").reindex(index=species, columns=times)
    demand = metric == "average_visits"
    value_format = ".2f" if demand else "d"
    hover_label = "Average completed visits" if demand else "Distinct vets with completed visits"
    peak = max(1, float(values.max().max()))
    figure.add_heatmap(
        x=list(times), y=species, z=values.to_numpy().tolist(), zmin=0, zmax=peak, xgap=4, ygap=4,
        colorscale=[[0, "#edf5f0"], [0.49, "#80b9a7"], [0.50, "#3b806d"], [1, "#0c5348"]],
        colorbar=dict(orientation="h", x=1, xanchor="right", y=-0.24, yanchor="top", len=0.46,
                      thickness=9, tickvals=[0, peak], tickformat=value_format, outlinewidth=0),
        hovertemplate="<b>%{y} · %{x}</b><br>" + hover_label + ": %{z:" + value_format + "}<extra></extra>",
    )
    for species_name, row in values.iterrows():
        for start_time, value in row.items():
            figure.add_annotation(x=start_time, y=species_name, text=format(value, value_format), showarrow=False,
                                  font=dict(color="white" if value >= peak / 2 else INK))

    column = times.index(selected_time)
    figure.add_vrect(x0=column - 0.48, x1=column + 0.48, line=dict(color="#b97022", width=2))
    figure.update_xaxes(type="category", tickvals=list(times), showgrid=False, fixedrange=True)
    figure.update_yaxes(categoryarray=species, categoryorder="array", autorange="reversed",
                        automargin=True, showgrid=False, fixedrange=True)
    return figure


def block_details(summary, selected_time, days):
    if not days or summary.empty:
        return None

    details = summary.xs(selected_time, level="time")
    headings = ("Species", "Completed visits", "Avg. visits", "Vets observed")
    cell_style = {"padding": "8px", "borderBottom": "1px solid #e4ebe6"}
    return [
        html.P(f"{details['visits'].sum():,} completed visits. Averages use all {days} matching calendar dates."),
        html.Table([
            html.Thead(html.Tr([html.Th(label, scope="col", style=cell_style) for label in headings]),
                       style={"backgroundColor": "#eef5f0"}),
            html.Tbody([html.Tr([
                html.Th(row.Index, scope="row", style=cell_style),
                html.Td(f"{row.visits:,}", style=cell_style),
                html.Td(f"{row.average_visits:.2f}", style=cell_style),
                html.Td(f"{row.vets:,}", style=cell_style),
            ]) for row in details.itertuples()]),
        ], style={"width": "100%", "borderCollapse": "collapse", "textAlign": "left"},
            **{"aria-label": "Species demand and historical veterinarian coverage"}),
    ]


def create_app(database=DB_PATH):
    appointments = load_appointments(database)
    if appointments.empty:
        raise ValueError("The database contains no appointments with valid start times.")
    first = appointments["date"].min().date().isoformat()
    last = appointments["date"].max().date().isoformat()
    times = tuple(sorted(appointments["time"].unique()))

    app = Dash(__name__, title="Species Demand & Expertise Coverage", update_title=None)
    app.layout = html.Main([
        html.H1("Species Demand & Expertise Coverage"),
        html.P("Compare appointment demand and historical veterinarian coverage by species and start time."),
        html.Div([
            html.Div([
                html.Div("Appointment dates"),
                dcc.DatePickerRange(id="dates", start_date=first, end_date=last, min_date_allowed=first,
                                    max_date_allowed=last, minimum_nights=0, updatemode="bothdates"),
            ]),
            html.Div([
                html.Label("Weekday", htmlFor="weekday"),
                dcc.Dropdown(id="weekday", options=list(WEEKDAYS), value="Monday", clearable=False),
            ], style={"minWidth": "140px"}),
            html.Div([
                html.Label("Start time", htmlFor="start-time"),
                dcc.Dropdown(id="start-time", options=list(times), value=times[0], clearable=False),
            ], style={"minWidth": "120px"}),
        ], style={"display": "flex", "flexWrap": "wrap", "gap": "12px"}),
        html.H2("Species Demand"),
        html.P("Average completed appointments per occurrence of the selected weekday and start time."),
        dcc.Graph(id="demand-chart", responsive=True, style={"height": "300px"},
                  config={"displayModeBar": False}),
        html.H2("Historical veterinarian coverage"),
        html.P("Each cell counts distinct vets with completed visits during the selected dates."),
        dcc.Graph(id="coverage-chart", responsive=True, style={"height": "300px"},
                  config={"displayModeBar": False}),
        html.P("Confirm qualifications and rostered availability before assigning staff."),
        html.H2(id="block-title"),
        html.Div(id="block-details", **{"aria-live": "polite"}),
    ], style={"maxWidth": "1000px", "margin": "24px auto", "padding": "0 16px",
              "fontFamily": "system-ui, sans-serif", "color": INK})

    @app.callback(Output("start-time", "value"), Input("demand-chart", "clickData"),
                  Input("coverage-chart", "clickData"),
                  prevent_initial_call=True)
    def select_time(demand_selection, coverage_selection):
        selection = demand_selection if ctx.triggered_id == "demand-chart" else coverage_selection
        points = selection.get("points", []) if selection else []
        if not points or points[0].get("x") not in times:
            raise PreventUpdate
        return points[0]["x"]

    @app.callback(
        Output("demand-chart", "figure"), Output("coverage-chart", "figure"),
        Output("block-title", "children"), Output("block-details", "children"),
        Input("dates", "start_date"), Input("dates", "end_date"),
        Input("weekday", "value"), Input("start-time", "value"),
    )
    def update_coverage(first, last, weekday, selected_time):
        if not first or not last or first > last or weekday not in WEEKDAYS or selected_time not in times:
            raise PreventUpdate
        summary, days = summarize_coverage(appointments, first, last, weekday, times)
        return (block_heatmap(summary, times, selected_time, days, metric="average_visits"),
                block_heatmap(summary, times, selected_time, days, metric="vets"),
                f"Selected time block · {weekday} {selected_time}",
                block_details(summary, selected_time, days))

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DB_PATH, help="Path to the clinic SQLite file")
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"SQLite file not found: {args.database}")
    create_app(args.database).run(host="127.0.0.1", port=args.port)
