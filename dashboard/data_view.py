"""Convert a single account snapshot into typed chart data."""

from pathlib import Path

import pandas as pd
import streamlit as st

from dashboard import fetch_data

KM_PER_MI = 1.609344


@st.cache_data(show_spinner=False, max_entries=4)
def load_all(snapshot: Path, version: int) -> dict:
    # Both path and version must participate in the Streamlit cache key.
    raw = fetch_data.read_cache(snapshot)
    daily = pd.DataFrame(raw.get("daily", []), columns=list(fetch_data.flatten_daily({})))
    daily["date"] = pd.to_datetime(daily["date"], errors="coerce")
    daily = daily.dropna(subset=["date"]).sort_values("date")
    for col in daily.columns.difference(["date", "stress_qualifier"]):
        daily[col] = pd.to_numeric(daily[col], errors="coerce")
    daily["avg_stress"] = daily["avg_stress"].where(daily["avg_stress"] >= 0)

    acts = pd.DataFrame(raw.get("activities", []), columns=list(fetch_data.flatten_activity({})))
    acts["date"] = pd.to_datetime(acts["date"], errors="coerce")
    acts["start_local"] = pd.to_datetime(acts["start_local"], errors="coerce")
    acts = acts.dropna(subset=["date"]).sort_values("start_local")
    for col in acts.columns.difference(["date", "start_local", "type", "name", "training_effect_label"]):
        acts[col] = pd.to_numeric(acts[col], errors="coerce")
    acts["distance_mi"] = acts["distance_km"] / KM_PER_MI
    acts["pace_min_mi"] = acts["pace_min_km"] * KM_PER_MI
    return {
        "daily": daily,
        "acts": acts,
        "profile": raw.get("profile") or {},
        "race": raw.get("race_predictions") or {},
        "prs": raw.get("personal_records") or [],
        "body": raw.get("body_composition") or {},
        "training": raw.get("training_status") or {},
    }
