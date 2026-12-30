"""The user's optional Astra credential in the local macOS login Keychain."""

from __future__ import annotations

import sys
from contextlib import contextmanager

SUPPORTED = sys.platform == "darwin"
SERVICE = "com.garmin.dashboard.openai"


class KeychainError(Exception):
    """A display-safe error. Never include a credential or a native error object."""


@contextmanager
def _item(account):
    # Lazy import keeps the dashboard and one-time option usable on other systems.
    try:
        import Security as sec

        yield (
            sec,
            {
                sec.kSecClass: sec.kSecClassGenericPassword,
                sec.kSecAttrService: SERVICE,
                sec.kSecAttrAccount: account,
                sec.kSecAttrSynchronizable: False,
            },
        )
    except KeychainError:
        raise
    except Exception:
        raise KeychainError("macOS Keychain is unavailable. You can use a key for one request.") from None


def _check(sec, status):
    if status == sec.errSecItemNotFound:
        raise KeychainError("This key is no longer saved. Add it again to continue.")
    if status == sec.errSecDuplicateItem:
        raise KeychainError("A key is already saved. Use Manage saved key to replace it.")
    if status != sec.errSecSuccess:
        raise KeychainError("Keychain access failed. Unlock your login keychain and try again.")


def exists(account) -> bool:
    """Read only item metadata when drawing the settings panel."""
    with _item(account) as (sec, query):
        query.update({sec.kSecReturnAttributes: True, sec.kSecMatchLimit: sec.kSecMatchLimitOne})
        status, _ = sec.SecItemCopyMatching(query, None)
        if status == sec.errSecItemNotFound:
            return False
        _check(sec, status)
        return True


def read(account) -> str:
    """Called only when the user explicitly requests a report."""
    with _item(account) as (sec, query):
        query.update({sec.kSecReturnData: True, sec.kSecMatchLimit: sec.kSecMatchLimitOne})
        status, data = sec.SecItemCopyMatching(query, None)
        _check(sec, status)
        if not data:
            raise KeychainError("The saved key is empty. Use Manage saved key to replace it.")
        return bytes(data).decode("utf-8")


def save(account, value: str, *, replace: bool = False) -> None:
    value = value.strip()
    if not value or not value.isascii() or not value.isprintable() or " " in value:
        raise KeychainError("Enter a complete OpenAI API key without spaces.")
    with _item(account) as (sec, query):
        from Foundation import NSData

        raw = value.encode("utf-8")
        data = NSData.dataWithBytes_length_(raw, len(raw))
        if replace:
            # Atomic update preserves the old value if the operation fails.
            status = sec.SecItemUpdate(query, {sec.kSecValueData: data})
        else:
            query.update({sec.kSecValueData: data, sec.kSecAttrLabel: "Garmin Dashboard · OpenAI"})
            status, _ = sec.SecItemAdd(query, None)
        _check(sec, status)


def remove(account) -> None:
    with _item(account) as (sec, query):
        status = sec.SecItemDelete(query)
        if status != sec.errSecItemNotFound:
            _check(sec, status)
