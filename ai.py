"""
ai.py — Backward-compatibility root shim aliasing schemarin.ai.
"""
import sys
import schemarin.ai as _mod

globals().update({k: v for k, v in _mod.__dict__.items() if not k.startswith("__")})
sys.modules[__name__] = _mod
