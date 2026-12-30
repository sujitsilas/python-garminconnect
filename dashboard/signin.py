"""Local browser onboarding for Garmin Connect."""

import time

import streamlit as st

from dashboard import accounts, panels


def show():
    if time.monotonic() > st.session_state.get("verify_until", 0):
        st.session_state.pop("challenge", None)
    pending = st.session_state.get("challenge")
    _, center, _ = st.columns([1, 2.1, 1])
    with center:
        st.html(
            f'<div class="brand welcome">{panels.MARK}<div class="brand-name">Garmin Dashboard</div></div>'
        )
        attempt = st.session_state.get("login_attempt", 0)
        with st.form(f"connect-{attempt}", clear_on_submit=True):
            if pending is None:
                st.subheader("Sign in to Garmin Connect")
                st.caption(
                    "Use your Garmin account to load your past year of activity, sleep and heart rate."
                )
                email = st.text_input("Email", autocomplete="username", key=f"email-{attempt}")
                password = st.text_input(
                    "Password", type="password", autocomplete="current-password", key=f"pass-{attempt}"
                )
                submit = st.form_submit_button("Sign in", type="primary", width="stretch")
            else:
                st.subheader("Verify your sign-in")
                st.caption("Enter the verification code from Garmin to finish connecting this computer.")
                code = st.text_input(
                    "Verification code", type="password", autocomplete="one-time-code", key=f"code-{attempt}"
                )
                submit = st.form_submit_button("Verify and connect", type="primary", width="stretch")
            st.caption(
                "This independent app uses Garmin Connect. Your password goes to Garmin. "
                "This computer keeps a session and a local copy of your metrics."
            )
        if pending is not None and st.button("Back to sign-in"):
            st.session_state.clear()
            st.rerun()
        if submit:
            for widget in ("email", "pass", "code"):
                st.session_state.pop(f"{widget}-{attempt}", None)
            st.session_state["login_attempt"] = attempt + 1
            try:
                with st.spinner("Connecting to Garmin…"):
                    state = (
                        accounts.sign_in(email, password)
                        if pending is None
                        else accounts.sign_in(challenge=pending, code=code)
                    )
                st.session_state.clear()
                if state is not None:
                    st.session_state.update(challenge=state, verify_until=time.monotonic() + 300)
                else:
                    st.session_state["first_sync"] = True
            except accounts.AccountError as exc:
                st.session_state["login_error"] = str(exc)
            st.rerun()
        if issue := st.session_state.pop("login_error", None):
            st.error(issue)
        st.caption(
            "Bookmark this page with ⌘D on Mac or Ctrl+D on Windows and Linux. "
            "Only use the dashboard on a trusted personal computer."
        )
