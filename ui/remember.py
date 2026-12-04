"""Browser side of "stay signed in".

The phone keeps a random token in its browser storage (localStorage). A tiny invisible component
reads it and hands it to Python, which checks it against the database. No cookies are used, so this
also works when the app is shown inside the installable app shell.
"""
from pathlib import Path

import streamlit.components.v1 as components

_component = components.declare_component("civicai_remember", path=str(Path(__file__).parent / "remember_component"))


def read(nonce: str = "r"):
    """Returns None until the browser answers, then the saved token ('' if there is none)."""
    return _component(action="read", nonce=nonce, key="remember_read", default=None)


def save(token: str) -> None:
    _component(action="save", token=token, nonce=token, key=f"remember_save_{token[:8]}", default=None)


def wipe(nonce: str = "w") -> None:
    _component(action="wipe", nonce=nonce, key="remember_wipe", default=None)
