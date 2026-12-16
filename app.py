"""Dashboard shell. Each team member owns their data, metrics and figures.

For a fully self-contained view, expose build_layout(compact=True) and
register_callbacks(app, periods=...). The shared period input is
dvc-period-dropdown.value. Existing standalone APIs are wired below.
"""
from importlib import import_module
from inspect import signature

from dash import Dash, Input, Output, dcc, html
from dash.exceptions import PreventUpdate

from scripts import demand_vs_coverage as demand
from scripts import service_demand as services
from scripts import species_coverage as species
from scripts.time_blocks import TIME_BLOCKS

PERIODS = demand.PERIOD_RANGES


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


def pending(owner, reason):
    return [html.Div([
        html.Strong(f"Pending update · {owner}"),
        html.P(reason),
    ], role="status", style={"background": "#eef6f1", "padding": "16px",
                             "borderRadius": "8px", "color": "#425f55"})]


def integrated_view(app, module):
    layout = module.build_layout(compact=True)
    module.register_callbacks(app, periods=PERIODS)
    return [layout]


def supports_integration(module):
    return (hasattr(module, "build_layout") and hasattr(module, "register_callbacks")
            and "compact" in signature(module.build_layout).parameters
            and "periods" in signature(module.register_callbacks).parameters)


def demand_view(app):
    if supports_integration(demand):
        return integrated_view(app, demand)
    if tuple(demand.TIME_BLOCKS) != tuple(TIME_BLOCKS):
        return pending("Enrico", "View 01 still uses individual start times. "
                       "Update the demand calculation and controls to use the shared time blocks.")
    data = demand.load_demand_coverage_data()
    if set(data["time_block"]) != set(TIME_BLOCKS):
        return pending("Enrico", "The demand data does not cover all four time blocks.")
    demand.register_callbacks(app, data)
    return [
        html.Div([
            field("Weekday", "dvc-weekday-dropdown", demand.WEEKDAY_OPTIONS, "Monday"),
            field("Time block", "dvc-timeblock-dropdown", demand.TIME_BLOCK_FILTER_OPTIONS,
                  demand.DEFAULT_SELECTED_BLOCK),
        ], className="clinic-fields"),
        graph("dvc-demand-coverage-chart"),
        html.Footer([
            html.H3("Appointments per assigned vet"),
            html.Div(id="dvc-ratio-cards-container"),
            html.Div(id="dvc-selected-block-banner"),
        ]),
    ]


def workload_view(app):
    # The original standalone script opens its own database on import.
    try:
        workload = import_module("veterinarian_workload_from_db_only")
    except FileNotFoundError as error:
        app.logger.warning("View 02 unavailable: %s", error)
        return pending("Eileen", "View 02 could not load its database. "
                       "Use data/pet_clinic.db in the workload module.")
    if supports_integration(workload):
        return integrated_view(app, workload)

    # A standalone module may still point to an old copy on another computer.
    from pathlib import Path
    source = getattr(workload, "DB_PATH", getattr(workload, "DB_FILE", None))
    if not source or (Path(workload.__file__).parent / source).resolve() != services.DB_PATH.resolve():
        return pending("Eileen", "The workload module must use data/pet_clinic.db.")

    all_vets = "All veterinarians"

    @app.callback(
        Output("workload-chart", "figure"), Output("decision-note", "children"),
        Input("vet-filter", "value"), Input("dvc-period-dropdown", "value"),
    )
    def update_workload(selected_vet, period):
        start, end = PERIODS[period]
        params = signature(workload.update_dashboard).parameters
        if "start_date" in params and "end_date" in params:
            return workload.update_dashboard(selected_vet, start_date=start, end_date=end)
        if "months" in params:
            months = workload.MONTH_LABELS[int(start[5:7])-1:int(end[5:7])]
            return workload.update_dashboard(selected_vet, months=months)
        if period == next(iter(PERIODS)):
            return workload.update_dashboard(selected_vet)
        return {"data": [], "layout": {"xaxis": {"visible": False}, "yaxis": {"visible": False}}}, (
            "View 02 only supports the full period until the workload module handles date ranges."
        )

    return [
        html.Div([field("Veterinarian", "vet-filter", [all_vets, *workload.VETS],
                        all_vets)], className="clinic-fields"),
        graph("workload-chart"),
        html.Footer(html.Div(id="decision-note")),
    ]


def species_view(app):
    if supports_integration(species):
        return integrated_view(app, species)
    appointments = species.load_appointments(species.DB_PATH)
    times = TIME_BLOCKS
    if set(appointments["time"]) != set(times):
        return pending("Arda", "View 04 still returns appointment start times. "
                       "Use the shared time blocks in load_appointments().")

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
        return fig, f"Visit details · {weekday} {slot}", species.block_details(summary, slot, days)

    return [
        html.Div([
            field("Weekday", "weekday", species.WEEKDAYS, "Monday"),
            field("Time block", "start-time", times, times[-1]),
            field("Show", "species-mode", [
                {"label": "Avg. visits", "value": "average_visits"},
                {"label": "Vets observed", "value": "vets"},
            ], "average_visits"),
        ], className="clinic-fields"),
        graph("species-chart"),
        html.Footer([html.H3(id="block-title"), html.Div(id="block-details")]),
    ]


def create_app():
    app = Dash(__name__, title="Pet Clinic | Workforce planning", update_title=None)
    app.layout = html.Main([
        html.Header([
            html.H1("Veterinary workforce planning"),
            field("Analysis period · All views", "dvc-period-dropdown",
                  PERIODS, next(iter(PERIODS))),
        ], className="clinic-header"),
        html.Div([
            panel("01", "Appointment demand & vet coverage", demand_view(app)),
            panel("02", "Veterinarian workload over time", workload_view(app)),
            panel("03", "Service demand & specialty coverage", integrated_view(app, services)),
            panel("04", "Species demand & vet coverage", species_view(app)),
        ], className="clinic-grid"),
    ], className="clinic-dashboard")
    return app


if __name__ == "__main__":
    create_app().run(debug=False)
