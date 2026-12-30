"""Offline checks using a temporary cache and a simulated Garmin client."""

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard import accounts, keychain
from dashboard import fetch_data as fetch
from dashboard.data_view import load_all


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "ROOT", tmp_path)
    monkeypatch.setattr(type(st.context), "ip_address", property(lambda self: None))
    monkeypatch.setattr(keychain, "SUPPORTED", True)
    monkeypatch.setattr(keychain, "exists", lambda account: False)
    monkeypatch.setattr(fetch, "time", Mock())


@pytest.fixture
def cache():
    profile = accounts.Profile("a" * 64, "b" * 32)
    accounts._activate(profile)
    return profile.data


@pytest.fixture
def api():
    client = Mock(spec=fetch.Garmin)
    client.get_unit_system.return_value = "statute_us"
    client.get_full_name.return_value = "Test"
    client.get_activities_by_date.return_value = []
    client.get_daily_steps.return_value = [{"calendarDate": date.today().isoformat()}]
    client.get_user_summary.side_effect = lambda d: {
        "calendarDate": d,
        "totalSteps": 4500,
        "averageStressLevel": -2,
    }
    client.get_sleep_data.return_value = {}
    for name in ("training_status", "race_predictions", "personal_record", "body_composition"):
        getattr(client, f"get_{name}").return_value = None
    return client


def test_past_year_and_incremental_refresh(cache, api):
    today = date.today()
    start = (today - timedelta(days=364)).isoformat()
    fetch.sync(api, today, 365, 365, True, folder=cache)
    api.get_activities_by_date.assert_called_once_with(start, today.isoformat())
    days = pd.DataFrame(fetch.read_cache(cache / "dashboard.json")["daily"])
    assert len(days) == days.date.nunique() == 365
    assert days.date.iloc[0] == start and days.date.iloc[-1] == today.isoformat()
    assert days.avg_stress.isna().all()
    assert "type" in load_all(cache / "dashboard.json", 1)["acts"]

    # Old partial step counts and missing responses must be repaired as well.
    api.get_user_summary.reset_mock()
    api.get_daily_steps.return_value = [{"calendarDate": start, "totalSteps": 6000}]
    other = (today - timedelta(days=45)).isoformat()
    fetch.write_json(cache / "raw" / f"{other}.json", {"date": other, "summary": None})
    fetch.sync(api, today, 365, 365, True, folder=cache)
    assert [c.args[0] for c in api.get_user_summary.call_args_list] == [
        start,
        other,
        *days.date.iloc[-3:],
    ]


def test_failure_preserves_successful_cache(cache, api):
    fetch.sync(api, date.today(), 2, 2, True, folder=cache)
    previous = {p: p.read_bytes() for p in cache.rglob("*") if p.is_file()}
    api.get_user_summary.side_effect = fetch.GarminConnectAuthenticationError()
    with pytest.raises(fetch.GarminConnectAuthenticationError):
        fetch.sync(api, date.today(), 2, 2, True, folder=cache)
    api.get_activities_by_date.return_value = None
    with pytest.raises(fetch.GarminConnectConnectionError):
        fetch.sync(api, date.today(), 2, 2, True, folder=cache)
    assert all(path.read_bytes() == data for path, data in previous.items())


def test_dashboard_windows_and_missing_measurements(cache, api):
    today = date.today()
    api.get_activities_by_date.return_value = [
        {
            "activityType": {"typeKey": "running"},
            "distance": 5000,
            "startTimeLocal": f"{today - timedelta(days=30)} 08:00:00",
        }
    ]
    fetch.sync(api, today, 365, 365, True, folder=cache)
    data = fetch.read_cache(cache / "dashboard.json")
    data["daily"][-1]["steps"] = None
    fetch.write_json(cache / "dashboard.json", data)
    app_path = Path(__file__).with_name("app.py")
    app = AppTest.from_file(str(app_path), default_timeout=15).run()
    assert not app.exception and not app.error
    assert app.selectbox[0].value == 365
    assert app.dataframe[0].value["Runs"].sum() == 1
    cards = next(item.proto.body for item in app.get("html") if 'class="tile-grid"' in item.proto.body)
    assert "3.1<span" in cards and "4,500" in cards
    app.get("button_group")[0].set_value("km")
    app.selectbox[0].set_value(30).run()
    assert not app.exception and not app.error
    assert "Run km" in app.dataframe[0].value.columns
    assert app.dataframe[0].value["Step days"].sum() == 29
    assert app.dataframe[0].value["Runs"].sum() == 0
    assert not any(t.label == "Sleep" for t in app.tabs)


def test_metrics_preview_filters_identifiers_and_excludes_today(cache, api):
    import json

    from dashboard import insights

    today = pd.Timestamp(date.today())
    api.get_activities_by_date.return_value = [
        {
            "activityType": {"typeKey": "running"},
            "activityName": "private route name",
            "startTimeLocal": f"{today.date()} 09:15:00",
            "activityId": 1234567890,
            "distance": 2000,
            "duration": 780,
            "averageHR": 141,
            "hrTimeInZone_1": 30,
            "hrTimeInZone_2": 270,
            "hrTimeInZone_3": 200,
            "hrTimeInZone_4": 100,
            "hrTimeInZone_5": 0,
        }
    ]
    fetch.sync(api, today.date(), 60, 60, True, folder=cache)
    view = load_all(cache / "dashboard.json", 1)
    daily, activities = view["daily"], view["acts"]
    periods = insights.comparison(daily, activities, today, 60)
    assert [s["days"] for s in periods] == [28, 28]
    assert periods[1]["end"] == (today - timedelta(days=1)).date().isoformat()
    assert periods[1]["runs"] == 0
    assert periods[1]["sleep_hours"] == {"n": 0, "mean": None}
    snapshots = {
        "profile": {"full_name": "private user"},
        "race": {"userId": 1234567890, "time5K": 1500},
        "prs": [
            {"type_id": 5, "value": 7800, "label": "private label"},
            {"type_id": 16, "value": 4},
            {"type_id": 777, "value": 1234567890},
        ],
        "training": {"deviceId": "private tracker"},
    }
    payload = insights.build_payload(daily, activities, snapshots, daily.date.min(), today, "mi", periods)
    assert not any(x in payload for x in ["private", "1234567890", "userId", "deviceId", "activity_id"])
    summary = json.loads(payload)
    assert summary["selected_period"]["runs"] == 1
    assert summary["selected_period"]["overall_running_pace_min_per_km"] == 6.5
    assert summary["selected_period"]["running_percent_of_zone_time_in_zones_1_and_2"] == 50
    assert summary["recent_complete_period"]["running_minutes_with_zone_data"] is None
    assert summary["all_time_prs"] == {"Half marathon (seconds)": 7800, "Current step goal streak (days)": 4}
    assert summary["race_prediction_seconds"] == {"time5K": 1500}
    assert sum(m["days"] for m in summary["months"]) == 60


def test_astra_transport_and_error_redaction():
    import json

    import httpx2 as http

    from dashboard import insights

    seen = []
    report = {
        "headline": "Demo",
        "findings": [{"title": "Trend", "evidence": "Sample"}],
        "next_step": "Compare",
        "coverage": "Limited",
    }

    def respond(request):
        assert str(request.url) == "https://api.openai.com/v1/responses"
        body = json.loads(request.content)
        seen.append(body)
        if len(seen) == 2:
            return http.Response(401, json={"error": {"message": "sensitive error details"}})
        return http.Response(
            200,
            json={
                "object": "response",
                "id": "sample",
                "created_at": 0,
                "status": "completed",
                "model": insights.MODEL,
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "id": "demo",
                        "content": [{"type": "output_text", "text": json.dumps(report), "annotations": []}],
                    }
                ],
            },
        )

    def send():
        return insights.request_report(
            '{"runs": 3}', "Compare runs", "simulation", transport=http.MockTransport(respond)
        )

    assert send() == report
    assert seen[0]["model"] == "gpt-6.3-astra" and seen[0]["store"] is False
    assert json.loads(seen[0]["input"])["metrics"] == {"runs": 3}
    assert "simulation" not in str(seen[0])
    with pytest.raises(insights.AnalysisError, match="not accepted") as exc:
        send()
    assert "sensitive" not in str(exc.value)
    assert len(seen) == 2


def test_astra_only_sends_on_submit_and_clears_input(cache, api, monkeypatch):
    from dashboard import insights, keychain

    monkeypatch.setattr(keychain, "exists", lambda account: False)
    save = Mock()
    monkeypatch.setattr(keychain, "save", save)
    monkeypatch.setattr(keychain, "read", Mock(side_effect=AssertionError("unexpected read")))
    fetch.sync(api, date.today(), 30, 30, True, folder=cache)
    report = Mock(
        return_value={
            "headline": "Sample result",
            "findings": [],
            "next_step": "Continue",
            "coverage": "Sparse",
        }
    )
    monkeypatch.setattr(insights, "request_report", report)
    test_path = Path(__file__).with_name("app.py")
    app = AppTest.from_file(str(test_path), default_timeout=15).run()
    # AppTest currently exposes tabs as blocks. Supply the selected value for each run.
    nav = app.tabs[-1].label
    app.session_state["navigation"] = nav
    app.run()
    report.assert_not_called()
    app.get("button_group")[1].set_value("Use once")
    app.session_state["navigation"] = nav
    app.run()
    assert app.text_input[0].proto.type == 1
    app.text_input[0].set_value("simulation")
    app.session_state["navigation"] = nav
    next(b for b in app.button if b.label.startswith("Send to OpenAI")).click().run()
    assert "simulation" not in str(app.session_state)
    assert not app.exception and not app.text_input[0].value
    assert any("Sample result" in el.proto.body for el in app.get("html"))
    app.session_state["navigation"] = nav
    app.run()
    report.assert_called_once()
    save.assert_not_called()


def test_keychain_shared_across_sessions_and_manual_report(cache, api, monkeypatch):
    from dashboard import insights, keychain

    fetch.sync(api, date.today(), 30, 30, True, folder=cache)
    test_path = Path(__file__).with_name("app.py")
    contents = {}

    def save(account, value, *, replace=False):
        assert replace == bool(contents)
        contents["marker"] = value

    read = Mock(side_effect=lambda account: contents["marker"])
    report = Mock(
        return_value={"headline": "Example", "findings": [], "next_step": "Example", "coverage": "Example"}
    )
    monkeypatch.setattr(insights, "request_report", report)
    monkeypatch.setattr(keychain, "exists", lambda account: bool(contents))
    monkeypatch.setattr(keychain, "save", save)
    monkeypatch.setattr(keychain, "read", read)
    monkeypatch.setattr(keychain, "remove", lambda account: contents.clear())

    def navigate(app, button=None):
        app.session_state["navigation"] = app.tabs[-1].label
        if button:
            next(b for b in app.button if b.label == button).click()
        app.run()
        assert not app.exception
        return app

    def launch():
        return navigate(AppTest.from_file(str(test_path), default_timeout=15).run())

    app = launch()
    app.text_input[0].set_value("example-A")
    navigate(app, "Save to Keychain")
    assert "example-A" not in str(app.session_state)
    assert contents == {"marker": "example-A"}
    assert all(not t.value for t in app.text_input)
    app = launch()
    assert app.text_input[0].label == "New OpenAI API key"
    assert not app.text_input[0].value
    read.assert_not_called()
    report.assert_not_called()
    send = "Send to OpenAI and generate insights"
    navigate(app, send)
    read.assert_called_once()
    report.assert_called_once()
    assert report.call_args.args[-1] == "example-A"
    app.text_input[0].set_value("example-B")
    navigate(app, "Replace saved key")
    assert contents == {"marker": "example-B"}
    report.assert_called_once()
    app = launch()
    navigate(app, send)
    assert report.call_args.args[-1] == "example-B"
    assert report.call_count == read.call_count == 2
    navigate(app, "Confirm removal")
    assert not contents
    assert any(b.label == "Save to Keychain" for b in launch().button)
    assert report.call_count == read.call_count == 2


def test_keychain_failure_does_not_send_or_save_elsewhere(cache, api, monkeypatch):
    from dashboard import insights, keychain

    fetch.sync(api, date.today(), 30, 30, True, folder=cache)
    report = Mock()
    monkeypatch.setattr(insights, "request_report", report)
    monkeypatch.setattr(keychain, "exists", lambda account: True)
    monkeypatch.setattr(keychain, "read", Mock(side_effect=keychain.KeychainError("Keychain locked")))
    monkeypatch.setattr(keychain, "save", Mock(side_effect=keychain.KeychainError("Update denied")))
    test_path = Path(__file__).with_name("app.py")
    app = AppTest.from_file(str(test_path), default_timeout=15).run()
    nav = app.tabs[-1].label
    app.session_state["navigation"] = nav
    app.run()
    app.session_state["navigation"] = nav
    next(b for b in app.button if b.label.startswith("Send to OpenAI")).click().run()
    assert app.error[0].value == "Keychain locked"
    app.text_input[0].set_value("example-C")
    app.session_state["navigation"] = nav
    next(b for b in app.button if b.label == "Replace saved key").click().run()
    assert app.error[0].value == "Update denied"
    assert not app.text_input[0].value
    assert not app.exception
    report.assert_not_called()


def test_first_run_mfa_bookmark_and_sign_out(api, monkeypatch):
    """No real credentials or network calls. Verify a fresh session sees only its own data."""
    from dashboard import signin

    api.profile_id = 314
    api.client = Mock()
    api.login.return_value = ("needs_mfa", {"challenge": "simulated"})
    api.resume_login.return_value = (None, None)
    monkeypatch.setattr(accounts, "Garmin", Mock(return_value=api))
    monkeypatch.setattr(fetch, "Garmin", Mock(return_value=api))
    path = str(Path(signin.__file__).with_name("app.py"))
    app = AppTest.from_file(path, default_timeout=15).run()
    assert [v.label for v in app.text_input] == ["Email", "Password"]
    assert not app.tabs and not app.dataframe
    app.text_input[0].set_value("test@example.invalid")
    app.text_input[1].set_value("placeholder")
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.text_input[0].label == "Verification code"
    assert accounts.current() is None
    api.client.dump.assert_not_called()
    assert "placeholder" not in str(app.session_state)
    app.text_input[0].set_value("sample")
    app.button[0].click().run()
    assert not app.exception and not app.error
    api.resume_login.assert_called_once_with({"challenge": "simulated"}, "sample")
    api.client.dump.assert_called_once_with(str(accounts.current().session))
    assert app.dataframe[0].value["Step days"].sum() == 365
    assert "challenge" not in app.session_state
    # Two independent browser pages, both opened after the login redirects.
    existing_tab = AppTest.from_file(path, default_timeout=15).run()
    new_tab = AppTest.from_file(path, default_timeout=15).run()
    assert new_tab.dataframe[0].value["Step days"].sum() == 365
    next(b for b in new_tab.button if b.label == "Sign out").click().run()
    assert not new_tab.exception and accounts.current() is None
    assert new_tab.text_input[0].label == "Email"
    api.logout.assert_called_once()
    existing_tab.run()
    assert not existing_tab.tabs and not existing_tab.dataframe


def test_login_without_mfa_and_independent_profiles(api, monkeypatch):
    api.login.return_value = (None, None)
    api.client = Mock()
    api.profile_id = 42
    monkeypatch.setattr(accounts, "Garmin", Mock(return_value=api))
    monkeypatch.setattr(fetch, "Garmin", Mock(return_value=api))
    assert accounts.sign_in("one@example.invalid", "placeholder") is None
    first = accounts.current()
    fetch.sync(api, date.today(), 3, 3, True, folder=first.data)
    view = load_all(first.data / "dashboard.json", 1)
    assert len(view["daily"]) == 3
    accounts.sign_out(first)
    api.profile_id = 43
    accounts.sign_in("two@example.invalid", "placeholder")
    second = accounts.current()
    assert first.keychain_account != second.keychain_account
    assert first.session != second.session
    assert load_all(second.data / "dashboard.json", 1)["daily"].empty
    with pytest.raises(accounts.AccountError, match="changed"):
        fetch.refresh(first)
    api.profile_id = 42
    with pytest.raises(accounts.AccountError, match="another account"):
        fetch.refresh(second)
    assert not second.data.exists()
    with accounts.lock(), pytest.raises(accounts.AccountError, match="already running"):
        fetch.refresh(second)
    with pytest.raises(accounts.AccountError, match="changed"):
        accounts.sign_out(first)
    assert accounts.current() == second


def test_bad_credentials_are_not_echoed(api, monkeypatch):
    api.login.side_effect = fetch.GarminConnectAuthenticationError("simulated underlying details")
    monkeypatch.setattr(accounts, "Garmin", Mock(return_value=api))
    with pytest.raises(accounts.AccountError) as error:
        accounts.sign_in("test@example.invalid", "placeholder")
    assert "simulated" not in str(error.value)
    assert accounts.current() is None


def test_thin_activity_history_all_tabs(cache, api, monkeypatch):
    monkeypatch.setattr(keychain, "SUPPORTED", False)
    api.get_daily_steps.return_value = []
    api.get_user_summary.side_effect = lambda d: {"calendarDate": d}
    fetch.sync(api, date.today(), 365, 365, True, folder=cache)
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=15).run()
    assert not app.exception and not app.error
    for label in [t.label for t in app.tabs]:
        app.session_state["navigation"] = label
        app.run()
        assert not app.exception and not app.error
    assert app.text_input[0].label == "OpenAI API key"


def test_days_without_a_watch_are_missing_not_zero(cache, api):
    api.get_user_summary.side_effect = fetch.GarminConnectNotFoundError("missing")
    api.get_sleep_data.side_effect = fetch.GarminConnectNotFoundError("missing")
    fetch.sync(api, date.today(), 2, 2, True, folder=cache)
    view = load_all(cache / "dashboard.json", 1)
    assert len(view["daily"]) == 2
    assert view["daily"].steps.isna().all() and view["daily"].sleep_hours.isna().all()
    assert api.get_user_summary.call_count == 2


def test_short_day_labels_are_portable():
    from dashboard.panels import day_label

    for day in (1, 11, 31):
        value = date(2026, 1, day)
        assert day_label(value) == f"{value:%b} {day}"
        assert day_label(value.isoformat()) == day_label(pd.Timestamp(value))
