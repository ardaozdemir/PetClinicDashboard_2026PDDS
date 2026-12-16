"""Species demand and veterinarian coverage for the integrated or standalone dashboard."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, ctx, dcc, html
from dash.exceptions import PreventUpdate

if __package__:
    from .time_blocks import TIME_BLOCKS, get_time_block
else:
    from time_blocks import TIME_BLOCKS, get_time_block


DB_PATH = Path(__file__).resolve().parents[1] / "data" / "pet_clinic.db"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ALL_DAYS = "All days"
ALL_SERVICES = "All services"
INK = "#182e2a"
METRICS = {
    "average_visits": "Avg. visits",
    "vets": "Qualified vets",
    "average_vets": "Avg. qualified vets per day",
}


def load_inputs(database):
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        appointments = pd.read_sql_query(
            """
            SELECT a.app_id, a.start_time, a.vet_id,
                   COALESCE(NULLIF(TRIM(p.species), ''), 'Unknown') AS species
            FROM Appointment AS a
            LEFT JOIN Pet AS p ON p.pet_id = a.pet_id
            WHERE lower(trim(a.status)) = 'completed'
            """,
            connection,
            parse_dates=["start_time"],
        )
        veterinarians = pd.read_sql_query(
            "SELECT vet_id, vet_name, animals, specialty FROM Veterinarian", connection
        )
        services = pd.read_sql_query(
            """
            SELECT DISTINCT aps.app_id, s.category
            FROM AppointmentService AS aps
            JOIN Service AS s ON s.service_id = aps.service_id
            WHERE s.category IS NOT NULL
            """,
            connection,
        )

    appointments = appointments.dropna(subset=["start_time"]).copy()
    appointments["date"] = appointments["start_time"].dt.normalize()
    appointments["weekday"] = appointments["start_time"].dt.day_name()
    appointments["time"] = appointments["start_time"].map(get_time_block)
    veterinarians["animals"] = veterinarians["animals"].fillna("").str.split(",").map(normalize_tags)
    veterinarians["specialty"] = veterinarians["specialty"].fillna("").str.split(",").map(normalize_tags)
    return appointments, veterinarians, services


def normalize_tags(tags):
    return {tag.strip().casefold() for tag in tags if tag.strip()}


def summarize_coverage(appointments, veterinarians, services, first, last, weekday, category):
    dates = pd.date_range(first, last)
    species = appointments.groupby("species")["app_id"].nunique().sort_values(ascending=False).index
    blocks = pd.MultiIndex.from_product([species, TIME_BLOCKS], names=["species", "time"])
    matching = appointments.loc[appointments["date"].between(first, last)]
    if weekday != ALL_DAYS:
        dates = dates[dates.day_name() == weekday]
        matching = matching.loc[matching["weekday"].eq(weekday)]

    demand = matching
    eligible_vets = veterinarians
    if category != ALL_SERVICES:
        demand = matching.loc[matching["app_id"].isin(services.loc[services["category"].eq(category), "app_id"])]
        specialty = category.casefold()
        eligible_vets = veterinarians.loc[veterinarians["specialty"].map(lambda tags: specialty in tags)]

    visits = demand.groupby(["species", "time"])["app_id"].nunique().reindex(blocks, fill_value=0)
    observed_assignments = matching[["vet_id", "date", "time"]].drop_duplicates()
    coverage = observed_assignments.merge(eligible_vets[["vet_id", "vet_name", "animals"]], on="vet_id")
    coverage = coverage.explode("animals")
    by_species_block = coverage.groupby(["animals", "time"])
    counts = by_species_block["vet_id"].nunique()
    names = by_species_block["vet_name"].agg(lambda group: ", ".join(sorted(set(group))))
    # Each row represents one qualified vet on one date in one block for one species.
    vet_days = by_species_block.size()
    coverage_index = pd.MultiIndex.from_arrays(
        [blocks.get_level_values("species").str.casefold(), blocks.get_level_values("time")]
    )

    summary = visits.to_frame("visits")
    day_count = len(dates)
    denominator = day_count or float("nan")
    summary["average_visits"] = summary["visits"] / denominator
    summary["vets"] = counts.reindex(coverage_index, fill_value=0).to_numpy()
    summary["average_vets"] = vet_days.reindex(coverage_index, fill_value=0).to_numpy() / denominator
    summary["vet_names"] = names.reindex(coverage_index, fill_value="").to_numpy()
    return summary, day_count


def block_heatmap(summary, selected_block, days, *, metric):
    figure = go.Figure(layout=dict(template="plotly_white", height=300, font=dict(color=INK),
                                   margin=dict(l=70, r=15, t=10, b=67)))
    if not days or summary.empty:
        figure.update_xaxes(visible=False)
        figure.update_yaxes(visible=False)
        message = "This weekday falls outside the selected period." if not days else "No completed appointments."
        figure.add_annotation(x=0.5, y=0.5, xref="paper", yref="paper", text=message, showarrow=False)
        return figure

    species = summary.index.get_level_values("species").unique().tolist()
    values = summary[metric].unstack("time").reindex(index=species, columns=TIME_BLOCKS)
    distinct_vets = metric == "vets"
    value_format = "d" if distinct_vets else ".2f"
    peak = max(1, float(values.max().max()))
    hover_label = "Qualified vets observed" if distinct_vets else METRICS[metric]
    hover = f"<b>%{{y}} · %{{x}}</b><br>{hover_label}: %{{z:{value_format}}}"
    names = None
    if distinct_vets:
        names = summary["vet_names"].unstack("time").reindex(index=species, columns=TIME_BLOCKS).to_numpy().tolist()
        hover += "<br>%{customdata}"
    figure.add_heatmap(
        x=list(TIME_BLOCKS), y=species, z=values.to_numpy().tolist(),
        zmin=0, zmax=peak, xgap=4, ygap=4,
        colorscale=[[0, "#edf5f0"], [0.49, "#80b9a7"], [0.50, "#3b806d"], [1, "#0c5348"]],
        colorbar=dict(orientation="h", x=1, xanchor="right", y=-0.22, yanchor="top", len=0.46,
                      thickness=9, tickvals=[0, peak], tickformat=value_format, outlinewidth=0),
        customdata=names,
        hovertemplate=hover + "<extra></extra>",
    )
    for species_name, row in values.iterrows():
        for time_block, value in row.items():
            figure.add_annotation(x=time_block, y=species_name, text=format(value, value_format), showarrow=False,
                                  font=dict(color="white" if value >= peak / 2 else INK))

    column = TIME_BLOCKS.index(selected_block)
    figure.add_vrect(x0=column - 0.48, x1=column + 0.48, line=dict(color="#b97022", width=2))
    figure.update_xaxes(type="category", tickvals=list(TIME_BLOCKS), showgrid=False, fixedrange=True)
    figure.update_yaxes(categoryarray=species, categoryorder="array", autorange="reversed",
                        automargin=True, showgrid=False, fixedrange=True)
    return figure


def block_details(summary, selected_block, days):
    if not days or summary.empty:
        return html.P("No block details for this selection.")

    details = summary.xs(selected_block, level="time")
    headings = ("Species", "Completed visits", "Avg. visits", "Qualified vets observed", "Avg. qualified vets per day")
    cell_style = {"padding": "6px", "borderBottom": "1px solid #e4ebe6"}
    return [
        html.P(f"{details['visits'].sum():,} completed visits. Averages use all {days} matching calendar dates."),
        html.Table([
            html.Thead(html.Tr([html.Th(label, scope="col", style=cell_style) for label in headings]),
                       style={"backgroundColor": "#eef5f0"}),
            html.Tbody([html.Tr([
                html.Th(row.Index, scope="row", style=cell_style),
                html.Td(f"{row.visits:,}", style=cell_style),
                html.Td(f"{row.average_visits:.2f}", style=cell_style),
                html.Td(f"{row.vets:,}", title=row.vet_names or None, style=cell_style),
                html.Td(f"{row.average_vets:.2f}", style=cell_style),
            ]) for row in details.itertuples()]),
        ], style={"width": "100%", "borderCollapse": "collapse", "textAlign": "left"},
            **{"aria-label": "Species demand and qualified veterinarians for the selected block"}),
        html.P("Daily coverage counts each qualified vet with a completed appointment once per date and block. "
               "The average includes dates with zero observed vets. "
               "A service filter also matches their registered specialty."),
    ]


def field(label, field_id, options, default, *, style=None):
    return html.Div([
        html.Label(label, htmlFor=field_id),
        dcc.Dropdown(id=field_id, options=options, value=default, clearable=False, searchable=False),
    ], className="clinic-field", style=style)


def build_layout(compact=False, *, database=DB_PATH):
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        categories = [row[0] for row in connection.execute(
            "SELECT DISTINCT category FROM Service WHERE category IS NOT NULL ORDER BY category"
        )]

    controls = [
        field("Weekday", "species-weekday", [ALL_DAYS, *WEEKDAYS], "Monday"),
        field("Time block", "species-time-block", list(TIME_BLOCKS), "Evening"),
        field("Service category", "species-category", [ALL_SERVICES, *categories], ALL_SERVICES),
    ]
    if compact:
        controls.append(field("Show", "species-metric", METRICS, "average_visits", style={"minWidth": "198px"}))

    graphs = [dcc.Graph(id="species-chart", responsive=True, config={"displayModeBar": False})]
    if not compact:
        graphs = [
            html.H2("Species Demand"),
            graphs[0],
            html.H2("Qualified veterinarian coverage"),
            dcc.Graph(id="species-coverage-chart", responsive=True, config={"displayModeBar": False}),
        ]

    return html.Div([
        html.H1("Species Demand & Vet Coverage") if not compact else None,
        html.Div(controls, className="clinic-fields"),
        *graphs,
        html.Footer([html.H3(id="species-block-title"), html.Div(id="species-block-details")],
                    **{"aria-live": "polite"}),
    ])


def register_callbacks(app, periods=None, *, database=DB_PATH):
    appointments, veterinarians, services = load_inputs(database)
    integrated = periods is not None

    click_inputs = [Input("species-chart", "clickData")]
    if not integrated:
        click_inputs.append(Input("species-coverage-chart", "clickData"))

    @app.callback(Output("species-time-block", "value"), *click_inputs, prevent_initial_call=True)
    def select_block(*_):
        selection = ctx.triggered[0]["value"]
        points = selection.get("points", []) if selection else []
        if not points or points[0].get("x") not in TIME_BLOCKS:
            raise PreventUpdate
        return points[0]["x"]

    def figures_and_details(first, last, weekday, selected_block, category, metrics):
        if not first or not last or first > last or weekday not in [ALL_DAYS, *WEEKDAYS]:
            raise PreventUpdate
        if selected_block not in TIME_BLOCKS or category is None:
            raise PreventUpdate
        summary, days = summarize_coverage(appointments, veterinarians, services, first, last, weekday, category)
        figures = [block_heatmap(summary, selected_block, days, metric=metric) for metric in metrics]
        title = f"Visit details · {weekday} · {selected_block}"
        return (*figures, title, block_details(summary, selected_block, days))

    detail_outputs = [Output("species-block-title", "children"), Output("species-block-details", "children")]
    filters = [Input("species-weekday", "value"), Input("species-time-block", "value"),
               Input("species-category", "value")]
    if integrated:
        @app.callback(Output("species-chart", "figure"), *detail_outputs,
                      Input("dvc-period-dropdown", "value"), *filters, Input("species-metric", "value"))
        def update_integrated(period, weekday, selected_block, category, metric):
            if period not in periods or metric not in METRICS:
                raise PreventUpdate
            return figures_and_details(*periods[period], weekday, selected_block, category, [metric])
    else:
        @app.callback(Output("species-chart", "figure"), Output("species-coverage-chart", "figure"),
                      *detail_outputs, Input("species-dates", "start_date"), Input("species-dates", "end_date"),
                      *filters)
        def update_standalone(first, last, weekday, selected_block, category):
            return figures_and_details(first, last, weekday, selected_block, category, ("average_visits", "vets"))


def create_app(database=DB_PATH):
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        first, last = connection.execute(
            "SELECT date(min(start_time)), date(max(start_time)) FROM Appointment"
        ).fetchone()
    if not first:
        raise ValueError("The database contains no appointments with valid start times.")

    app = Dash(__name__, title="Species Demand & Vet Coverage", update_title=None)
    app.layout = html.Main([
        html.Label("Appointment dates", htmlFor="species-dates"),
        dcc.DatePickerRange(id="species-dates", start_date=first, end_date=last, min_date_allowed=first,
                            max_date_allowed=last, minimum_nights=0, updatemode="bothdates"),
        build_layout(database=database),
    ], className="clinic-dashboard", style={"maxWidth": "1000px", "margin": "24px auto", "padding": "0 16px"})
    register_callbacks(app, database=database)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DB_PATH, help="Path to the clinic SQLite file")
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"SQLite file not found: {args.database}")
    create_app(args.database).run(host="127.0.0.1", port=args.port)
