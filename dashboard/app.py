"""Local Garmin dashboard for one signed-in profile."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import accounts, fetch_data, insights, panels, signin
from dashboard.data_view import KM_PER_MI, load_all

# --------------------------------------------------------------------------- #
# Palette
# --------------------------------------------------------------------------- #
INK = "#12292C"
MUTED = "#5B7375"
FAINT = "#8CA1A5"
GRID = "#EAF0EF"
LINE = "#DBE5E4"
ACCENT = "#087E72"
HR = "#D55851"
STRESS = "#B87725"
BATTERY = "#058779"
STEPS = "#3174CB"
SLEEP = "#6F63CA"
VO2 = "#8064C8"
FONT = "-apple-system, BlinkMacSystemFont, Helvetica Neue, sans-serif"

st.set_page_config(page_title="Garmin Dashboard", page_icon=":material/monitor_heart:", layout="wide")
st.html(panels.STYLE)

# --------------------------------------------------------------------------- #
# Formatting helpers
# --------------------------------------------------------------------------- #
MI_PER_KM = 1 / KM_PER_MI


def fmt_secs(s) -> str:
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return "—"
    s = int(round(s))
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def fmt_hours(hours) -> str:
    minutes = round(hours * 60)
    return f"{minutes // 60} h {minutes % 60:02d} min"


def fmt_pace(p) -> str:
    if p is None or pd.isna(p) or p <= 0:
        return "—"
    m = int(p)
    sec = int(round((p - m) * 60))
    if sec == 60:
        m, sec = m + 1, 0
    return f"{m}:{sec:02d}"


def styled(fig: go.Figure, height: int = 300, ytitle: str | None = None, legend: bool = False) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=12, t=10, b=8),
        font=dict(family=FONT, size=13, color=INK),
        paper_bgcolor="white",
        plot_bgcolor="white",
        hovermode="x unified",
        showlegend=legend,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.0,
            x=0,
            bgcolor="rgba(0,0,0,0)",
            font=dict(size=12, color=MUTED),
        ),
    )
    fig.update_xaxes(
        automargin=True,
        showgrid=False,
        zeroline=False,
        linecolor=LINE,
        ticks="outside",
        tickcolor=LINE,
        tickfont=dict(color=MUTED),
    )
    fig.update_yaxes(
        automargin=True,
        showgrid=True,
        gridcolor=GRID,
        zeroline=False,
        title=ytitle,
        title_font=dict(size=12, color=MUTED),
        tickfont=dict(color=MUTED),
    )
    return fig


def section(title: str, caption: str = "") -> None:
    subtitle = f"<div class='section-cap'>{caption}</div>" if caption else ""
    st.html(f"<div class='section-title'>{title}</div>{subtitle}")


def trend(curr, prev, fmt="{:+.0f}", unit=""):
    """Format the change since the first reading in this period."""
    if curr is None or prev is None or pd.isna(curr) or pd.isna(prev):
        return None
    d = curr - prev
    if d == 0:
        return f"0{unit}"
    s = fmt.format(d) + unit
    return s


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #
if st.context.ip_address not in (None, "127.0.0.1", "::1"):
    st.error("Open this dashboard on your own computer.")
    st.stop()

account = accounts.current()
previous = st.session_state.get("generation")
if previous and (not account or previous != account.generation):
    st.session_state.clear()
    st.rerun()
if account is None:
    signin.show()
    st.stop()

st.session_state["generation"] = account.generation
snapshot = account.data / "dashboard.json"
D = load_all(snapshot, snapshot.stat().st_mtime_ns if snapshot.exists() else 0)
daily: pd.DataFrame = D["daily"]
acts: pd.DataFrame = D["acts"]
profile = D["profile"]

# --------------------------------------------------------------------------- #
# Time range, units and refresh
# --------------------------------------------------------------------------- #
today = pd.Timestamp(date.today())
brand, status, period, scale, sync, settings = st.columns(
    [3.65, 1.8, 1.45, 1.05, 1.12, 0.52], vertical_alignment="center"
)
with period:
    win = st.selectbox(
        "Time range",
        [30, 60, 90, 180, 365],
        index=4,
        format_func=lambda n: "Past year" if n == 365 else f"{n} days",
        label_visibility="collapsed",
    )
with scale:
    units = st.segmented_control(
        "Distance units",
        ["mi", "km"],
        required=True,
        width="stretch",
        default="mi" if profile.get("unit_system") == "statute_us" else "km",
        label_visibility="collapsed",
    )
with sync:
    refresh = st.button(
        "Sync", icon=":material/sync:", type="primary", width="stretch", help="Refresh from Garmin Connect"
    )
with settings, st.popover(":material/account_circle:", help="Account and bookmark"):
    st.markdown("**Garmin Connect**")
    st.caption("Bookmark this address with ⌘D on Mac or Ctrl+D on Windows and Linux.")
    st.code("http://127.0.0.1:8501/", language=None)
    st.caption("Sign out to switch Garmin accounts. Your history stays on this computer.")
    if st.button("Sign out", width="stretch"):
        try:
            accounts.sign_out(account)
            st.session_state.clear()
            load_all.clear()
            st.rerun()
        except accounts.AccountError as error:
            st.error(str(error))
with status:
    fetched = pd.Timestamp(profile["fetched_at"]) if profile.get("fetched_at") else None
    if fetched:
        stale = fetched.normalize() < today
        stamp = panels.day_label(fetched) if stale else fetched.strftime("%I:%M %p").lstrip("0")
        light = "led old" if stale else "led"
        st.html(f'<div class="sync-state"><span class="{light}"></span>Synced {stamp}</div>')

cutoff = today - timedelta(days=win - 1)
IMP = units == "mi"
DUNIT = "mi" if IMP else "km"
PUNIT = "/mi" if IMP else "/km"
FACTOR = MI_PER_KM if IMP else 1


def dist(df_col_km):
    return df_col_km * FACTOR


aa = acts[acts["date"].between(cutoff, today)].copy()
with brand:
    st.html(f"""<div class="brand">{panels.MARK}<div>
       <div class="brand-name">Garmin Dashboard</div>
       <div class="brand-sub">{panels.day_label(cutoff)}, {cutoff.year} – {panels.day_label(today)}, {today.year} &nbsp; · &nbsp; {len(aa)} activities</div>
       </div></div>""")
if refresh or st.session_state.pop("first_sync", False):
    progress = st.progress(0, text="Connecting to Garmin… The first year can take several minutes.")
    try:
        fetch_data.refresh(
            account, lambda i, n: progress.progress(i / n, text=f"Syncing Garmin · {i} of {n} days")
        )
        st.session_state["synced_now"] = True
        st.rerun()
    except accounts.AccountError as error:
        progress.empty()
        st.error(str(error))
if st.session_state.pop("synced_now", False):
    st.toast("Garmin data updated", icon=":material/check_circle:")
if daily.empty:
    st.info("Select **Sync** to load your first year of data.")
    st.stop()
if profile.get("unavailable"):
    st.caption("Could not update " + ", ".join(x.replace("_", " ") for x in profile["unavailable"]) + ".")
if profile.get("missing_sleep_responses"):
    st.caption(f"Sleep sync incomplete for {profile['missing_sleep_responses']} days.")

RUN_TYPES = insights.RUN_TYPES
dd = daily[daily["date"].between(cutoff, today)].copy()
runs_all = acts[acts["type"].isin(RUN_TYPES) & (acts["date"] <= today)].copy()
runs = aa[aa["type"].isin(RUN_TYPES)].copy()
if dd["date"].nunique() < win:
    st.warning(
        f"Daily summaries cover {dd['date'].nunique()} of {win} dates. "
        "Sync with Garmin to bring the cache up to date."
    )
if dd.empty:
    st.stop()


def col(df, name):
    return df[name] if (not df.empty and name in df) else pd.Series(dtype="float64")


def metric(label, value, detail):
    st.metric(label, value, detail, delta_color="off", delta_arrow="off")


def average_metric(label, field, unit="", digits=0):
    series = dd[field].dropna()
    value = f"{series.mean():,.{digits}f}{unit}" if len(series) else "—"
    metric(label, value, f"{len(series)} days recorded")


vo2_series = runs.groupby("date")["vo2max"].max().dropna()
periods = insights.comparison(dd, aa, today, win)
has_sleep = dd["sleep_hours"].notna().any()
tab_names = ["Overview", "Running", "Performance & body", "Vitals", "Activity"]
if has_sleep:
    tab_names.append("Sleep")
tab_names.append("✦ Astra insights")
tabs = st.tabs(tab_names, key="navigation", on_change="rerun")


# ---- helpers for charts --------------------------------------------------- #
def calendar_heatmap(dates, values, color, unit, height=190):
    """One column per Monday–Sunday week, including partial boundary weeks."""
    series = pd.Series(list(values), index=pd.to_datetime(dates))
    if series.dropna().empty:
        return None
    monday = cutoff - timedelta(days=cutoff.weekday())
    weeks = (today - monday).days // 7 + 1
    z = [[None] * weeks for _ in range(7)]
    text = [[""] * weeks for _ in range(7)]
    for day, value in series.items():
        if pd.isna(value) or not cutoff <= day <= today:
            continue
        row, column = day.weekday(), (day - monday).days // 7
        z[row][column] = value
        label = f"{value:,.0f}" if unit == "steps" else f"{value:,.1f}"
        text[row][column] = f"{day:%b %d, %Y} · {label} {unit}"
    fig = go.Figure(
        go.Heatmap(
            z=z,
            text=text,
            hoverinfo="text",
            hoverongaps=False,
            xgap=3,
            ygap=3,
            zmin=0,
            colorscale=[[0, "#F1F5F9"], [1, color]],
            showscale=False,
        )
    )
    fig.update_yaxes(
        autorange="reversed",
        showticklabels=True,
        tickvals=[0, 2, 4, 6],
        ticktext=["Mon", "Wed", "Fri", "Sun"],
    )
    months = pd.date_range(cutoff, today, freq="MS")
    fig.update_xaxes(tickvals=(months - monday).days // 7, ticktext=months.strftime("%b"))
    fig.update_yaxes(showgrid=False)
    return (
        styled(fig, height=height)
        .update_layout(hovermode="closest", margin=dict(l=46, r=15, t=6, b=32))
        .update_yaxes(showgrid=False)
    )


def monthly_metrics():
    """Use the same day and activity windows as the charts and totals."""
    calendar = dd.set_index("date").resample("MS")
    running = runs.set_index("date").resample("MS")
    monthly = calendar.agg(
        **{
            "Step days": ("steps", "count"),
            "Steps/day": ("steps", "mean"),
            "Rest HR (bpm)": ("resting_hr", "mean"),
            "Stress": ("avg_stress", "mean"),
            "BB low": ("bb_low", "mean"),
            "Nights": ("sleep_hours", "count"),
            "Sleep (h)": ("sleep_hours", "mean"),
        }
    )
    monthly.insert(0, "Runs", running.size().reindex(monthly.index, fill_value=0))
    mileage = dist(running["distance_km"].sum()).reindex(monthly.index, fill_value=0)
    monthly.insert(1, f"Run {DUNIT}", mileage)
    monthly.insert(0, "Month", monthly.index.strftime("%b %Y"))
    monthly["Steps/day"] = monthly["Steps/day"].round().astype("Int64")
    return monthly.round(1).iloc[::-1]


# =========================================================================== #
# OVERVIEW
# =========================================================================== #
if tabs[0].open:
    with tabs[0]:
        panels.headline(dd, runs, vo2_series, DUNIT, FACTOR, (ACCENT, STEPS, HR, VO2))
        main, recent = st.columns([1.85, 1], gap="medium")
        with recent:
            panels.changes(periods, DUNIT, FACTOR)
        with main, st.container(key="trends"):
            heading, menu = st.columns([1.45, 1], vertical_alignment="center")
            with menu:
                choice = st.selectbox(
                    "Trend",
                    [
                        "Running distance",
                        "VO₂ max",
                        "Resting heart rate",
                        "Daily steps",
                        "Stress",
                        "Body Battery",
                        "Sleep duration",
                    ],
                    label_visibility="collapsed",
                )
            fig = go.Figure()
            if choice == "Running distance":
                days = pd.date_range(cutoff, today)
                daily_dist = dist(runs.groupby("date")["distance_km"].sum().reindex(days, fill_value=0))
                data = daily_dist.resample("W-MON", closed="left", label="left").sum()
                peak = data.max()
                colors = [ACCENT if v == peak else "#51B6A6" for v in data]
                colors[-1] = "#9AD9CC" if today.weekday() < 6 else colors[-1]
                xlabels = [
                    f"{panels.day_label(max(w, cutoff))} – {panels.day_label(min(today, w + timedelta(days=6)))}"
                    for w in data.index
                ]
                fig.add_trace(
                    go.Bar(
                        x=data.index,
                        y=data,
                        marker_color=colors,
                        marker_line_width=0,
                        customdata=xlabels,
                        marker_cornerradius=4,
                        hovertemplate="%{customdata}<br>%{y:.1f} " + DUNIT + "<extra></extra>",
                    )
                )
                fig.update_layout(bargap=0.29)
                fig.update_yaxes(rangemode="tozero")
                title = "Weekly running"
                units_axis = DUNIT
                caption = (
                    (
                        f"{daily_dist.sum() * 7 / win:.1f} {DUNIT}/week · Peak {peak:.1f} {DUNIT} "
                        f"the week of {panels.day_label(data.idxmax())}"
                    )
                    if peak
                    else "No runs recorded in this period"
                )
            elif choice == "VO₂ max":
                title, units_axis = choice, "ml/kg/min"
                caption = "Garmin’s highest estimate per running day"
                fig.add_trace(
                    go.Scatter(
                        x=vo2_series.index,
                        y=vo2_series,
                        mode="lines+markers",
                        line=dict(color=VO2, width=2.5),
                        marker_size=5,
                        hovertemplate="%{x|%b %d} · %{y:.1f}<extra></extra>",
                    )
                )
            else:
                field, color, units_axis = {
                    "Resting heart rate": ("resting_hr", HR, "bpm"),
                    "Daily steps": ("steps", STEPS, "steps"),
                    "Stress": ("avg_stress", STRESS, "points"),
                    "Body Battery": ("bb_high", BATTERY, "daily high"),
                    "Sleep duration": ("sleep_hours", SLEEP, "hours"),
                }[choice]
                values = dd.set_index("date")[field]
                title = choice
                caption = f"{values.count()} readings · Line shows the 7-day average"
                fig.add_trace(
                    go.Scatter(
                        x=values.index,
                        y=values,
                        mode="markers",
                        marker=dict(size=5, color=color, opacity=0.45),
                        name="Daily",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=values.index,
                        y=values.rolling("7D", min_periods=2).mean(),
                        mode="lines",
                        line=dict(color=color, width=2.4),
                        name="7-day avg",
                    )
                )
            with heading:
                section(title, caption)
            if any(pd.Series(t.y).notna().any() for t in fig.data):
                styled(fig, height=260, ytitle=units_axis)
                fig.update_xaxes(tickformat="%b" if win >= 180 else "%b %d", nticks=10)
                fig.update_layout(margin=dict(l=58, r=14, t=14, b=35), hovermode="x unified")
                st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})
            else:
                st.info("No readings for this metric in the selected period.")

        with st.container(key="calendar"):
            by_day = runs.groupby("date")["distance_km"].sum()
            section(
                "Running calendar",
                f"{len(by_day)} days with runs · Darker squares show longer daily distances in {DUNIT}",
            )
            if len(by_day):
                ch = calendar_heatmap(by_day.index, dist(by_day), ACCENT, DUNIT)
                st.plotly_chart(ch, width="stretch", theme=None, config={"displayModeBar": False})
            else:
                st.info("No runs in this period.")
        with st.container(key="monthly"):
            section(
                "Month by month",
                "Only recorded days count toward averages. BB low is the daily Body Battery minimum. "
                "Today and the boundary months may be partial.",
            )
            st.dataframe(
                monthly_metrics(),
                width="stretch",
                hide_index=True,
                column_config={"Steps/day": st.column_config.NumberColumn(format="localized")},
            )


# =========================================================================== #
# RUNNING & TRAINING
# =========================================================================== #
if tabs[1].open:
    with tabs[1]:
        # Race predictions
        race = D["race"] or {}
        section("Race predictions", "Garmin model estimates")
        rc = st.columns(4)
        for i, (label, key) in enumerate(
            [("5K", "time5K"), ("10K", "time10K"), ("Half", "timeHalfMarathon"), ("Marathon", "timeMarathon")]
        ):
            with rc[i]:
                st.metric(label, fmt_secs(race.get(key)))

        short = runs.distance_km < 0.5
        pace_runs = runs
        if short.any() and (~short).any():
            include = st.toggle(
                f"Include {short.sum()} runs under 500 m in the two pace charts",
                value=False,
                help="All runs count toward your totals and training load.",
            )
            if not include:
                pace_runs = runs.loc[~short]
        c1, c2 = st.columns(2)
        with c1:
            section("Pace trend", f"Minutes{PUNIT} · faster runs appear higher")
            pcol = "pace_min_mi" if IMP else "pace_min_km"
            rp = pace_runs.dropna(subset=[pcol])
            if not rp.empty:
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=rp["start_local"],
                        y=rp[pcol],
                        mode="markers",
                        marker=dict(size=7, color=ACCENT, opacity=0.65),
                        name="Run",
                        customdata=dist(rp["distance_km"]),
                        hovertemplate="%{x|%b %d}<br>%{y:.2f} "
                        + PUNIT
                        + "<br>%{customdata:.1f} "
                        + DUNIT
                        + "<extra></extra>",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=rp["start_local"],
                        y=rp[pcol].rolling(5, min_periods=1).mean(),
                        mode="lines",
                        line=dict(color=INK, width=2),
                        name="5-run avg",
                    )
                )
                fig.update_yaxes(autorange="reversed", rangemode="normal")
                st.plotly_chart(styled(fig, height=300, ytitle=PUNIT, legend=True), width="stretch")
            else:
                st.info("No running pace data.")
        with c2:
            section("Heart rate vs pace", "Larger circles are longer runs. Darker circles are more recent.")
            pcol = "pace_min_mi" if IMP else "pace_min_km"
            re = pace_runs.dropna(subset=[pcol, "avg_hr", "distance_km"])
            if not re.empty:
                fig = go.Figure(
                    go.Scatter(
                        x=re[pcol],
                        y=re["avg_hr"],
                        mode="markers",
                        marker=dict(
                            size=(dist(re["distance_km"]) * 2.2 + 5),
                            color=re["date"].astype("int64"),
                            colorscale=[[0, "#AEDCD4"], [1, ACCENT]],
                            opacity=0.8,
                            line=dict(width=0),
                        ),
                        customdata=dist(re["distance_km"]),
                        hovertemplate="%{x:.2f} " + PUNIT + "<br>%{y:.0f} bpm"
                        "<br>%{customdata:.1f} " + DUNIT + "<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=300, ytitle="avg bpm"), width="stretch")
                st.caption("Faster paces appear on the left. Lower points indicate lower average heart rate.")
            else:
                st.info("No HR/pace data.")

        # Training load — Fitness / Fatigue / Form (PMC)
        section(
            "Running load · Fitness, Fatigue & Form",
            "42-day and 7-day weighted averages of running load. Form = Fitness − Fatigue.",
        )
        if not runs_all.empty and runs_all["training_load"].notna().any():
            load = runs_all.dropna(subset=["training_load"]).copy()
            daily_load = load.groupby(load["date"].dt.normalize())["training_load"].sum()
            idx = pd.date_range(daily_load.index.min(), min(today, daily["date"].max()))
            dl = daily_load.reindex(idx, fill_value=0.0)
            ctl = dl.ewm(alpha=1 / 42, adjust=False).mean()
            atl = dl.ewm(alpha=1 / 7, adjust=False).mean()
            form = ctl - atl
            view = idx >= cutoff
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(
                    x=idx[view],
                    y=form[view],
                    mode="lines",
                    name="Form",
                    line=dict(color="#CBD5E1", width=0),
                    fill="tozeroy",
                    fillcolor="rgba(148,163,184,0.18)",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=idx[view],
                    y=ctl[view],
                    mode="lines",
                    name="Fitness (CTL)",
                    line=dict(color=VO2, width=2.5),
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=idx[view],
                    y=atl[view],
                    mode="lines",
                    name="Fatigue (ATL)",
                    line=dict(color=ACCENT, width=2),
                )
            )
            st.plotly_chart(styled(fig, height=300, ytitle="load", legend=True), width="stretch")
            fcur = float(form.iloc[-1])
            st.caption(
                f"Current form {fcur:+.0f} · A negative value means the 7-day average exceeds the 42-day average."
            )
        else:
            st.info("No training-load data.")

        c3, c4 = st.columns(2)
        with c3:
            section("Distance per run", DUNIT)
            rr = runs.dropna(subset=["distance_km"])
            if not rr.empty:
                fig = go.Figure(
                    go.Bar(
                        x=rr["start_local"],
                        y=dist(rr["distance_km"]),
                        marker_color=ACCENT,
                        marker_line_width=0,
                        hovertemplate="%{x|%b %d}<br>%{y:.2f} " + DUNIT + "<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=270, ytitle=DUNIT), width="stretch")
        with c4:
            section("Time in HR zones", "Aggregate minutes · last window")
            zcols = [f"hr_zone_{i}" for i in range(1, 6)]
            if not runs.empty and all(c in runs for c in zcols):
                mins = [runs[c].sum() / 60 for c in zcols]
                zcolors = ["#BFDBFE", "#86EFAC", "#FDE047", "#FB923C", "#EF4444"]
                fig = go.Figure(
                    go.Bar(
                        x=[f"Z{i}" for i in range(1, 6)],
                        y=mins,
                        marker_color=zcolors,
                        marker_line_width=0,
                        hovertemplate="%{x}<br>%{y:.0f} min<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=270, ytitle="minutes"), width="stretch")

        # Personal records + recent runs
        section("Personal records", "All-time Garmin records")
        prs = D["prs"] or []
        if prs:
            rows = []
            for p in prs:
                v = p.get("value")
                # Resolve labels at display time so old caches get corrections too.
                label, kind = insights.PR_LABELS.get(p.get("type_id"), (None, None))
                if not label or pd.isna(v):
                    continue
                if kind == "time":
                    val = fmt_secs(v)
                elif kind == "distance":
                    val = f"{v / 1000 * FACTOR:.2f} {DUNIT}"
                elif kind == "days":
                    val = f"{v:,.0f} {'day' if v == 1 else 'days'}"
                else:
                    val = f"{v:,.0f}"
                rows.append({"Record": label, "Value": val, "Date": p.get("date")})
            if rows:
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            if len(rows) < len(prs):
                st.caption(f"Showing {len(rows)} of {len(prs)} Garmin records with known units and values.")

        section("Recent runs", "")
        if not runs.empty:
            pcol = "pace_min_mi" if IMP else "pace_min_km"
            show = runs.sort_values("start_local", ascending=False).head(12).copy()
            tbl = pd.DataFrame(
                {
                    "Date": show["start_local"].dt.strftime("%b %d"),
                    "Name": show["name"],
                    f"Dist ({DUNIT})": dist(show["distance_km"]).round(2),
                    "Time": (show["duration_min"] * 60).apply(fmt_secs),
                    f"Pace ({PUNIT})": show[pcol].apply(fmt_pace),
                    "Avg HR": show["avg_hr"].round(0),
                    "Load": show["training_load"].round(0),
                }
            )
            st.dataframe(tbl, hide_index=True, width="stretch")


# =========================================================================== #
# PERFORMANCE & BODY  —  aerobic ceiling, efficiency, recovery, lean mass
# =========================================================================== #
if tabs[2].open:
    with tabs[2]:
        # ---- VO₂ Max: the aerobic ceiling ------------------------------------- #
        section("Running VO₂ max", "Garmin estimates from runs in the selected period.")
        if len(vo2_series):
            v_now = float(vo2_series.iloc[-1])
            v_first = float(vo2_series.iloc[0])
            v_best = float(vo2_series.max())
            m1, m2, m3 = st.columns(3)
            with m1:
                st.metric("Current VO₂ Max", f"{v_now:.0f}", trend(v_now, v_first, fmt="{:+.0f}"))
            with m2:
                st.metric("Best in period", f"{v_best:.0f}")
            with m3:
                st.metric("Span", f"{len(vo2_series)} readings")

            vs = vo2_series
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(
                    x=list(vs.index),
                    y=list(vs.values),
                    mode="lines+markers",
                    line=dict(color=VO2, width=2),
                    marker=dict(size=8, color=VO2),
                    name="VO₂ Max",
                    hovertemplate="%{x|%b %d}<br>VO₂ %{y:.1f}<extra></extra>",
                )
            )
            st.plotly_chart(styled(fig, height=260, ytitle="ml/kg/min"), width="stretch")
        else:
            st.info("No VO₂ Max data yet — it is estimated from outdoor runs with heart rate.")

        st.write("")

        # ---- Efficiency factor + intensity balance ---------------------------- #
        c1, c2 = st.columns(2)
        with c1:
            section("Aerobic efficiency", "Distance per heartbeat on each run.")
            ef = runs.dropna(subset=["avg_hr", "distance_km", "duration_min"]).copy()
            ef = ef[(ef["avg_hr"] > 0) & (ef["duration_min"] > 0)]
            if not ef.empty:
                # Metres per minute divided by beats per minute.
                ef["ef"] = (ef["distance_km"] * 1000 / ef["duration_min"]) / ef["avg_hr"]
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=ef["date"],
                        y=ef["ef"],
                        mode="markers",
                        marker=dict(size=8, color=VO2, opacity=0.45),
                        name="Per run",
                        hovertemplate="%{x|%b %d}<br>EF %{y:.3f}<extra></extra>",
                    )
                )
                if len(ef) >= 5:
                    fig.add_trace(
                        go.Scatter(
                            x=ef["date"],
                            y=ef["ef"].rolling(5, min_periods=2).mean(),
                            mode="lines",
                            line=dict(color=VO2, width=2),
                            name="5-run trend",
                            hovertemplate="%{x|%b %d}<br>trend %{y:.3f}<extra></extra>",
                        )
                    )
                st.plotly_chart(styled(fig, height=280, ytitle="m/beat", legend=True), width="stretch")
            else:
                st.info("Need runs with heart rate to compute efficiency.")

        with c2:
            section(
                "Intensity balance", "Weekly share of recorded running time in each heart rate zone group."
            )
            zc = ["hr_zone_1", "hr_zone_2", "hr_zone_3", "hr_zone_4", "hr_zone_5"]
            if all(c in runs.columns for c in zc) and not runs.empty:
                z = runs.copy()
                z["week"] = z["date"].dt.to_period("W").dt.start_time
                zg = z.groupby("week")[zc].sum()
                zg = zg[zg.sum(axis=1) > 0]
                if not zg.empty:
                    total = zg.sum(axis=1)
                    easy = (zg["hr_zone_1"] + zg["hr_zone_2"]) / total * 100
                    hard = (zg["hr_zone_3"] + zg["hr_zone_4"] + zg["hr_zone_5"]) / total * 100
                    fig = go.Figure()
                    fig.add_trace(
                        go.Bar(
                            x=easy.index,
                            y=easy.values,
                            name="Easy (Z1–2)",
                            marker_color=STEPS,
                            marker_line_color="white",
                            marker_line_width=1.5,
                            hovertemplate="%{x|%b %d}<br>Easy %{y:.0f}%<extra></extra>",
                        )
                    )
                    fig.add_trace(
                        go.Bar(
                            x=hard.index,
                            y=hard.values,
                            name="Hard (Z3–5)",
                            marker_color=ACCENT,
                            marker_line_color="white",
                            marker_line_width=1.5,
                            hovertemplate="%{x|%b %d}<br>Hard %{y:.0f}%<extra></extra>",
                        )
                    )
                    fig.update_layout(barmode="stack", yaxis_range=[0, 100])
                    st.plotly_chart(styled(fig, height=280, ytitle="% of time", legend=True), width="stretch")
                    avg_easy = 100 * (zg["hr_zone_1"] + zg["hr_zone_2"]).sum() / total.sum()
                    st.caption(
                        f"{avg_easy:.0f}% of recorded time was in zones 1–2 "
                        f"and {100 - avg_easy:.0f}% in zones 3–5."
                    )
                else:
                    st.info("No heart-rate zone data in this window.")
            else:
                st.info("No heart-rate zone data available.")

        st.write("")

        # ---- Recovery quality ------------------------------------------------- #
        c3, c4 = st.columns(2)
        with c3:
            section(
                "Resting HR vs baseline",
                "Baseline is the median of the last 60 available readings in this period.",
            )
            r = dd.dropna(subset=["resting_hr"])
            if not r.empty:
                base = float(r["resting_hr"].tail(60).median())
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=r["date"],
                        y=r["resting_hr"],
                        mode="lines",
                        line=dict(color=HR, width=2),
                        name="Resting HR",
                        hovertemplate="%{x|%b %d}<br>%{y:.0f} bpm<extra></extra>",
                    )
                )
                fig.add_hline(
                    y=base,
                    line=dict(color=MUTED, width=1.5, dash="dash"),
                    annotation_text=f"baseline {base:.0f}",
                    annotation_font=dict(size=11, color=MUTED),
                )
                st.plotly_chart(styled(fig, height=280, ytitle="bpm", legend=True), width="stretch")
            else:
                st.info("No resting heart-rate data.")

        with c4:
            section("Daily recharge", "Total Body Battery points gained each day.")
            b = dd.dropna(subset=["bb_charged"]) if "bb_charged" in dd else pd.DataFrame()
            if not b.empty:
                fig = go.Figure(
                    go.Bar(
                        x=b["date"],
                        y=b["bb_charged"],
                        marker_color=BATTERY,
                        marker_line_width=0,
                        name="Charged",
                        hovertemplate="%{x|%b %d}<br>+%{y:.0f}<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=280, ytitle="points"), width="stretch")
            else:
                st.info("No Body Battery recharge data.")

        st.write("")

        # ---- Lean mass / body composition ------------------------------------- #
        section("Lean muscle & body composition", "Garmin weight and muscle mass readings for this period.")
        body = D.get("body") or {}
        wlist = body.get("dateWeightList") or []
        if wlist:
            bdf = pd.DataFrame(wlist)
            dcol = "calendarDate" if "calendarDate" in bdf else "date"
            bdf[dcol] = pd.to_datetime(bdf[dcol], errors="coerce")
            bdf = bdf[bdf[dcol].between(cutoff, today)].sort_values(dcol)
            # Garmin reports mass in grams
            for src, lbl in (("weight", "Weight"), ("muscleMass", "Lean muscle")):
                if src in bdf:
                    bdf[lbl] = pd.to_numeric(bdf[src], errors="coerce") / 1000.0
                    if IMP:
                        bdf[lbl] = bdf[lbl] * 2.20462
            unit = "lb" if IMP else "kg"
            have = [c for c in ("Weight", "Lean muscle") if c in bdf and bdf[c].notna().any()]
            if have:
                b1, b2 = st.columns(2)
                for cont, lbl, colr in zip((b1, b2), have, (INK, BATTERY), strict=False):
                    with cont:
                        ser = bdf.dropna(subset=[lbl])
                        st.metric(
                            lbl,
                            f"{ser[lbl].iloc[-1]:.1f} {unit}",
                            trend(ser[lbl].iloc[-1], ser[lbl].iloc[0], fmt="{:+.1f}", unit=f" {unit}"),
                        )
                        fig = go.Figure(
                            go.Scatter(
                                x=ser[dcol],
                                y=ser[lbl],
                                mode="lines+markers",
                                line=dict(color=colr, width=2),
                                marker=dict(size=8, color=colr),
                                name=lbl,
                                hovertemplate="%{x|%b %d}<br>%{y:.1f} " + unit + "<extra></extra>",
                            )
                        )
                        st.plotly_chart(styled(fig, height=240, ytitle=unit), width="stretch")
            else:
                st.info("No weight or muscle mass readings in this period.")
        else:
            st.info("Garmin returned no body composition readings for this period.")

        st.write("")

        # ---- Strength logging ------------------------------------------------- #
        section(
            "Strength sessions logged", "Weekly count of activities Garmin classifies as strength training."
        )
        LIFT = ["strength_training"]
        lw = aa[aa["type"].isin(LIFT)]
        if not lw.empty:
            lw = lw.copy()
            lw["week"] = lw["date"].dt.to_period("W").dt.start_time
            cnt = lw.groupby("week").size()
            fig = go.Figure(
                go.Bar(
                    x=cnt.index,
                    y=cnt.values,
                    marker_color=SLEEP,
                    marker_line_width=0,
                    name="Sessions",
                    hovertemplate="%{x|%b %d}<br>%{y} sessions<extra></extra>",
                )
            )
            st.plotly_chart(styled(fig, height=240, ytitle="sessions"), width="stretch")
        else:
            st.info("No strength sessions recorded for this period.")


# =========================================================================== #
# VITALS
# =========================================================================== #
if tabs[3].open:
    with tabs[3]:
        v1, v2, v3 = st.columns(3)
        with v1:
            average_metric("Avg stress", "avg_stress", digits=1)
        with v2:
            average_metric("Avg Body Battery low", "bb_low", digits=1)
        with v3:
            average_metric("Avg Body Battery high", "bb_high", digits=1)
        c1, c2 = st.columns(2)
        with c1:
            section("Stress", "Daily average · 0–100")
            s = dd.dropna(subset=["avg_stress"])
            if not s.empty:
                fig = go.Figure()
                fig.add_hrect(y0=0, y1=25, fillcolor="#D1FAE5", opacity=0.5, line_width=0)
                fig.add_hrect(y0=25, y1=50, fillcolor="#FEF3C7", opacity=0.4, line_width=0)
                fig.add_hrect(y0=50, y1=100, fillcolor="#FEE2E2", opacity=0.35, line_width=0)
                fig.add_trace(
                    go.Scatter(
                        x=s["date"],
                        y=s["avg_stress"],
                        mode="lines",
                        line=dict(color=STRESS, width=2),
                        hovertemplate="%{x|%b %d}<br>%{y:.0f}<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=280, ytitle="stress"), width="stretch")
        with c2:
            section("Body Battery", "Daily high → low energy range")
            b = dd.dropna(subset=["bb_high", "bb_low"])
            if not b.empty:
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=b["date"],
                        y=b["bb_high"],
                        mode="lines",
                        line=dict(color=BATTERY, width=0),
                        name="High",
                        showlegend=False,
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=b["date"],
                        y=b["bb_low"],
                        mode="lines",
                        line=dict(color=BATTERY, width=0),
                        fill="tonexty",
                        fillcolor="rgba(16,185,129,0.18)",
                        name="Low",
                        showlegend=False,
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=b["date"],
                        y=b["bb_high"],
                        mode="lines",
                        line=dict(color=BATTERY, width=2),
                        name="High",
                        hovertemplate="High %{y:.0f}<extra></extra>",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=b["date"],
                        y=b["bb_low"],
                        mode="lines",
                        line=dict(color="#34D399", width=1.5, dash="dot"),
                        name="Low",
                        hovertemplate="Low %{y:.0f}<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=280, ytitle="0–100"), width="stretch")

        c3, c4 = st.columns(2)
        with c3:
            section("Heart rate range", "Daily min / resting / max")
            h = dd.dropna(subset=["max_hr"])
            if not h.empty:
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=h["date"],
                        y=h["max_hr"],
                        mode="lines",
                        line=dict(color="#FCA5A5", width=1.5),
                        name="Max",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=h["date"],
                        y=h["resting_hr"],
                        mode="lines",
                        line=dict(color=HR, width=2),
                        name="Resting",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=h["date"],
                        y=h["min_hr"],
                        mode="lines",
                        line=dict(color="#FECACA", width=1.5),
                        name="Min",
                    )
                )
                st.plotly_chart(styled(fig, height=280, ytitle="bpm", legend=True), width="stretch")
        with c4:
            section("Respiration", "Average waking breaths/min")
            rr = dd.dropna(subset=["avg_waking_respiration"])
            if not rr.empty:
                fig = go.Figure(
                    go.Scatter(
                        x=rr["date"],
                        y=rr["avg_waking_respiration"],
                        mode="lines",
                        line=dict(color=SLEEP, width=2),
                        hovertemplate="%{x|%b %d}<br>%{y:.0f} br/min<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=280, ytitle="br/min"), width="stretch")
            else:
                st.info("No respiration data.")

        section(
            "Weekly intensity minutes",
            "Moderate minutes plus twice the vigorous minutes. The line shows your Garmin goal when available.",
        )
        im = dd.dropna(subset=["moderate_intensity_min", "vigorous_intensity_min"], how="all").copy()
        if not im.empty:
            im["im"] = im["moderate_intensity_min"].fillna(0) + 2 * im["vigorous_intensity_min"].fillna(0)
            weeks = im.set_index("date").resample("W-MON", closed="left", label="left")
            minutes = weeks["im"].sum(min_count=1)
            goal = weeks["intensity_min_goal"].last()
            fig = go.Figure(
                go.Bar(
                    x=minutes.index,
                    y=minutes,
                    marker_color=BATTERY,
                    marker_line_width=0,
                    name="Intensity",
                    hovertemplate="%{x|%b %d}<br>%{y:.0f} min<extra></extra>",
                )
            )
            if goal.notna().any():
                fig.add_trace(
                    go.Scatter(
                        x=goal.index, y=goal, name="Garmin goal", line=dict(color=INK, width=2, dash="dot")
                    )
                )
            st.plotly_chart(styled(fig, height=250, ytitle="minutes"), width="stretch")


# =========================================================================== #
# STEPS & ACTIVITY
# =========================================================================== #
if tabs[4].open:
    with tabs[4]:
        s1, s2, s3 = st.columns(3)
        with s1:
            steps = dd["steps"].dropna()
            metric("Total steps", f"{steps.sum():,.0f}" if len(steps) else "—", f"{len(steps)} days recorded")
        with s2:
            have_goal = dd.dropna(subset=["steps", "step_goal"])
            reached = (have_goal["steps"] >= have_goal["step_goal"]).sum()
            metric("Step goal reached", f"{reached} days", f"Of {len(have_goal)} days with data")
        with s3:
            average_metric("Avg active calories", "active_calories", " kcal")
        c1, c2 = st.columns(2)
        with c1:
            section("Steps", "Daily with 7-day average")
            s = dd
            if s["steps"].notna().any():
                fig = go.Figure()
                fig.add_trace(
                    go.Bar(
                        x=s["date"],
                        y=s["steps"],
                        marker_color=STEPS,
                        marker_line_width=0,
                        name="Steps",
                        hovertemplate="%{x|%b %d}<br>%{y:,.0f}<extra></extra>",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=s["date"],
                        y=s.rolling("7D", on="date")["steps"].mean(),
                        mode="lines",
                        line=dict(color=INK, width=2),
                        name="7-day avg",
                    )
                )
                st.plotly_chart(styled(fig, height=280, ytitle="steps", legend=True), width="stretch")
        with c2:
            section("Calories", "Total vs active")
            s = dd.dropna(subset=["total_calories"])
            if not s.empty:
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=s["date"],
                        y=s["total_calories"],
                        mode="lines",
                        line=dict(color=FAINT, width=1.5),
                        name="Total",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=s["date"],
                        y=s["active_calories"],
                        mode="lines",
                        line=dict(color=ACCENT, width=2),
                        fill="tozeroy",
                        fillcolor="rgba(8,126,114,0.10)",
                        name="Active",
                    )
                )
                st.plotly_chart(styled(fig, height=280, ytitle="kcal", legend=True), width="stretch")

        c3, c4 = st.columns(2)
        with c3:
            section("Floors climbed", "Daily")
            s = dd.dropna(subset=["floors_ascended"])
            if not s.empty:
                fig = go.Figure(
                    go.Bar(
                        x=s["date"],
                        y=s["floors_ascended"],
                        marker_color="#0EA5E9",
                        marker_line_width=0,
                        hovertemplate="%{x|%b %d}<br>%{y:.0f} floors<extra></extra>",
                    )
                )
                st.plotly_chart(styled(fig, height=260, ytitle="floors"), width="stretch")
        with c4:
            section("Active vs sedentary", "Daily hours")
            s = dd.dropna(subset=["sedentary_sec"])
            if not s.empty:
                active_h = (s["highly_active_sec"].fillna(0) + s["active_sec"].fillna(0)) / 3600
                sed_h = s["sedentary_sec"].fillna(0) / 3600
                fig = go.Figure()
                fig.add_trace(
                    go.Bar(x=s["date"], y=active_h, name="Active", marker_color=BATTERY, marker_line_width=0)
                )
                fig.add_trace(
                    go.Bar(
                        x=s["date"], y=sed_h, name="Sedentary", marker_color="#E2E8F0", marker_line_width=0
                    )
                )
                fig.update_layout(barmode="stack")
                st.plotly_chart(styled(fig, height=260, ytitle="hours", legend=True), width="stretch")

        section("Steps calendar", f"Last {win} days · blank dates have no step reading")
        sd = dd.dropna(subset=["steps"])
        ch = calendar_heatmap(sd["date"], sd["steps"], STEPS, "steps")
        if ch:
            st.plotly_chart(ch, width="stretch")


# =========================================================================== #
# SLEEP (conditional)
# =========================================================================== #
if has_sleep and tabs[5].open:
    with tabs[5]:
        s = dd.dropna(subset=["sleep_hours"])
        sl1, sl2, sl3 = st.columns(3)
        with sl1:
            metric("Avg sleep", fmt_hours(s["sleep_hours"].mean()), f"{len(s)} nights recorded")
        with sl2:
            scores = s["sleep_score"].dropna()
            metric(
                "Avg sleep score",
                f"{scores.mean():.0f}" if len(scores) else "—",
                f"{len(scores)} nights scored",
            )
        with sl3:
            metric(
                "Latest sleep", fmt_hours(s["sleep_hours"].iloc[-1]), s["date"].iloc[-1].strftime("%b %d, %Y")
            )
        section("Sleep duration & stages", "Hours per recorded night, including awake time")
        fig = go.Figure()
        for label, c_, color in [
            ("deep_sleep_hours", "Deep", "#3730A3"),
            ("light_sleep_hours", "Light", "#818CF8"),
            ("rem_sleep_hours", "REM", "#C4B5FD"),
            ("awake_hours", "Awake", "#FCA5A5"),
        ]:
            if label in s:
                fig.add_trace(
                    go.Bar(x=s["date"], y=s[label], name=c_, marker_color=color, marker_line_width=0)
                )
        fig.update_layout(barmode="stack")
        st.plotly_chart(styled(fig, height=320, ytitle="hours", legend=True), width="stretch")
        if col(s, "sleep_score").notna().any():
            section("Sleep score", "")
            ss = s.dropna(subset=["sleep_score"])
            fig = go.Figure(
                go.Scatter(
                    x=ss["date"], y=ss["sleep_score"], mode="lines+markers", line=dict(color=SLEEP, width=2)
                )
            )
            st.plotly_chart(styled(fig, height=240, ytitle="score"), width="stretch")


if tabs[-1].open:
    with tabs[-1]:
        panels.astra(dd, aa, D, cutoff, today, DUNIT, periods, account)
