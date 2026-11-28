"""
history.py — Root backward-compatibility shim forwarding to schemarin.history.
"""
from __future__ import annotations

import sys
import schemarin.history as _mod

globals().update({k: v for k, v in _mod.__dict__.items() if not k.startswith("__")})
sys.modules[__name__] = _mod
