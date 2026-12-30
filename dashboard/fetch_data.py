"""Fetch up to a year of activity and daily Garmin metrics for the signed-in profile."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from filelock import Timeout
from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectConsentRequiredError,
    GarminConnectNotFoundError,
    GarminConnectTooManyRequestsError,
)

from dashboard import accounts


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def safe_call(fn: Callable[..., Any], *args: Any, retries: int = 3, missing=None) -> Any:
    """Retry transient errors. Never turn an expired login into missing data."""
    for attempt in range(retries):
        try:
            return fn(*args)
        except (
            GarminConnectAuthenticationError,
            GarminConnectTooManyRequestsError,
            GarminConnectConsentRequiredError,
        ):
            raise
        except GarminConnectNotFoundError:
            return missing
        except GarminConnectConnectionError as exc:
            wait = (5 if "429" in str(exc) else 1) * (attempt + 1)
        if attempt + 1 < retries:
            log(f"  Retrying {fn.__name__} in {wait}s ...")
            time.sleep(wait)
    log(f"  No response from {fn.__name__}.")
    return None


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def write_text(path: Path, text: str) -> None:
    """Publish a complete file so a dashboard reload never sees a partial JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        tmp.write(text)
    Path(tmp.name).replace(path)


def write_json(path: Path, obj: Any) -> None:
    write_text(path, json.dumps(obj, default=str))


def read_cache(path: Path) -> dict[str, Any]:
    try:
        obj = json.loads(path.read_text())
        return obj if isinstance(obj, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


# --------------------------------------------------------------------------- #
# Per-day cache (user_summary + sleep)
# --------------------------------------------------------------------------- #
def fetch_day(
    api: Garmin, d: str, raw: Path, force: bool = False, expected_steps: int | None = None
) -> dict[str, Any]:
    """Refresh incomplete days, including partial days left by a gap in syncs."""
    cache = raw / f"{d}.json"
    old = read_cache(cache)
    summary = old.get("summary") or {}
    if (
        not force
        and old.get("date") == d
        and summary
        and old.get("sleep") is not None
        and (expected_steps is None or expected_steps == summary.get("totalSteps"))
    ):
        return old

    summary = safe_call(api.get_user_summary, d, missing={"calendarDate": d})
    if not summary or summary.get("calendarDate", d) != d:
        raise GarminConnectConnectionError(f"Daily summary unavailable for {d}")
    sleep = safe_call(api.get_sleep_data, d, missing={})
    if sleep is None:
        sleep = old.get("sleep")
    bundle = {"date": d, "summary": summary, "sleep": sleep}
    write_json(cache, bundle)
    time.sleep(0.2)
    return bundle


# --------------------------------------------------------------------------- #
# Flatteners
# --------------------------------------------------------------------------- #
def flatten_daily(bundle: dict[str, Any]) -> dict[str, Any]:
    s = bundle.get("summary") or {}
    sleep = bundle.get("sleep") or {}
    dto = (sleep.get("dailySleepDTO") or {}) if isinstance(sleep, dict) else {}
    scores = dto.get("sleepScores") or {}

    def g(d: dict, *keys, default=None):
        for k in keys:
            if isinstance(d, dict) and d.get(k) is not None:
                return d.get(k)
        return default

    dist_m = g(s, "totalDistanceMeters", default=0) or 0
    sleep_secs = dto.get("sleepTimeSeconds")
    overall = scores.get("overall") or {}
    stress = s.get("averageStressLevel")

    return {
        "date": bundle.get("date"),
        # activity / steps
        "steps": s.get("totalSteps"),
        "step_goal": s.get("dailyStepGoal"),
        "distance_km": round(dist_m / 1000, 2) if dist_m else None,
        "total_calories": s.get("totalKilocalories"),
        "active_calories": s.get("activeKilocalories"),
        "floors_ascended": s.get("floorsAscended"),
        "floors_goal": s.get("userFloorsAscendedGoal"),
        "moderate_intensity_min": s.get("moderateIntensityMinutes"),
        "vigorous_intensity_min": s.get("vigorousIntensityMinutes"),
        "intensity_min_goal": s.get("intensityMinutesGoal"),
        "highly_active_sec": s.get("highlyActiveSeconds"),
        "active_sec": s.get("activeSeconds"),
        "sedentary_sec": s.get("sedentarySeconds"),
        # heart / vitals
        "resting_hr": s.get("restingHeartRate"),
        "rhr_7day_avg": s.get("lastSevenDaysAvgRestingHeartRate"),
        "min_hr": s.get("minHeartRate"),
        "max_hr": s.get("maxHeartRate"),
        # stress
        "avg_stress": stress if stress is not None and stress >= 0 else None,
        "max_stress": s.get("maxStressLevel"),
        "stress_qualifier": s.get("stressQualifier"),
        # body battery
        "bb_high": s.get("bodyBatteryHighestValue"),
        "bb_low": s.get("bodyBatteryLowestValue"),
        "bb_charged": s.get("bodyBatteryChargedValue"),
        "bb_drained": s.get("bodyBatteryDrainedValue"),
        # respiration / spo2
        "avg_waking_respiration": s.get("avgWakingRespirationValue"),
        "avg_spo2": s.get("averageSpo2"),
        "lowest_spo2": s.get("lowestSpo2"),
        # sleep
        "sleep_hours": round(sleep_secs / 3600, 2) if sleep_secs else None,
        "deep_sleep_hours": _h(dto.get("deepSleepSeconds")),
        "light_sleep_hours": _h(dto.get("lightSleepSeconds")),
        "rem_sleep_hours": _h(dto.get("remSleepSeconds")),
        "awake_hours": _h(dto.get("awakeSleepSeconds")),
        "sleep_score": overall.get("value") if isinstance(overall, dict) else None,
    }


def _h(secs) -> float | None:
    return round(secs / 3600, 2) if secs is not None else None


def flatten_activity(a: dict[str, Any]) -> dict[str, Any]:
    at = a.get("activityType") or {}
    speed = a.get("averageSpeed")  # m/s
    pace_min_km = (1000 / speed / 60) if speed else None
    dist_m = a.get("distance") or 0
    dur = a.get("duration") or 0
    return {
        "name": a.get("activityName"),
        "type": at.get("typeKey"),
        "start_local": a.get("startTimeLocal"),
        "date": (a.get("startTimeLocal") or " ").split(" ")[0],
        "distance_km": round(dist_m / 1000, 3) if dist_m else None,
        "duration_min": round(dur / 60, 2) if dur else None,
        "pace_min_km": round(pace_min_km, 3) if pace_min_km else None,
        "avg_speed_kmh": round(speed * 3.6, 2) if speed else None,
        "avg_hr": a.get("averageHR"),
        "max_hr": a.get("maxHR"),
        "calories": a.get("calories"),
        "elevation_gain": a.get("elevationGain"),
        "avg_cadence": a.get("averageRunningCadenceInStepsPerMinute"),
        "avg_power": a.get("avgPower"),
        "avg_stride_length_cm": a.get("avgStrideLength"),
        "avg_ground_contact_ms": a.get("avgGroundContactTime"),
        "avg_vertical_oscillation": a.get("avgVerticalOscillation"),
        "vo2max": a.get("vO2MaxValue"),
        "aerobic_te": a.get("aerobicTrainingEffect"),
        "anaerobic_te": a.get("anaerobicTrainingEffect"),
        "training_load": a.get("activityTrainingLoad"),
        "training_effect_label": a.get("trainingEffectLabel"),
        "steps": a.get("steps"),
        "moderate_intensity_min": a.get("moderateIntensityMinutes"),
        "vigorous_intensity_min": a.get("vigorousIntensityMinutes"),
        "hr_zone_1": a.get("hrTimeInZone_1"),
        "hr_zone_2": a.get("hrTimeInZone_2"),
        "hr_zone_3": a.get("hrTimeInZone_3"),
        "hr_zone_4": a.get("hrTimeInZone_4"),
        "hr_zone_5": a.get("hrTimeInZone_5"),
    }


PR_LABELS = {
    1: ("1 km", "time"),
    2: ("1 mile", "time"),
    3: ("5 km", "time"),
    4: ("10 km", "time"),
    5: ("Half marathon", "time"),
    6: ("Marathon", "time"),
    7: ("Longest run", "distance"),
    8: ("Longest ride", "distance"),
    12: ("Most steps (day)", "count"),
    13: ("Most steps (week)", "count"),
    14: ("Most steps (month)", "count"),
    15: ("Longest step goal streak", "days"),
    16: ("Current step goal streak", "days"),
    17: ("Longest swim", "distance"),
}


def flatten_prs(prs: list[dict]) -> list[dict]:
    out = []
    for pr in prs or []:
        tid = pr.get("typeId")
        label, kind = PR_LABELS.get(tid, (f"PR type {tid}", "raw"))
        out.append(
            {
                "type_id": tid,
                "label": label,
                "kind": kind,
                "value": pr.get("value"),
                "activity_type": pr.get("activityType"),
                "date": (pr.get("prStartTimeGmtFormatted") or pr.get("actStartDateTimeInGMTFormatted") or "")[
                    :10
                ],
            }
        )
    return out


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def sync(
    api: Garmin,
    today: date,
    days: int,
    history_days: int,
    refresh_today: bool,
    *,
    folder: Path,
    progress=None,
) -> None:
    # Both Garmin endpoints and the local date iterator include the end date.
    detail_start = today - timedelta(days=days - 1)
    start = (today - timedelta(days=history_days - 1)).isoformat()
    end = today.isoformat()
    snapshot = folder / "dashboard.json"
    last_sync = read_cache(snapshot).get("profile", {}).get("fetched_at", "")[:10]
    steps = safe_call(api.get_daily_steps, start, end)
    acts = safe_call(api.get_activities_by_date, start, end)
    if not isinstance(steps, list) or not isinstance(acts, list):
        raise GarminConnectConnectionError("Incomplete activity or step history")
    step_counts = {s["calendarDate"]: s.get("totalSteps") for s in steps}
    log(f"Received {len(steps)} step summaries and {len(acts)} activities.")

    daily_rows = []
    missing_sleep = 0
    for i, d in enumerate(daterange(detail_start, today), 1):
        ds = d.isoformat()
        force = refresh_today and (d >= today - timedelta(days=2) or ds == last_sync)
        bundle = fetch_day(api, ds, folder / "raw", force=force, expected_steps=step_counts.get(ds))
        daily_rows.append(flatten_daily(bundle))
        if bundle.get("sleep") is None:
            missing_sleep += 1
        if progress and (i == 1 or i % 5 == 0 or i == days):
            progress(i, days)
        if i % 20 == 0 or i == days:
            log(f"  daily vitals {i}/{days}")

    snapshots = {
        "training_status": safe_call(api.get_training_status, end),
        "race_predictions": safe_call(api.get_race_predictions),
        "personal_records": safe_call(api.get_personal_record),
        "body_composition": safe_call(api.get_body_composition, start, end),
    }
    records = snapshots["personal_records"]
    if records is not None:
        snapshots["personal_records"] = flatten_prs(records if isinstance(records, list) else [records])
    # One atomic publication keeps the last complete view intact if a sync fails.
    # Daily responses are saved incrementally so interrupted first syncs can resume.
    write_json(
        snapshot,
        {
            "daily": daily_rows,
            "activities": [flatten_activity(a) for a in acts],
            "profile": {
                "unit_system": api.get_unit_system(),
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
                "missing_sleep_responses": missing_sleep,
                "unavailable": [k for k, v in snapshots.items() if v is None],
            },
            **snapshots,
        },
    )
    log(f"Synced {days} days through {end}.")


def refresh(profile: accounts.Profile, progress=None) -> None:
    """Serialize manual and scheduled syncs. Never mix different users' days."""
    try:
        with accounts.lock():
            if accounts.current() != profile:
                raise accounts.AccountError("Your signed-in account changed. Reload this page.")
            api = Garmin()
            api.login(str(profile.session))
            if accounts.identity(api) != profile.identity:
                raise accounts.AccountError("Garmin returned another account. Sign out and reconnect.")
            sync(api, date.today(), 365, 365, True, folder=profile.data, progress=progress)
    except accounts.AccountError:
        raise
    except Timeout:
        raise accounts.AccountError("A sync is already running. Reload when it finishes.") from None
    except GarminConnectConsentRequiredError:
        raise accounts.AccountError(
            "Review your data permissions in Garmin Connect, then sync again."
        ) from None
    except GarminConnectAuthenticationError:
        raise accounts.AccountError("Your Garmin session expired. Sign out and reconnect.") from None
    except GarminConnectTooManyRequestsError:
        raise accounts.AccountError("Garmin limited this sync. Wait and select Sync to resume.") from None
    except OSError:
        raise accounts.AccountError("Cannot save Garmin data. Check local permissions and space.") from None
    except Exception:
        raise accounts.AccountError(
            "Garmin could not finish the sync. Select Sync to resume later."
        ) from None


def main() -> int:
    profile = accounts.current()
    if profile is None:
        log("No Garmin account is connected.")
        return 0
    try:
        refresh(profile)
    except accounts.AccountError as error:
        log(str(error))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
