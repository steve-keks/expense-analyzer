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
        margin=dict(l=0, r=8, t=8, b=0),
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


def show_chart(fig: go.Figure, height: int) -> None:
    st.plotly_chart(style_figure(fig, height), use_container_width=True, config=CHART_CONFIG)


# --------------------------------------------------------------------------- pages


def overview_page():
    conn = get_connection()
    df, excluded = load_for_totals(conn)
    picker = page_header("Month overview", "Where your money went this month.")
    if df.empty:
        empty_state()
        return

    months = sorted(analysis.with_month(df)["month"].unique(), reverse=True)
    month = picker.selectbox("Month", months, format_func=month_label, label_visibility="collapsed")
    excluded_note(excluded[excluded["date"].dt.to_period("M").astype(str) == month])

    # This month plus up to five before it, oldest first, for the trend lines in the cards.
    index = months.index(month)
    window = [analysis.month_summary(df, m) for m in reversed(months[index:index + 6])]
    summary, previous = window[-1], (window[-2] if len(window) > 1 else None)

    def delta(key):
        return euro(summary[key] - previous[key]) if previous else None

    trend = "vs. previous month" if previous else None
    c1, c2, c3 = st.columns(3)
    c1.metric("Income", euro(summary["income"]), delta("income"), border=True,
              icon=":material/arrow_downward:", delta_description=trend,
              chart_data=[s["income"] for s in window], chart_type="area")
    c2.metric("Expenses", euro(summary["expenses"]), delta("expenses"), delta_color="inverse",
              border=True, icon=":material/arrow_upward:", delta_description=trend,
              chart_data=[s["expenses"] for s in window], chart_type="area")
    c3.metric("Net", euro(summary["net"]), delta("net"), border=True,
              icon=":material/account_balance_wallet:", delta_description=trend,
              chart_data=[s["net"] for s in window], chart_type="bar")

    by_category = analysis.expenses_by_category(df, month)
    left, right = st.columns([2, 3])
    with left, st.container(border=True, height="stretch"):
        st.subheader("Spending by category")
        if by_category.empty:
            st.caption("No spending this month.")
        else:
            fig = go.Figure(
                go.Bar(
                    x=by_category.values,
                    y=by_category.index,
                    orientation="h",
                    marker_color=SERIES[theme()][0],
                    hovertemplate="%{y}: %{x:,.2f} €<extra></extra>",
                )
            )
            fig.update_yaxes(autorange="reversed", showgrid=False)
            fig.update_xaxes(ticksuffix=" €")
            show_chart(fig, 40 + 32 * len(by_category))
            with st.expander("Show as table", icon=":material/table_rows:"):
                st.dataframe(
                    by_category.rename("Spent").to_frame(),
                    use_container_width=True,
                    column_config={"Spent": st.column_config.NumberColumn(format="%.2f €")},
                )

    with right, st.container(border=True, height="stretch"):
        st.subheader("Monthly spending")
        st.caption("Your five biggest categories over time; the rest is grouped as Other.")
        # Colors follow the category: ranked by all-time spending, not by the
        # selected month, so they never repaint when you switch months.
        top = list(analysis.expenses_by_category(df).index[:TOP_CATEGORIES])
        table = analysis.monthly_by_category(df, top)
        colors = dict(zip(top, SERIES[theme()]), Other=CHROME[theme()]["other"])
        fig = go.Figure(
            [
                go.Bar(
                    name=name,
                    x=[month_label(m, "%b %y") for m in table.index],
                    y=table[name],
                    marker_color=colors[name],
                    marker_line=dict(width=0),
                    hovertemplate=f"{name}: %{{y:,.2f}} €<extra></extra>",
                )
                for name in table.columns
            ]
        )
        fig.update_layout(barmode="stack", hovermode="x unified", legend_traceorder="normal")
        fig.update_yaxes(ticksuffix=" €")
        fig.update_xaxes(showgrid=False)
        show_chart(fig, 340)

    with st.container(border=True):
        st.subheader("Biggest expenses")
        month_rows = analysis.with_month(df).query("month == @month and amount < 0")
        biggest = month_rows.nsmallest(10, "amount")[["date", "payee", "category", "amount"]]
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
    yours, remembered, rules = st.tabs(
        [":material/sell: Categories", ":material/person_pin: Remembered payees",
         ":material/rule: Automatic rules"]
    )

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
    "month": st.Page(overview_page, title="Month overview", icon=":material/space_dashboard:",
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
