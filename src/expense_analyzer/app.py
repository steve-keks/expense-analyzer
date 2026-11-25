"""Streamlit UI: import bank exports, review categories, see monthly and yearly spending.

Run with ``uv run expenses`` (or ``uv run streamlit run src/expense_analyzer/app.py``).
The theme (colors, font, radius, light/dark) lives in ``.streamlit/config.toml``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from expense_analyzer import analysis, storage
from expense_analyzer.categorize import Categorizer
from expense_analyzer.importer import ImportError_, parse_csv

ROOT = Path(os.environ.get("EXPENSES_HOME", Path.cwd()))
DB_PATH = Path(os.environ.get("EXPENSES_DB", ROOT / "data" / "expenses.db"))
RULES_PATH = Path(os.environ.get("EXPENSES_RULES", ROOT / "config" / "categories.yaml"))
SAMPLE_PATH = ROOT / "samples" / "girokonto_sample.csv"
ASSETS = Path(__file__).with_name("assets")

# Categorical slots 1-5 of the validated dataviz palette, per theme, plus chart chrome.
SERIES = {
    "light": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"],
    "dark": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"],
}
CHROME = {
    "light": {"ink": "#64748b", "grid": "#e2e8f0", "other": "#94a3b8", "surface": "#ffffff"},
    "dark": {"ink": "#94a3b8", "grid": "#1f2a3d", "other": "#64748b", "surface": "#172033"},
}
FONT = "IBM Plex Sans, Segoe UI, system-ui, sans-serif"
TOP_CATEGORIES = len(SERIES["light"])
CHART_CONFIG = {"displayModeBar": False}

st.set_page_config(
    page_title="Expense Analyzer",
    page_icon=str(ASSETS / "icon.svg"),
    layout="wide",
    initial_sidebar_state="auto",  # open on desktop, collapsed on phones
)


# --------------------------------------------------------------------------- data helpers


@st.cache_resource
def get_connection():
    return storage.connect(DB_PATH)


def get_categorizer(conn) -> Categorizer:
    return Categorizer.from_yaml(RULES_PATH, learned=storage.learned_rules(conn))


def all_categories(conn, categorizer: Categorizer) -> list[str]:
    used = pd.read_sql_query("SELECT DISTINCT category FROM transactions", conn)["category"]
    names = [*categorizer.categories, *storage.custom_categories(conn), *used]
    return sorted(dict.fromkeys(names), key=str.lower)


def load_for_totals(conn) -> tuple[pd.DataFrame, pd.DataFrame]:
    """All transactions split into (counted, excluded), e.g. transfers between own accounts."""
    df = storage.load_transactions(conn)
    excluded = df["category"].isin(get_categorizer(conn).excluded)
    return df[~excluded], df[excluded]


def euro(value: float, decimals: int = 2) -> str:
    return f"{value:,.{decimals}f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def month_label(month: str, fmt: str = "%B %Y") -> str:
    return pd.Period(month).strftime(fmt)


# --------------------------------------------------------------------------- UI helpers


def theme() -> str:
    try:
        return st.context.theme.type or "light"
    except AttributeError:
        return "light"


def page_header(title: str, subtitle: str):
    """Title and subtitle on the left; returns the right-hand column for a period picker."""
    left, right = st.columns([3, 1], vertical_alignment="bottom")
    with left:
        st.title(title)
        st.caption(subtitle)
    return right


def empty_state(message: str = "No transactions yet.") -> None:
    with st.container(border=True):
        st.markdown(f"#### :material/inbox: {message}")
        st.write("Import a CSV export from your bank to see your spending here.")
        st.page_link(PAGES["import"], label="Import a bank export", icon=":material/upload_file:")


def excluded_note(rows: pd.DataFrame) -> None:
    if not rows.empty:
        names = ", ".join(sorted(rows["category"].unique()))
        st.caption(
            f":material/swap_horiz: Not counted: {len(rows)} transactions in {names} "
            f"(in {euro(rows.loc[rows['amount'] > 0, 'amount'].sum())}, "
            f"out {euro(-rows.loc[rows['amount'] < 0, 'amount'].sum())})."
        )


def style_figure(fig: go.Figure, height: int) -> go.Figure:
    chrome = CHROME[theme()]
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=8, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=chrome["ink"], family=FONT, size=12),
        hoverlabel=dict(font=dict(family=FONT, size=13), bgcolor=chrome["surface"],
                        bordercolor=chrome["grid"]),
        barcornerradius=4,
        bargap=0.35,
        legend=dict(orientation="h", y=1.1, x=0, title=None, font=dict(size=12)),
    )
    fig.update_xaxes(gridcolor=chrome["grid"], zeroline=False, showline=False, automargin=True)
    fig.update_yaxes(gridcolor=chrome["grid"], zeroline=False, showline=False, automargin=True,
                     ticklabelstandoff=6)
    return fig


def show_chart(fig: go.Figure, height: int, **layout) -> None:
    """Apply the shared style, then chart-specific ``layout`` overrides, and render."""
    fig = style_figure(fig, height)
    if layout:
        fig.update_layout(**layout)
    # theme=None: our own styling, so Streamlit's chart theme doesn't override margins/colors.
    st.plotly_chart(fig, use_container_width=True, config=CHART_CONFIG, theme=None)


# --------------------------------------------------------------------------- pages


def rgba(hex_color: str, alpha: float) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


def ratio_gauge(title: str, value: float, target: float, higher_is_better: bool,
                help_text: str) -> None:
    """A single ratio against a target, as a one-hue meter with a status label (not color alone)."""
    chrome = CHROME[theme()]
    on_track = value >= target if higher_is_better else value <= target
    top = max(1.0, value * 1.1)
    with st.container(border=True, height="stretch"):
        st.markdown(f"**{title}**", help=help_text)
        fig = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=value * 100,
                number=dict(suffix=" %", valueformat=".1f", font=dict(size=30)),
                gauge=dict(
                    shape="angular",
                    axis=dict(range=[min(0, value * 100), top * 100], ticksuffix="%",
                              tickfont=dict(size=10), nticks=5),
                    bar=dict(color=SERIES[theme()][0], thickness=0.35),
                    bgcolor=chrome["grid"],
                    borderwidth=0,
                    threshold=dict(line=dict(color=chrome["ink"], width=2), thickness=0.8,
                                   value=target * 100),
                ),
            )
        )
        show_chart(fig, 150, margin=dict(l=36, r=36, t=8, b=0))
        side = "at least" if higher_is_better else "at most"
        if on_track:
            st.caption(f":material/check_circle: On track (target {side} {target:.0%})")
        else:
            st.caption(f":material/warning: Off target (target {side} {target:.0%})")


def donut(values: pd.Series, colors: dict[str, str], empty: str) -> None:
    """Part-to-whole for up to five categories plus Other, with the total in the middle."""
    if values.empty:
        st.caption(empty)
        return
    chrome = CHROME[theme()]
    fig = go.Figure(
        go.Pie(
            labels=values.index,
            values=values.values,
            hole=0.6,
            sort=False,
            direction="clockwise",
            marker=dict(colors=[colors.get(name, chrome["other"]) for name in values.index],
                        line=dict(color=chrome["surface"], width=2)),
            textinfo="percent",
            textposition="outside",
            texttemplate="%{percent:.0%}",
            hovertemplate="%{label}: %{value:,.2f} € (%{percent:.1%})<extra></extra>",
        )
    )
    show_chart(
        fig, 340,
        showlegend=True,
        legend=dict(orientation="h", y=-0.05, yanchor="top", x=0.5, xanchor="center"),
        annotations=[dict(text=f"<b>{euro(values.sum(), 0)}</b>", showarrow=False,
                          font=dict(size=16, color=chrome["ink"]))],
        margin=dict(l=24, r=24, t=28, b=8),
    )


def trend_with_forecast(series: pd.Series, name: str, color: str,
                        floor: float | None = 0.0) -> None:
    """Actual monthly values, then a naive forecast with its range as a band in the same hue."""
    fc = analysis.forecast(series, floor=floor)
    actual_x = [month_label(m, "%b %y") for m in series.index]
    future_x = [month_label(m, "%b %y") for m in fc.index]
    # The forecast line starts at the last actual month so the two connect.
    bridge_x = actual_x[-1:] + future_x
    bridge_y = [series.iloc[-1], *fc["forecast"]]
    fig = go.Figure(
        [
            go.Scatter(x=future_x, y=fc["upper"], mode="lines", line=dict(width=0),
                       hoverinfo="skip", showlegend=False),
            go.Scatter(x=future_x, y=fc["lower"], mode="lines", line=dict(width=0),
                       fill="tonexty", fillcolor=rgba(color, 0.18), name="Expected range",
                       customdata=fc["upper"],
                       hovertemplate="Range: %{y:,.0f} – %{customdata:,.0f} €<extra></extra>"),
            go.Scatter(x=actual_x, y=series.values, mode="lines+markers", name=name,
                       line=dict(color=color, width=2),
                       marker=dict(size=8, color=color,
                                   line=dict(color=CHROME[theme()]["surface"], width=2)),
                       hovertemplate=f"{name}: %{{y:,.2f}} €<extra></extra>"),
            go.Scatter(x=bridge_x, y=bridge_y, mode="lines+markers", name="Forecast",
                       line=dict(color=color, width=2, dash="dot"),
                       marker=dict(size=7, color=CHROME[theme()]["surface"],
                                   line=dict(color=color, width=2)),
                       hovertemplate="Forecast: %{y:,.2f} €<extra></extra>"),
        ]
    )
    fig.update_layout(hovermode="x unified", legend_traceorder="normal")
    fig.update_yaxes(ticksuffix=" €", tickformat="~s")
    # Month labels are categories: fix their order, or the band (drawn first) would put
    # the forecast months before the actual ones.
    fig.update_xaxes(showgrid=False, categoryorder="array", categoryarray=actual_x + future_x)
    # Fixed left margin for the € tick labels; legend above the plot, not over the first points.
    show_chart(fig, 300, margin=dict(l=56, r=8, t=56, b=0),
               legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))


def dashboard_page():
    conn = get_connection()
    df, excluded = load_for_totals(conn)
    picker = page_header("Dashboard", "Income, spending, budgets and where things are heading.")
    if df.empty:
        empty_state()
        return

    months = sorted(analysis.with_month(df)["month"].unique(), reverse=True)
    choice = picker.selectbox(
        "Period", ["All", *months], index=1,
        format_func=lambda m: "All months" if m == "All" else month_label(m),
        label_visibility="collapsed",
    )
    month = None if choice == "All" else choice
    in_period = excluded if month is None else excluded[
        excluded["date"].dt.to_period("M").astype(str) == month]
    excluded_note(in_period)

    series = analysis.monthly_series(df)
    summary = analysis.month_summary(df, month)
    previous = None
    if month and months.index(month) + 1 < len(months):
        previous = analysis.month_summary(df, months[months.index(month) + 1])
    # Sparklines: up to the chosen month (or all months), last six.
    history = series if month is None else series.loc[:month]
    history = history.iloc[-6:]

    def delta(key):
        return euro(summary[key] - previous[key]) if previous else None

    trend = "vs. last month" if previous else None
    colors = SERIES[theme()]

    # Row 1: totals and the two ratios.
    k1, k2, g1, g2 = st.columns([1, 1, 1.15, 1.15])
    k1.metric("Total income", euro(summary["income"]), delta("income"), border=True,
              icon=":material/arrow_downward:", delta_description=trend,
              chart_data=history["income"].tolist(), chart_type="area", height="stretch")
    k2.metric("Total expenses", euro(summary["expenses"]), delta("expenses"),
              delta_color="inverse", border=True, icon=":material/arrow_upward:",
              delta_description=trend, chart_data=history["expenses"].tolist(),
              chart_type="area", height="stretch")
    with g1:
        ratio_gauge("Expense-to-income ratio", summary["expense_ratio"], target=0.8,
                    higher_is_better=False, help_text="Expenses divided by income.")
    with g2:
        ratio_gauge("Savings rate", summary["savings_rate"], target=0.2,
                    higher_is_better=True, help_text="Income minus expenses, divided by income.")

    # Row 2: where money comes from, where it goes, and budgets.
    # Colors follow the category (ranked over all months), so they stay put across periods.
    expense_rank = list(analysis.expenses_by_category(df).index[:TOP_CATEGORIES])
    income_rank = list(analysis.income_by_category(df).index[:TOP_CATEGORIES])
    c1, c2, c3 = st.columns(3)
    with c1, st.container(border=True, height="stretch"):
        st.subheader("Income by category")
        donut(analysis.group_other(analysis.income_by_category(df, month), income_rank),
              dict(zip(income_rank, colors)), "No income in this period.")
    with c2, st.container(border=True, height="stretch"):
        st.subheader("Expense breakdown")
        donut(analysis.group_other(analysis.expenses_by_category(df, month), expense_rank),
              dict(zip(expense_rank, colors)), "No spending in this period.")
    with c3, st.container(border=True, height="stretch"):
        st.subheader("Budget compliance")
        budget = analysis.budget_compliance(df, storage.budgets(conn), month)
        if budget.empty:
            st.caption("Set a monthly budget per category to compare it with your spending.")
            st.page_link(PAGES["categories"], label="Set budgets", icon=":material/savings:")
        else:
            chrome = CHROME[theme()]
            labels = [f"{used:.0%}" + (" · over" if used > 1 else "") for used in budget["used"]]
            fig = go.Figure(
                [
                    go.Bar(name="Budget", y=budget.index, x=budget["budget"], orientation="h",
                           marker_color=chrome["other"],
                           hovertemplate="Budget: %{x:,.2f} €<extra></extra>"),
                    go.Bar(name="Spent", y=budget.index, x=budget["spent"], orientation="h",
                           marker_color=colors[0], text=labels, textposition="outside",
                           textfont=dict(color=chrome["ink"], size=11), cliponaxis=False,
                           hovertemplate="Spent: %{x:,.2f} €<extra></extra>"),
                ]
            )
            fig.update_layout(barmode="group", bargap=0.35, bargroupgap=0.1,
                              legend_traceorder="normal")
            fig.update_yaxes(autorange="reversed", showgrid=False)
            # Headroom on the right for the "% used" labels.
            top = budget[["budget", "spent"]].max().max()
            fig.update_xaxes(ticksuffix=" €", tickformat="~s", range=[0, top * 1.4])
            show_chart(fig, max(260, 70 + 52 * len(budget)),
                       margin=dict(l=8, r=16, t=40, b=0),
                       legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))

    # Row 3: trends with a simple forecast.
    t1, t2, t3 = st.columns(3)
    for column, title, key, color, floor in (
        (t1, "Cash flow and forecast", "net", colors[2], None),
        (t2, "Expense trend and forecast", "expenses", colors[1], 0.0),
        (t3, "Income trend and forecast", "income", colors[0], 0.0),
    ):
        with column, st.container(border=True, height="stretch"):
            st.subheader(title)
            trend_with_forecast(series[key], {"net": "Cash flow", "expenses": "Expenses",
                                              "income": "Income"}[key], color, floor)
    st.caption(
        ":material/info: Forecast = average of the last 6 months; the band shows the typical "
        "month-to-month variation. A rough guide, not a prediction."
    )

    with st.container(border=True):
        st.subheader("Biggest expenses")
        rows = analysis.with_month(df)
        if month:
            rows = rows[rows["month"] == month]
        biggest = rows[rows["amount"] < 0].nsmallest(10, "amount")[
            ["date", "payee", "category", "amount"]]
        st.dataframe(
            biggest,
            hide_index=True,
            use_container_width=True,
            column_config={
                "date": st.column_config.DateColumn("Date", format="DD.MM.YYYY"),
                "payee": "Payee",
                "category": "Category",
                "amount": st.column_config.NumberColumn("Amount", format="%.2f €"),
            },
        )


def year_page():
    conn = get_connection()
    df, excluded = load_for_totals(conn)
    picker = page_header("Year overview", "Your year at a glance: totals, trend and categories.")
    if df.empty:
        empty_state()
        return

    years = analysis.years(df)
    year = picker.selectbox("Year", years, label_visibility="collapsed")
    excluded_note(excluded[excluded["date"].dt.year == year])
    summary = analysis.year_summary(df, year)
    previous = analysis.year_summary(df, year - 1) if year - 1 in years else None
    months = analysis.monthly_totals(df, year)
    with_data = months[months["has_data"]]

    if summary["months"] < 12:
        st.caption(
            f":material/info: {summary['months']} of 12 months have transactions. "
            "Totals cover only those months; averages are per month with data."
        )

    # Whole euros: five yearly figures share one row and cents would be cut off.
    def delta(key):
        return euro(summary[key] - previous[key], 0) if previous else None

    trend = "vs. previous year" if previous else None
    savings_by_month = (with_data["net"] / with_data["income"].where(with_data["income"] > 0)).fillna(0)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Income", euro(summary["income"], 0), delta("income"), border=True,
              icon=":material/arrow_downward:", delta_description=trend,
              chart_data=with_data["income"].tolist(), chart_type="area")
    c2.metric("Expenses", euro(summary["expenses"], 0), delta("expenses"), delta_color="inverse",
              border=True, icon=":material/arrow_upward:", delta_description=trend,
              chart_data=with_data["expenses"].tolist(), chart_type="area")
    c3.metric("Net", euro(summary["net"], 0), delta("net"), border=True,
              icon=":material/account_balance_wallet:", delta_description=trend,
              chart_data=with_data["net"].tolist(), chart_type="bar")
    c4.metric("Savings rate", f"{summary['savings_rate']:.1%}",
              f"{summary['savings_rate'] - previous['savings_rate']:+.1%}" if previous else None,
              border=True, icon=":material/savings:", help="Net divided by income.",
              delta_description=trend, chart_data=savings_by_month.tolist(), chart_type="line")
    c5.metric("Avg. per month", euro(summary["avg_monthly_expenses"], 0),
              delta("avg_monthly_expenses"), delta_color="inverse", border=True,
              icon=":material/calendar_month:", help="Average spending per month with data.",
              delta_description=trend, chart_data=with_data["expenses"].tolist(),
              chart_type="bar")

    with st.container(border=True):
        st.subheader("Income and expenses by month")
        labels = [month_label(f"{year}-{m:02d}", "%b") for m in months.index]
        colors = SERIES[theme()]
        fig = go.Figure(
            [
                go.Bar(name="Income", x=labels, y=months["income"], marker_color=colors[0],
                       customdata=months["net"],
                       hovertemplate="Income: %{y:,.2f} €<br>Net: %{customdata:,.2f} €"
                                     "<extra></extra>"),
                go.Bar(name="Expenses", x=labels, y=months["expenses"], marker_color=colors[1],
                       hovertemplate="Expenses: %{y:,.2f} €<extra></extra>"),
            ]
        )
        fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08,
                          legend_traceorder="normal")
        fig.update_yaxes(ticksuffix=" €")
        fig.update_xaxes(showgrid=False)
        show_chart(fig, 320)

    with st.container(border=True):
        st.subheader("Spending by category")
        table = analysis.category_by_month(df, year)
        if table.empty:
            st.caption("No spending this year.")
            return
        month_names = {m: month_label(f"{year}-{m:02d}", "%b") for m in range(1, 13)}
        view = pd.DataFrame(
            {
                "Total": table["total"],
                "Per month": table["total"] / max(summary["months"], 1),
                "Share": table["total"] / table["total"].sum(),
            }
        ).join(table[list(range(1, 13))].rename(columns=month_names))
        # Hide months without any data so a partial year isn't padded with zeros.
        view = view.drop(columns=[month_names[m] for m in months.index[~months["has_data"]]])
        money = st.column_config.NumberColumn(format="%.2f €")
        st.dataframe(
            view,
            use_container_width=True,
            column_config={
                "_index": st.column_config.TextColumn("Category"),
                "Total": money,
                "Per month": st.column_config.NumberColumn(
                    "Per month", format="%.2f €", help="Average over months with data"),
                "Share": st.column_config.ProgressColumn(
                    "Share", format="percent", min_value=0, max_value=1,
                    color=SERIES[theme()][0]),
                **{name: money for name in month_names.values()},
            },
        )


def transactions_page():
    conn = get_connection()
    categorizer = get_categorizer(conn)
    df = analysis.with_month(storage.load_transactions(conn))
    page_header("Transactions", "Check and change the category of any transaction.")
    if df.empty:
        empty_state()
        return

    categories = all_categories(conn, categorizer)
    months = sorted(df["month"].unique(), reverse=True)
    uncategorized = int((df["category"] == categorizer.fallback_expense).sum())

    with st.container(border=True):
        f1, f2, f3 = st.columns([1, 2, 2])
        month = f1.selectbox(
            "Month", ["All", *months],
            format_func=lambda m: "All months" if m == "All" else month_label(m),
        )
        chosen = f2.multiselect("Categories", categories, placeholder="All categories")
        search = f3.text_input("Search", placeholder="Payee or description, e.g. rewe",
                               icon=":material/search:")
        t1, t2 = st.columns(2)
        only_open = t1.toggle(
            f"Only uncategorized ({uncategorized})", value=False, disabled=not uncategorized
        )
        remember = t2.toggle(
            "Apply changes to the same payee",
            value=True,
            help="When you change a category, also change it for every other transaction from "
            "that payee (except ones you set by hand) and remember it for future imports.",
        )

    view = df
    if month != "All":
        view = view[view["month"] == month]
    if chosen:
        view = view[view["category"].isin(chosen)]
    if only_open:
        view = view[view["category"] == categorizer.fallback_expense]
    if search:
        text = view["payee"] + " " + view["description"]
        view = view[text.str.contains(search, case=False, regex=False)]

    view = view.reset_index(drop=True)
    editor_key = f"editor_{st.session_state.get('editor_version', 0)}"

    def save_changes():
        edits = st.session_state[editor_key]["edited_rows"]
        updated = 0
        for row_index, change in edits.items():
            if "category" in change and change["category"]:
                updated += 1 + storage.set_category(
                    conn, view.loc[row_index, "id"], change["category"], remember
                )
        st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1
        st.session_state["toast"] = f"Saved. {updated} transaction(s) updated."

    if view.empty:
        st.info("No transactions match these filters.", icon=":material/filter_alt_off:")
        return

    st.caption(
        f"{len(view)} transactions · total {euro(view['amount'].sum())} · "
        "click a category to change it"
    )
    st.data_editor(
        view[["date", "payee", "description", "amount", "category", "source", "account"]],
        key=editor_key,
        on_change=save_changes,
        hide_index=True,
        use_container_width=True,
        height=min(38 + 35 * len(view), 640),
        disabled=["date", "payee", "description", "amount", "source", "account"],
        column_config={
            "date": st.column_config.DateColumn("Date", format="DD.MM.YYYY", width="small"),
            "payee": st.column_config.TextColumn("Payee", width="medium"),
            "description": st.column_config.TextColumn("Description", width="medium"),
            "amount": st.column_config.NumberColumn("Amount", format="%.2f €", width="small"),
            "category": st.column_config.SelectboxColumn(
                "Category", options=categories, required=True, width="medium",
                help="Click to change",
            ),
            "source": st.column_config.TextColumn(
                "Assigned by", width="small",
                help="manual = you picked it · learned = from a payee you changed before · "
                "rule = matched config/categories.yaml · fallback = nothing matched",
            ),
            "account": st.column_config.TextColumn("Account", width="small"),
        },
    )


def import_page():
    conn = get_connection()
    page_header("Import", "Add CSV exports from your bank. Every transaction is categorized "
                          "automatically.")
    main, side = st.columns([3, 2])
    with main, st.container(border=True):
        st.subheader("Upload exports")
        files = st.file_uploader("Bank exports (CSV)", type=["csv", "txt"],
                                 accept_multiple_files=True)
        account = st.text_input("Account name", value="Girokonto",
                                help="Shown in the Transactions table, e.g. the bank or card.")
        if st.button("Import", type="primary", icon=":material/upload:", disabled=not files):
            categorizer = get_categorizer(conn)
            with st.spinner("Importing…"):
                for file in files:
                    try:
                        parsed = parse_csv(file.getvalue(), account=account)
                    except (ImportError_, ValueError) as error:
                        st.error(f"**{file.name}**: {error}", icon=":material/error:")
                        continue
                    added, skipped = storage.add_transactions(conn, parsed, categorizer)
                    st.success(f"**{file.name}**: {added} added, {skipped} already imported.",
                               icon=":material/check_circle:")

    with side, st.container(border=True):
        st.subheader("Good to know")
        st.markdown(
            "- :material/content_copy: **Overlaps are fine.** Transactions already imported "
            "are skipped.\n"
            "- :material/account_balance: **Supported formats:** German, Finnish (OP, Nordea, "
            "S-Pankki, Danske) and English CSV exports.\n"
            "- :material/lock: **Private.** Everything stays in `data/` on this computer."
        )
        if SAMPLE_PATH.exists():
            st.divider()
            st.caption("No export at hand? Try the app with made-up transactions.")
            if st.button("Load sample data", icon=":material/science:"):
                parsed = parse_csv(SAMPLE_PATH.read_bytes(), account="Sample")
                added, skipped = storage.add_transactions(conn, parsed, get_categorizer(conn))
                st.success(f"Sample data: {added} added, {skipped} already imported.")


def categories_page():
    conn = get_connection()
    categorizer = get_categorizer(conn)
    page_header("Categories", "Your categories, remembered payees and automatic rules.")
    yours, budgets_tab, remembered, rules = st.tabs(
        [":material/sell: Categories", ":material/savings: Budgets",
         ":material/person_pin: Remembered payees", ":material/rule: Automatic rules"]
    )

    with budgets_tab:
        st.caption("Plan how much you want to spend per month. The dashboard compares it with "
                   "what you actually spent. Leave a budget empty to skip that category.")
        df, _ = load_for_totals(conn)
        current = storage.budgets(conn)
        spending = analysis.spending_categories(df) if not df.empty else []
        names = sorted(dict.fromkeys([*spending, *current]), key=str.lower)
        month_count = max(analysis.with_month(df)["month"].nunique(), 1) if not df.empty else 1
        average = (analysis.expenses_by_category(df) / month_count) if not df.empty else pd.Series()
        table = pd.DataFrame(
            {
                "category": names,
                "average": [average.get(name, 0.0) for name in names],
                "budget": [current.get(name) for name in names],
            }
        )
        with st.form("budgets", border=False):
            edited = st.data_editor(
                table,
                hide_index=True,
                use_container_width=True,
                height=38 + 35 * len(table),  # show every category, no inner scrolling
                disabled=["category", "average"],
                column_config={
                    "category": st.column_config.TextColumn("Category"),
                    "average": st.column_config.NumberColumn(
                        "Avg. spent per month", format="%.2f €",
                        help="Over all months with transactions"),
                    "budget": st.column_config.NumberColumn(
                        "Monthly budget", format="%.2f €", min_value=0, step=10),
                },
            )
            if st.form_submit_button("Save budgets", type="primary", icon=":material/save:"):
                storage.set_budgets(conn, {
                    row.category: row.budget for row in edited.itertuples()
                    if pd.notna(row.budget)
                })
                st.success("Budgets saved.", icon=":material/check_circle:")

    with yours:
        with st.container(border=True):
            with st.form("add_category", clear_on_submit=True, border=False):
                c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
                name = c1.text_input("New category", placeholder="e.g. Kids")
                if c2.form_submit_button("Add", icon=":material/add:") and name.strip():
                    storage.add_custom_category(conn, name)
                    st.success(f"Added **{name.strip()}**. Pick it in the Transactions table.")
        st.caption("Available categories")
        st.markdown(" ".join(
            f":{'gray' if name in categorizer.excluded else 'blue'}-badge[{name}]"
            for name in all_categories(conn, categorizer)
        ))
        if categorizer.excluded:
            st.caption(f":material/swap_horiz: Not counted as income or spending: "
                       f"{', '.join(categorizer.excluded)}.")

    with remembered:
        st.caption("Created when you change a category with “apply to same payee” switched on.")
        learned = storage.learned_rules(conn)
        if not learned:
            st.info("None yet.", icon=":material/info:")
        with st.container(border=True):
            for key, category in sorted(learned.items()):
                c1, c2, c3 = st.columns([3, 2, 1], vertical_alignment="center")
                c1.markdown(f"`{key}`")
                c2.markdown(f":blue-badge[{category}]")
                if c3.button("Forget", key=f"forget_{key}", icon=":material/delete:",
                             type="tertiary"):
                    storage.delete_learned_rule(conn, key)
                    st.rerun()

    with rules:
        with st.container(border=True):
            st.write(
                f"Pattern rules live in `{RULES_PATH}`. After editing that file, re-run the "
                "automatic categorization. Categories you set by hand are never touched."
            )
            if st.button("Re-run automatic categorization", icon=":material/refresh:"):
                count = storage.recategorize(conn, categorizer)
                st.success(f"Re-categorized {count} transactions.", icon=":material/check_circle:")
        for category, patterns in categorizer.rules.items():
            with st.expander(f"{category} · {len(patterns)} patterns"):
                st.markdown(", ".join(f"`{p.pattern}`" for p in patterns))


# --------------------------------------------------------------------------- navigation

PAGES = {
    "month": st.Page(dashboard_page, title="Dashboard", icon=":material/space_dashboard:",
                     default=True),
    "year": st.Page(year_page, title="Year overview", icon=":material/calendar_month:",
                    url_path="year"),
    "transactions": st.Page(transactions_page, title="Transactions",
                            icon=":material/receipt_long:", url_path="transactions"),
    "import": st.Page(import_page, title="Import", icon=":material/upload_file:",
                      url_path="import"),
    "categories": st.Page(categories_page, title="Categories", icon=":material/sell:",
                          url_path="categories"),
}

st.logo(str(ASSETS / f"logo_{theme()}.svg"), icon_image=str(ASSETS / "icon.svg"), size="large")
page = st.navigation(
    {
        "Insights": [PAGES["month"], PAGES["year"]],
        "Manage": [PAGES["transactions"], PAGES["import"], PAGES["categories"]],
    }
)
st.sidebar.caption(":material/lock: Your data stays on this computer.")
if "toast" in st.session_state:
    st.toast(st.session_state.pop("toast"), icon=":material/check_circle:")
page.run()
