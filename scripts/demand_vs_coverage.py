"""Run this standalone Dash view with: python scripts/demand_vs_coverage.py"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, ctx, dcc, html
from dash.exceptions import PreventUpdate
from plotly.subplots import make_subplots

try:
    from scripts.time_blocks import TIME_BLOCKS as SHARED_TIME_BLOCKS, get_time_block
except ImportError:
    from time_blocks import TIME_BLOCKS as SHARED_TIME_BLOCKS, get_time_block

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "pet_clinic.db"

WEEKDAY_OPTIONS = [
    "All Weekdays",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]
TIME_BLOCKS = list(SHARED_TIME_BLOCKS)
TIME_BLOCK_FILTER_OPTIONS = ["All", *TIME_BLOCKS]
PERIOD_RANGES = {
    "Jan – Oct 2026": ("2026-01-01", "2026-10-31"),
    "Jan – May 2026": ("2026-01-01", "2026-05-31"),
    "Jun – Oct 2026": ("2026-06-01", "2026-10-31"),
}
DEFAULT_SELECTED_BLOCK = "Late afternoon"
OVERLOAD_THRESHOLD = 6.0


def load_demand_coverage_data(database: Path = DB_PATH) -> pd.DataFrame:
    """Load completed appointments and compute average demand vs. vet coverage by shared time block."""
    query = """
        SELECT
            a.app_id,
            a.start_time,
            a.vet_id
        FROM Appointment AS a
        LEFT JOIN Veterinarian AS v ON a.vet_id = v.vet_id
        WHERE lower(trim(a.status)) = 'completed'
    """
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        raw = pd.read_sql_query(query, conn, parse_dates=["start_time"])

    raw = raw.dropna(subset=["start_time"]).copy()
    raw["date"] = raw["start_time"].dt.normalize()
    raw["time_block"] = raw["start_time"].map(get_time_block)
    raw = raw[raw["time_block"].isin(TIME_BLOCKS)].copy()

    period_frames = []
    for period, (start_str, end_str) in PERIOD_RANGES.items():
        start_dt = pd.to_datetime(start_str)
        end_dt = pd.to_datetime(end_str)
        p_df = raw[raw["date"].between(start_dt, end_dt)]
        if p_df.empty:
            continue

        calendar_dates = pd.DataFrame({"date": pd.date_range(start_dt, end_dt)})
        grid = calendar_dates.merge(pd.DataFrame({"time_block": TIME_BLOCKS}), how="cross")
        grid["weekday"] = grid["date"].dt.day_name()

        daily_counts = (
            p_df.groupby(["date", "time_block"], as_index=False)
            .agg(
                appointments=("app_id", "count"),
                assigned_vets=("vet_id", "nunique"),
            )
        )
        daily_full = grid.merge(daily_counts, on=["date", "time_block"], how="left").fillna(
            {"appointments": 0, "assigned_vets": 0}
        )

        by_weekday = (
            daily_full.groupby(["weekday", "time_block"], as_index=False)
            .agg(
                avg_appointments=("appointments", "mean"),
                avg_assigned_vets=("assigned_vets", "mean"),
            )
        )
        by_weekday["period"] = period

        all_days = (
            daily_full.groupby(["time_block"], as_index=False)
            .agg(
                avg_appointments=("appointments", "mean"),
                avg_assigned_vets=("assigned_vets", "mean"),
            )
        )
        all_days["period"] = period
        all_days["weekday"] = "All Weekdays"

        combined = pd.concat([by_weekday, all_days], ignore_index=True)
        combined["appts_per_vet"] = np.where(
            combined["avg_assigned_vets"] > 0,
            (combined["avg_appointments"] / combined["avg_assigned_vets"]).round(1),
            0.0,
        )
        combined["avg_appointments"] = combined["avg_appointments"].round(1)
        combined["avg_assigned_vets"] = combined["avg_assigned_vets"].round(1)
        period_frames.append(combined)

    if not period_frames:
        return pd.DataFrame(
            columns=[
                "period",
                "weekday",
                "time_block",
                "avg_appointments",
                "avg_assigned_vets",
                "appts_per_vet",
            ]
        )
    return pd.concat(period_frames, ignore_index=True)


def build_layout() -> html.Div:
    """Return the Dash layout container for Appointment Demand vs. Vet Coverage."""
    return html.Div(
        style={
            "fontFamily": "Inter, -apple-system, BlinkMacSystemFont, sans-serif",
            "backgroundColor": "#FFFFFF",
            "padding": "28px 32px",
            "maxWidth": "880px",
            "margin": "0 auto",
            "color": "#1E293B",
        },
        children=[
            html.H2(
                "Appointment Demand vs. Vet Coverage",
                style={
                    "margin": "0 0 14px 0",
                    "fontSize": "22px",
                    "fontWeight": "700",
                    "color": "#1E293B",
                },
            ),
            html.Div(
                style={
                    "display": "flex",
                    "justifyContent": "space-between",
                    "alignItems": "center",
                    "flexWrap": "wrap",
                    "gap": "12px",
                    "paddingBottom": "16px",
                    "borderBottom": "1px solid #F1F5F9",
                },
                children=[
                    html.Div(
                        style={"display": "flex", "gap": "10px", "flexWrap": "wrap"},
                        children=[
                            html.Div(
                                style={"width": "185px"},
                                children=[
                                    dcc.Dropdown(
                                        id="dvc-weekday-dropdown",
                                        options=[
                                            {"label": f"Weekday: {d}", "value": d}
                                            for d in WEEKDAY_OPTIONS
                                        ],
                                        value="Monday",
                                        clearable=False,
                                        style={"fontSize": "13px"},
                                    )
                                ],
                            ),
                            html.Div(
                                style={"width": "205px"},
                                children=[
                                    dcc.Dropdown(
                                        id="dvc-timeblock-dropdown",
                                        options=[
                                            {"label": f"Time block: {tb}", "value": tb}
                                            for tb in TIME_BLOCK_FILTER_OPTIONS
                                        ],
                                        value="All",
                                        clearable=False,
                                        style={"fontSize": "13px"},
                                    )
                                ],
                            ),
                        ],
                    ),
                    html.Div(
                        style={"width": "155px"},
                        children=[
                            dcc.Dropdown(
                                id="dvc-period-dropdown",
                                options=[{"label": p, "value": p} for p in PERIOD_RANGES],
                                value="Jan – Oct 2026",
                                clearable=False,
                                style={"fontSize": "13px", "color": "#64748B"},
                            )
                        ],
                    ),
                ],
            ),
            dcc.Graph(id="dvc-demand-coverage-chart", config={"displayModeBar": False}),
            html.Hr(
                style={
                    "border": "none",
                    "borderTop": "1px solid #F1F5F9",
                    "margin": "8px 0 16px 0",
                }
            ),
            html.Div(
                style={
                    "fontSize": "15px",
                    "fontWeight": "600",
                    "color": "#1E293B",
                    "marginBottom": "12px",
                },
                children="Appointments per assigned vet",
            ),
            html.Div(
                id="dvc-ratio-cards-container",
                style={
                    "display": "grid",
                    "gridTemplateColumns": "repeat(4, 1fr)",
                    "gap": "14px",
                    "padding": "0 36px",
                },
            ),
            html.Div(
                id="dvc-selected-block-banner",
                style={
                    "marginTop": "22px",
                    "padding": "14px 18px",
                    "backgroundColor": "#FAFAFA",
                    "border": "1px solid #E2E8F0",
                    "borderRadius": "8px",
                    "fontSize": "13px",
                    "color": "#334155",
                },
            ),
        ],
    )


def register_callbacks(app: Dash, df_demand: pd.DataFrame) -> None:
    """Attach callbacks for Appointment Demand vs. Vet Coverage to a Dash app."""

    @app.callback(
        Output("dvc-demand-coverage-chart", "figure"),
        Output("dvc-ratio-cards-container", "children"),
        Output("dvc-selected-block-banner", "children"),
        Output("dvc-timeblock-dropdown", "value"),
        Input("dvc-period-dropdown", "value"),
        Input("dvc-weekday-dropdown", "value"),
        Input("dvc-timeblock-dropdown", "value"),
        Input("dvc-demand-coverage-chart", "clickData"),
    )
    def update_demand_coverage(selected_period, selected_weekday, selected_tb, click_data):
        if ctx.triggered_id == "dvc-demand-coverage-chart":
            points = click_data.get("points", []) if click_data else []
            clicked_block = points[0].get("x") if points else None
            if clicked_block not in TIME_BLOCKS:
                raise PreventUpdate
            active_block = clicked_block
            dropdown_val = clicked_block
        elif selected_tb in TIME_BLOCKS:
            active_block = selected_tb
            dropdown_val = selected_tb
        else:
            active_block = DEFAULT_SELECTED_BLOCK
            dropdown_val = "All"

        dff = df_demand[
            (df_demand["period"] == selected_period) & (df_demand["weekday"] == selected_weekday)
        ].copy()
        dff["time_block"] = pd.Categorical(dff["time_block"], categories=TIME_BLOCKS, ordered=True)
        dff = dff.sort_values("time_block").reset_index(drop=True)

        if dff.empty:
            empty_fig = go.Figure()
            empty_fig.update_layout(
                height=350,
                plot_bgcolor="#FFFFFF",
                paper_bgcolor="#FFFFFF",
                xaxis={"visible": False},
                yaxis={"visible": False},
                annotations=[
                    {
                        "text": "No completed appointments for the selected filters.",
                        "x": 0.5,
                        "y": 0.5,
                        "xref": "paper",
                        "yref": "paper",
                        "showarrow": False,
                        "font": {"size": 13, "color": "#64748B"},
                    }
                ],
            )
            empty_banner = html.Div(
                "No session data available for this period and weekday selection.",
                style={"fontSize": "12px", "color": "#64748B"},
            )
            return empty_fig, [], empty_banner, dropdown_val

        bar_colors = [
            "#D48837" if ratio >= OVERLOAD_THRESHOLD else "#265C42"
            for ratio in dff["appts_per_vet"]
        ]

        fig = make_subplots(specs=[[{"secondary_y": True}]])
        bar_labels = [
            f"{int(v)}" if float(v).is_integer() else f"{v:.1f}"
            for v in dff["avg_appointments"]
        ]

        fig.add_trace(
            go.Bar(
                x=dff["time_block"],
                y=dff["avg_appointments"],
                name="Avg. appointments",
                marker_color=bar_colors,
                marker_cornerradius=6,
                marker_line_width=[2 if tb == active_block else 0 for tb in dff["time_block"]],
                marker_line_color="#0F172A",
                width=0.38,
                text=bar_labels,
                textposition="outside",
                textfont=dict(size=12, color="#1E293B"),
                customdata=dff[["avg_assigned_vets", "appts_per_vet"]],
                hovertemplate=(
                    f"<b>{selected_weekday} · %{{x}}</b> ({selected_period})<br>"
                    "Avg. appointments: <b>%{y}</b><br>"
                    "Avg. assigned vets: <b>%{customdata[0]}</b><br>"
                    "Appointments/vet: <b>%{customdata[1]}</b><extra></extra>"
                ),
            ),
            secondary_y=False,
        )

        fig.add_trace(
            go.Scatter(
                x=dff["time_block"],
                y=dff["avg_assigned_vets"],
                name="Avg. assigned vets",
                mode="lines+markers",
                line=dict(color="#8BB39A", width=2.5),
                marker=dict(size=8, color="#8BB39A", line=dict(color="#FFFFFF", width=2)),
                hovertemplate="Avg. assigned vets: <b>%{y}</b><extra></extra>",
            ),
            secondary_y=True,
        )

        data_max_appts = float(dff["avg_appointments"].max())
        data_max_vets = float(dff["avg_assigned_vets"].max())
        max_appts = max(4.0, np.ceil((data_max_appts + 1.0) / 2.0) * 2.0)
        max_vets = max(4.0, np.ceil((data_max_vets + 1.0) / 2.0) * 2.0)

        fig.update_layout(
            height=350,
            margin=dict(l=40, r=40, t=78, b=40),
            plot_bgcolor="#FFFFFF",
            paper_bgcolor="#FFFFFF",
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.20,
                xanchor="left",
                x=-0.03,
                font=dict(size=12, color="#64748B"),
            ),
            xaxis=dict(
                title=dict(text="Appointment time block", font=dict(size=12, color="#334155")),
                showgrid=False,
                fixedrange=True,
            ),
            annotations=[
                dict(
                    text="Avg. appointments",
                    x=-0.03,
                    y=1.13,
                    xref="paper",
                    yref="paper",
                    showarrow=False,
                    font=dict(size=12, color="#334155"),
                ),
                dict(
                    text="Avg. assigned vets",
                    x=1.03,
                    y=1.13,
                    xref="paper",
                    yref="paper",
                    showarrow=False,
                    font=dict(size=12, color="#334155"),
                ),
            ],
        )

        fig.update_yaxes(
            range=[0, max_appts],
            dtick=max(1, int(max_appts // 4)),
            gridcolor="#F1F5F9",
            zeroline=False,
            secondary_y=False,
        )
        fig.update_yaxes(
            range=[0, max_vets],
            dtick=max(1, int(max_vets // 4)),
            showgrid=False,
            zeroline=False,
            secondary_y=True,
        )

        ratio_cards = []
        for _, row in dff.iterrows():
            is_high = row["appts_per_vet"] >= OVERLOAD_THRESHOLD
            is_selected = row["time_block"] == active_block
            val_str = (
                f"{int(row['appts_per_vet'])}"
                if float(row["appts_per_vet"]).is_integer()
                else f"{row['appts_per_vet']:.1f}"
            )
            ratio_cards.append(
                html.Div(
                    style={"textAlign": "center"},
                    children=[
                        html.Div(
                            val_str,
                            style={
                                "backgroundColor": "#F9E7D2" if is_high else "#DFECE4",
                                "color": "#8C4A08" if is_high else "#265C42",
                                "fontWeight": "700",
                                "fontSize": "17px",
                                "padding": "12px 4px",
                                "borderRadius": "6px",
                                "border": (
                                    "1.5px solid #0F172A"
                                    if is_selected
                                    else "1px solid transparent"
                                ),
                            },
                        ),
                        html.Div(
                            row["time_block"],
                            style={
                                "fontSize": "11px",
                                "fontWeight": "700" if is_selected else "400",
                                "color": "#0F172A" if is_selected else "#475569",
                                "marginTop": "6px",
                            },
                        ),
                    ],
                )
            )

        selected_slice = dff[dff["time_block"] == active_block]
        selected_row = selected_slice.iloc[0] if not selected_slice.empty else dff.iloc[0]
        banner_content = [
            html.Div(
                style={
                    "display": "flex",
                    "justifyContent": "space-between",
                    "flexWrap": "wrap",
                    "gap": "8px",
                },
                children=[
                    html.Strong(f"Selected time block: {selected_weekday} {selected_row['time_block']}"),
                    html.Span(
                        (
                            f"{selected_row['avg_appointments']} avg. appointments · "
                            f"{selected_row['avg_assigned_vets']} avg. vets · "
                            f"{selected_row['appts_per_vet']} appts/vet"
                        ),
                        style={"fontSize": "12px", "color": "#475569"},
                    ),
                ],
            ),
            html.Div(
                "Click any time-block bar or use the dropdowns above to inspect a different block.",
                style={"fontSize": "12px", "color": "#64748B", "marginTop": "4px"},
            ),
        ]

        return fig, ratio_cards, banner_content, dropdown_val


def create_app(database: Path = DB_PATH) -> Dash:
    """Create the standalone Dash application."""
    df_demand = load_demand_coverage_data(database)
    app = Dash(__name__, title="01 — Appointment Demand vs. Vet Coverage")
    app.layout = build_layout()
    register_callbacks(app, df_demand)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        type=Path,
        default=DB_PATH,
        help="Path to the clinic SQLite file",
    )
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"SQLite file not found: {args.database}")
    create_app(args.database).run(host="127.0.0.1", port=args.port, debug=True)