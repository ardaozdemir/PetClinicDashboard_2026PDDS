"""Dashboard shell. Each team member owns their data, metrics and figures.

For a fully self-contained view, expose build_layout(compact=True) and
register_callbacks(app, periods=...). The shared period input is
dvc-period-dropdown.value. Existing standalone APIs are wired below.
"""
from functools import wraps
from importlib import import_module
from inspect import signature

from dash import Dash, Input, Output, ctx, dcc, html, set_props
from dash.exceptions import PreventUpdate

# Keep the period selector available even if View 01 cannot load.
try:
    from scripts.demand_vs_coverage import PERIOD_RANGES as PERIODS
except Exception:
    PERIODS = {
        "Jan – Oct 2026": ("2026-01-01", "2026-10-31"),
        "Jan – May 2026": ("2026-01-01", "2026-05-31"),
        "Jun – Oct 2026": ("2026-06-01", "2026-10-31"),
    }


SELECTION_COLOR = "rgba(217,119,6,0.52)"


def rounded_selection(fig, left, bottom, right, top, *, filled=False):
    # Paper coordinates keep the corners independent of category labels.
    rx, ry = 0.011, 0.035
    fig.add_shape(
        type="path", xref="paper", yref="paper", layer="below" if filled else "above",
        path=(
            f"M {left+rx},{bottom} L {right-rx},{bottom} "
            f"Q {right},{bottom} {right},{bottom+ry} L {right},{top-ry} "
            f"Q {right},{top} {right-rx},{top} L {left+rx},{top} "
            f"Q {left},{top} {left},{top-ry} L {left},{bottom+ry} "
            f"Q {left},{bottom} {left+rx},{bottom} Z"
        ),
        line=dict(color="#D97706", width=0 if filled else 1.5),
        fillcolor="rgba(217,119,6,0.12)" if filled else "rgba(0,0,0,0)",
    )


def style_selection(chart, result):
    fig = result[0]
    if chart == "dvc-demand-coverage-chart":
        fig.update_traces(selector=dict(type="bar"), marker_line_color=SELECTION_COLOR)
        for card in result[1]:
            value, label = card.children
            if label.children == result[3]:
                value.style["border"] = f"2px solid {SELECTION_COLOR}"
                label.style["color"] = "#975409"
    elif chart == "species-chart":
        columns = fig.layout.xaxis.tickvals
        for box in tuple(fig.layout.shapes):
            if box.type == "rect" and columns:
                box.visible = False
                rounded_selection(fig, (box.x0 + 0.5) / len(columns), 0,
                                  (box.x1 + 0.5) / len(columns), 1)
    elif chart == "sd-chart":
        # Tint the whole row so selection stays visible even on the orange bar.
        categories = list(fig.layout.yaxis.categoryarray or ())
        selected = result[2]
        if selected in categories:
            row = categories.index(selected)
            rounded_selection(fig, 0, (row + 0.07) / len(categories),
                              1, (row + 0.93) / len(categories), filled=True)
    return result


class ClinicDashboard(Dash):
    """Apply dashboard styling after each view computes its own results."""

    def callback(self, *args, **kwargs):
        register = super().callback(*args, **kwargs)
        chart = getattr(args[0], "component_id", None) if args else None
        if chart not in {"dvc-demand-coverage-chart", "species-chart", "sd-chart"}:
            return register

        def decorate(callback):
            @wraps(callback)
            def styled(*values, **options):
                return style_selection(chart, callback(*values, **options))

            return register(styled)

        return decorate


def field(label, key, options, value):
    return html.Div([
        html.Label(label, htmlFor=key),
        dcc.Dropdown(id=key, options=list(options), value=value,
                     clearable=False, searchable=False),
    ], className="clinic-field")


def graph(key):
    return dcc.Graph(id=key, responsive=True, config={"displayModeBar": False})


def unavailable():
    return html.Div([
        html.Strong("This view is currently unavailable."),
        html.P("Please refresh the page in a few moments."),
    ], role="status", style={"background": "#eef6f1", "padding": "16px",
                             "borderRadius": "8px", "color": "#425f55"})


def panel(app, number, title, build):
    try:
        children = build(app)
    except Exception:
        app.logger.exception("View %s could not load", number)
        children = [unavailable()]
    return html.Section([
        html.H2([html.Span(number), title]),
        html.Div(children, id=f"view-{number}-body"),
        html.Div(id=f"view-{number}-error"),
    ], className="clinic-panel")


def handle_view_error(error):
    # Identify the affected panel by the callback's first output.
    outputs = ctx.outputs_list
    first = outputs[0] if isinstance(outputs, list) else outputs
    target = first["id"]
    for number, prefix in (("01", "dvc-"), ("02", "workload-"),
                           ("03", "sd-"), ("04", "species-"), ("04", "start-time")):
        if target.startswith(prefix):
            from flask import current_app
            current_app.logger.exception("View %s failed to update", number)
            set_props(f"view-{number}-body", {"hidden": True})
            set_props(f"view-{number}-error", {"children": unavailable()})
            return
    raise error


def service_view(app):
    from scripts import service_demand
    return integrated_view(app, service_demand)


def integrated_view(app, module):
    layout = module.build_layout(compact=True)
    module.register_callbacks(app, periods=PERIODS)
    return [layout]


def supports_integration(module):
    return (hasattr(module, "build_layout") and hasattr(module, "register_callbacks")
            and "compact" in signature(module.build_layout).parameters
            and "periods" in signature(module.register_callbacks).parameters)


def demand_view(app):
    from scripts import demand_vs_coverage as demand
    from scripts.time_blocks import TIME_BLOCKS
    if supports_integration(demand):
        return integrated_view(app, demand)
    data = demand.load_demand_coverage_data()
    if tuple(demand.TIME_BLOCKS) != tuple(TIME_BLOCKS) or set(data["time_block"]) != set(TIME_BLOCKS):
        raise ValueError("Demand time blocks do not match the shared definitions")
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
    workload = import_module("scripts.veterinarian_workload_from_db_only")
    if supports_integration(workload):
        layout = workload.build_layout(compact=True)
        layout["workload-chart"].responsive = True
        controls = layout.children[0]
        controls.className = "clinic-field"
        controls.children[0].children = "Veterinarian"

        # Use the original workload result and note, adapting only the panel layout.
        @app.callback(
            Output("workload-chart", "figure"), Output("decision-note", "children"),
            Input("vet-filter", "value"), Input("dvc-period-dropdown", "value"),
        )
        def render_workload(vet, period):
            start, end = PERIODS[period]
            fig, note = workload.update_dashboard(vet, start_date=start, end_date=end)
            fig.update_layout(
                title_text=None, height=None, autosize=True,
                margin=dict(l=45, r=18, t=15, b=34),
                font=dict(family="system-ui, sans-serif", size=11, color="#425f55"),
                xaxis_title_text=None, yaxis_title_text=None,
                yaxis_dtick=20, yaxis_gridcolor="#e5efea",
                legend=dict(y=1.04, yanchor="bottom", x=0, font=dict(size=11)),
            )
            if fig.data:
                months = list(fig.data[0].x)
                fig.update_xaxes(tickmode="array", tickvals=months,
                                 ticktext=[str(m)[:3] for m in months])
            return fig, note

        return [layout]

    # A standalone module may still point to an old copy on another computer.
    from pathlib import Path
    source = getattr(workload, "DB_PATH", getattr(workload, "DB_FILE", None))
    if not source or (Path(workload.__file__).parent / source).resolve() != (Path(__file__).parent / "data/pet_clinic.db").resolve():
        raise ValueError("Unexpected workload database path")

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
        raise ValueError("Unsupported workload period")

    return [
        html.Div([field("Veterinarian", "vet-filter", [all_vets, *workload.VETS],
                        all_vets)], className="clinic-fields"),
        graph("workload-chart"),
        html.Footer(html.Div(id="decision-note")),
    ]


def species_view(app):
    from scripts import species_coverage as species
    from scripts.time_blocks import TIME_BLOCKS
    if supports_integration(species):
        return integrated_view(app, species)
    appointments = species.load_appointments(species.DB_PATH)
    times = TIME_BLOCKS
    if set(appointments["time"]) != set(times):
        raise ValueError("Species time blocks do not match the shared definitions")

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
    app = ClinicDashboard(__name__, title="Pet Clinic | Workforce planning", update_title=None,
               on_error=handle_view_error)
    # Plotly inherits the first bar's outline in the legend.
    app.index_string = app.index_string.replace(
        "</head>",
        "<style>#dvc-demand-coverage-chart .legend .legendpoints path:not(.scatterpts)"
        "{stroke:none!important;stroke-width:0!important}</style></head>",
    )
    app.layout = html.Main([
        html.Header([
            html.H1("Veterinary workforce planning"),
            field("Analysis period · All views", "dvc-period-dropdown",
                  PERIODS, next(iter(PERIODS))),
        ], className="clinic-header"),
        html.Div([
            panel(app, "01", "Appointment demand & vet coverage", demand_view),
            panel(app, "02", "Veterinarian workload over time", workload_view),
            panel(app, "03", "Service demand & specialty coverage", service_view),
            panel(app, "04", "Species demand & vet coverage", species_view),
        ], className="clinic-grid"),
    ], className="clinic-dashboard")
    return app


if __name__ == "__main__":
    create_app().run(debug=False)
