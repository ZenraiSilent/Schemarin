"""
Schemarin — TUI Knowledge Graph and Epistemic Note Management System.
"""
from __future__ import annotations

__version__ = "0.3.1"

from schemarin.model import Claim, Link, Note, Vault, demo_vault, load_vault

__all__ = [
    "__version__",
    "Claim",
    "Link",
    "Note",
    "Vault",
    "demo_vault",
    "load_vault",
    "VaultApp",
]


def __getattr__(name: str):
    if name == "VaultApp":
        from schemarin.app import VaultApp
        return VaultApp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
