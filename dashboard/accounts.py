"""One signed-in Garmin account per local installation, isolated by Garmin profile."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from filelock import FileLock, Timeout
from garminconnect import Garmin, GarminConnectTooManyRequestsError

ROOT = Path.home() / ".garmin-dashboard"
logging.getLogger("garminconnect").setLevel(logging.CRITICAL)


class AccountError(Exception):
    """A message safe to show without the underlying service error."""


@dataclass(frozen=True)
class Profile:
    identity: str
    generation: str
    linked: bool = False

    @property
    def folder(self) -> Path:
        return ROOT / "profiles" / self.identity

    @property
    def data(self) -> Path:
        return self.folder / "data"

    @property
    def session(self) -> Path:
        # Only an explicitly linked pre-dashboard installation uses this path.
        return Path.home() / ".garminconnect" if self.linked else self.folder / "session"

    @property
    def keychain_account(self) -> str:
        original = ROOT / "original-profile"
        if original.exists() and original.read_text().strip() == self.identity:
            return "Astra"
        return f"Astra-{self.identity}"


def current() -> Profile | None:
    try:
        record = json.loads((ROOT / "active.json").read_text())
        if not record:
            return None
        identity, generation = record["identity"], record["generation"]
        if re.fullmatch(r"[0-9a-f]{64}", identity) and re.fullmatch(r"[0-9a-f]{32}", generation):
            return Profile(identity, generation, record.get("linked") is True)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return None


def _activate(profile: Profile | None) -> None:
    with NamedTemporaryFile("w", dir=ROOT, delete=False) as tmp:
        json.dump(vars(profile) if profile else {}, tmp)
    Path(tmp.name).replace(ROOT / "active.json")


def lock() -> FileLock:
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    return FileLock(ROOT / "sync.lock", timeout=0)


def identity(api: Garmin) -> str:
    # Never use an email, a display name or an activity name as a filesystem path.
    if not isinstance(api.profile_id, int) or api.profile_id <= 0:
        raise AccountError("Garmin did not identify this account. Please sign in again.")
    return hashlib.sha256(f"garmin-profile:{api.profile_id}".encode()).hexdigest()


def sign_in(email="", password="", *, challenge=None, code=""):
    """Finish authentication before selecting a profile or saving its session."""
    if challenge is None and (not email.strip() or not password):
        raise AccountError("Enter your Garmin email and password.")
    if challenge is not None and not code.strip():
        raise AccountError("Enter the verification code from Garmin.")
    try:
        if challenge is None:
            api = Garmin(email.strip(), password, return_on_mfa=True)
            # Never let a previously signed-in account or GARMINTOKENS override this login.
            status, state = api.login(str(ROOT / "pending" / uuid4().hex))
        else:
            api = Garmin(return_on_mfa=True)
            status, state = api.resume_login(challenge, code.strip())
        if status == "needs_mfa" and state:
            return state
        if status is not None:
            raise AccountError("Garmin sign-in did not finish. Please try again.")
        profile = Profile(identity(api), uuid4().hex)
        with lock():
            if current() is not None:
                raise AccountError("Another window has signed in. Reload this page.")
            profile.folder.mkdir(parents=True, mode=0o700, exist_ok=True)
            api.client.dump(str(profile.session))
            _activate(profile)
        return None
    except AccountError:
        raise
    except Timeout:
        raise AccountError("Another sync is in progress. Try again when it finishes.") from None
    except GarminConnectTooManyRequestsError:
        raise AccountError("Garmin has paused sign-in attempts. Please wait and try again later.") from None
    except OSError:
        raise AccountError("Could not save your local session. Check your home folder permissions.") from None
    except Exception:
        raise AccountError("Garmin could not sign you in. Check your details and connection.") from None


def sign_out(profile: Profile) -> None:
    try:
        with lock():
            if current() != profile:
                raise AccountError("The active account changed. Reload this page.")
            if not profile.linked:
                Garmin().logout(str(profile.session))
            _activate(None)
    except (OSError, Timeout):
        raise AccountError("Could not sign out. Wait for any sync to finish and try again.") from None
