"""Presentation helpers shared by the local dashboard and the macOS app."""

from __future__ import annotations

import json
from base64 import b64encode
from datetime import datetime
from hashlib import sha256
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from dashboard import accounts, insights, keychain

STYLE = Path(__file__).with_name("style.css")


def svg_image(svg, alt=""):
    # The HTML sanitizer accepts images but drops inline SVG nodes.
    source = svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    url = b64encode(source.encode("utf-8")).decode("ascii")
    return f'<img alt="{escape(alt)}" src="data:image/svg+xml;base64,{url}">'


MARK = svg_image("""<svg viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48"
rx="13" fill="#113638"/><path d="M8 26H15L20 13L27 34L32 22H38" fill="none"
stroke="#78F5CE" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="38" cy="22" r="2.7" fill="white"/></svg>""")
ICONS = {
    "running": "M3 18l5-8 4 5 5-10 4 6M3 21h18",
    "steps": "M3 19h6v-5h6V9h6V4",
    "heart": "M21 8.4C21 3 14 2 12 7 10 2 3 3 3 8.4c0 4.3 5.1 8.6 9 12 3.9-3.4 9-7.7 9-12Z",
    "vo2": "M2 12h4l4-9 4 18 4-10h4",
}


def sparkline(values, color, name):
    """Small multiples use real time coordinates and break at missing buckets."""
    items = list(values)
    known = [v for v in items if pd.notna(v)]
    if len(known) < 2:
        return ""
    lo, hi = min(known), max(known)
    lines = []
    down = False
    for i, v in enumerate(items):
        if pd.isna(v):
            down = False
            continue
        x = 2 + i * 92 / (len(items) - 1)
        y = 18 if hi == lo else 31 - 26 * (v - lo) / (hi - lo)
        lines.append(f"{'L' if down else 'M'}{x:.2f},{y:.2f}")
        down = True
    return svg_image(
        f"""<svg viewBox="0 0 98 36" preserveAspectRatio="none" role="img"
        aria-label="{name} trend"><path d="{" ".join(lines)}" stroke="{color}"
        stroke-linecap="round" stroke-linejoin="round" stroke-width="2.2" fill="none"/>
        <circle cx="{x:.2f}" cy="{y:.2f}" r="2.8" fill="{color}"/></svg>""",
        name + " trend",
    )


def tile(icon, label, value, unit, caption, series, color):
    glyph = svg_image(f"""<svg viewBox="0 0 24 24"
        fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round"
        stroke-width="2.1"><path d="{ICONS[icon]}"/></svg>""")
    return f"""<div class="tile"><div class="tile-label">{glyph}{label}</div>
        <div class="tile-mid"><div class="tile-number">{value}<span class="tile-unit">{unit}</span></div>
        {sparkline(series, color, label)}</div><div class="tile-note">{caption}</div></div>"""


def headline(daily, runs, vo2, unit, factor, colors):
    """All four card values and their data coverage follow the selected dates."""
    step = daily.steps.dropna()
    hr = daily.resting_hr.dropna()
    days = daily.set_index("date")
    freq = "W-SUN" if len(daily) > 95 else "D"
    series = runs.groupby("date").distance_km.sum().reindex(days.index, fill_value=0)
    mileage = runs.distance_km.sum() * factor
    trend = vo2.reindex(days.index).resample(freq).last()
    if len(vo2):
        change = vo2.iloc[-1] - vo2.iloc[0]
        detail = (
            f"{vo2.index[-1]:%b %d} · {change:+.0f} since {vo2.index[0]:%b %d}"
            if len(vo2) > 1
            else f"Recorded {vo2.index[-1]:%b %d}"
        )
    else:
        detail = "No readings"
    cards = [
        tile(
            "running",
            "Running distance",
            f"{mileage:,.1f}",
            unit,
            f"{len(runs)} runs · {runs.duration_min.sum() / 60:.1f} hours",
            series.resample(freq).sum() * factor,
            colors[0],
        ),
        tile(
            "steps",
            "Daily steps",
            f"{step.mean():,.0f}" if len(step) else "—",
            "",
            f"Average over {len(step)} recorded days",
            days.steps.resample(freq).mean(),
            colors[1],
        ),
        tile(
            "heart",
            "Resting heart rate",
            f"{hr.mean():.0f}" if len(hr) else "—",
            "bpm",
            f"Average over {len(hr)} recorded days",
            days.resting_hr.resample(freq).mean(),
            colors[2],
        ),
        tile(
            "vo2", "Latest VO₂ max", f"{vo2.iloc[-1]:.0f}" if len(vo2) else "—", "", detail, trend, colors[3]
        ),
    ]
    st.html('<div class="tile-grid">' + "".join(cards) + "</div>")


def day_label(value):
    """Format a day without OS-specific strftime flags."""
    day = pd.Timestamp(value)
    return f"{day:%b} {day.day}"


def changes(periods, unit, factor):
    previous, recent = periods
    n = recent["days"]

    def interval(s):
        return f"{day_label(s['start'])} – {day_label(s['end'])}"

    current = recent["running_km"] * factor
    prior = previous["running_km"] * factor
    delta = current - prior
    if min(previous["daily_summaries"], recent["daily_summaries"]) < n:
        st.info("The saved daily history is too short for two complete comparison periods.")
        return
    title = f"You ran {abs(delta):.1f} {unit} {'more' if delta > 0 else 'less'}"
    if abs(delta) < 0.05:
        title = "Running distance held steady"
    lines = [("Runs", f"{previous['runs']} → {recent['runs']}")]
    for name, field, suffix, digits in [
        ("Daily steps", "steps", "", 0),
        ("Resting HR", "resting_hr", " bpm", 1),
        ("Stress", "avg_stress", " pts", 1),
    ]:
        a, b = previous[field], recent[field]
        if min(a["n"], b["n"]) < n / 2:
            text = "Limited data"
        else:
            diff = b["mean"] - a["mean"]
            text = f"{diff:+,.{digits}f}{suffix}" if diff else "No change"
        lines.append((name, text))
    rows = "".join(f'<div class="entry"><span>{k}</span><strong>{v}</strong></div>' for k, v in lines)
    count = recent["sleep_hours"]["n"]
    note = f"Sleep was recorded on {count} of {n} nights. " + (
        "Too few nights for a reliable comparison." if count < n / 2 else "Averages use recorded days only."
    )
    st.html(f"""<div class="comparison">
      <div class="label">Last {n} complete days</div>
      <div class="highlight">{title}</div>
      <div class="hint">{prior:,.1f} → {current:,.1f} {unit} &nbsp;·&nbsp; {interval(previous)} vs {interval(recent)}</div>
      <div class="details">{rows}</div><div class="caveat">{note}</div></div>""")


def _key_form(account, *, replace=False):
    attempt = st.session_state.get("key_attempt", 0)
    with st.form(f"key-{attempt}-{replace}", clear_on_submit=True, enter_to_submit=False):
        value = st.text_input(
            "New OpenAI API key" if replace else "OpenAI API key",
            type="password",
            autocomplete="off",
            placeholder="Paste your API key",
            key=f"save-key-{attempt}",
        )
        st.caption(
            "The app and Chrome share this key through macOS Keychain. "
            "Saving sends nothing to OpenAI. [Manage API keys](https://platform.openai.com/api-keys)"
        )
        save = st.form_submit_button(
            "Replace saved key" if replace else "Save to Keychain",
            type="primary",
            icon=":material/lock:",
            width="stretch",
        )
    remove = False
    if replace:
        with st.popover("Remove saved key", icon=":material/delete_outline:"):
            st.write("Remove the dashboard’s key from this Mac? This keeps the key active at OpenAI.")
            remove = st.button("Confirm removal", width="stretch")
    if save or remove:
        st.session_state.pop(f"save-key-{attempt}", None)
        if accounts.current() != account:
            st.rerun()
        st.session_state["key_attempt"] = attempt + 1
        st.session_state.pop("astra_problem", None)
        try:
            if remove:
                keychain.remove(account.keychain_account)
                message = "Key removed from this Mac."
            else:
                keychain.save(account.keychain_account, value, replace=replace)
                message = "Key updated in Keychain." if replace else "Key saved in Keychain."
            st.session_state["key_notice"] = message
        except keychain.KeychainError as exc:
            st.session_state["astra_problem"] = str(exc)
        st.rerun()


def _astra_controls(payload, fingerprint, account):
    if message := st.session_state.pop("key_notice", None):
        st.toast(message, icon=":material/check_circle:")
    try:
        stored = keychain.exists(account.keychain_account) if keychain.SUPPORTED else False
    except keychain.KeychainError as exc:
        st.warning(str(exc))
        stored = False
    else:
        if not stored and keychain.SUPPORTED:
            mode = st.segmented_control(
                "API key",
                ["Save on this Mac", "Use once"],
                default="Save on this Mac",
                required=True,
                label_visibility="collapsed",
                width="stretch",
            )
            if mode == "Save on this Mac":
                _key_form(account)
                return

    attempt = st.session_state.get("astra_attempt", 0)
    with st.form(f"report-{attempt}-{fingerprint}-{stored}", clear_on_submit=True, enter_to_submit=False):
        if stored:
            st.badge("API key saved in macOS Keychain", icon=":material/lock:", color="green")
        else:
            credential = st.text_input(
                "OpenAI API key",
                type="password",
                autocomplete="off",
                placeholder="For this request only",
                key=f"once-key-{attempt}",
            )
            st.caption(
                "The key clears after submission. [Manage API keys](https://platform.openai.com/api-keys)"
            )
        question = st.text_area(
            "What would you like to understand?",
            max_chars=500,
            height=94,
            placeholder="How did my training change as I added mileage? What does my recovery data show?",
        )
        submitted = st.form_submit_button(
            "Send to OpenAI and generate insights", type="primary", width="stretch"
        )
    if submitted:
        st.session_state.pop(f"once-key-{attempt}", None)
        if accounts.current() != account:
            st.rerun()
        st.session_state["astra_attempt"] = attempt + 1
        st.session_state.pop("astra_problem", None)
        try:
            with st.spinner("Astra is reviewing your selected dates…"):
                response = insights.request_report(
                    payload, question, keychain.read(account.keychain_account) if stored else credential
                )
            st.session_state["astra_report"] = (fingerprint, datetime.now(), response)
        except (insights.AnalysisError, keychain.KeychainError) as exc:
            st.session_state["astra_problem"] = str(exc)
        st.rerun()
    if stored:
        with st.expander("Manage saved key"):
            _key_form(account, replace=True)


def astra(daily, activities, snapshots, start, end, unit, periods, account):
    payload = insights.build_payload(daily, activities, snapshots, start, end, unit, periods)
    fingerprint = sha256(payload.encode()).hexdigest()
    st.html("""<div class="astra-title">Astra insights</div>
        <div class="astra-about">Ask GPT-6.3 Astra to connect your training, movement, heart rate,
        stress, Body Battery and sleep. It can also use available body measurements,
        Garmin estimates and personal records.</div>""")
    report_slot = st.container()
    left, right = st.columns([1.05, 1])
    with right, st.container(key="astra-preview"):
        st.html('<div class="section-title">What you share</div>')
        st.write(f"**{start:%b %d, %Y} – {end:%b %d, %Y}** · {len(activities)} activities")
        st.caption(
            "The report uses numeric summaries, coverage counts, two recent periods and monthly trends. "
            "Names, routes, GPS coordinates, raw files and device IDs stay out of the summary."
        )
        with st.expander("Preview the exact metrics"):
            st.json(json.loads(payload), expanded=1)
        st.caption(
            "Only generating insights sends this summary and your question to OpenAI. "
            "API usage is billed separately. Response storage is off. "
            "Standard abuse-monitoring logs may retain content for up to 30 days. "
            "[Data controls](https://developers.openai.com/api/docs/guides/your-data)"
        )
    with left:
        _astra_controls(payload, fingerprint, account)
        if issue := st.session_state.get("astra_problem"):
            st.error(issue)

    saved = st.session_state.get("astra_report")
    if saved and saved[0] == fingerprint:
        _, generated, output = saved
        with report_slot, st.container(key="astra-result"):
            st.caption(f"GPT-6.3 Astra · {generated:%b %d, %Y · %I:%M %p} · This session only")
            parts = [f'<div class="lead">{escape(output["headline"])}</div>']
            for item in output["findings"]:
                parts.append(f"<h4>{escape(item['title'])}</h4>{escape(item['evidence'])}")
            parts += [
                f"<h4>What to try</h4>{escape(output['next_step'])}",
                f"<h4>Data limits</h4>{escape(output['coverage'])}",
            ]
            st.html('<div class="voice">' + "".join(parts) + "</div>")
            st.caption("Check the figures against the charts. This report is for fitness tracking only.")
    elif saved:
        report_slot.caption(
            "The previous report used different data or settings. Generate a new report for this view."
        )
