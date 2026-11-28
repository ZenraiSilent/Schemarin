"""
app.py — Root backward-compatibility shim forwarding to schemarin.app.
"""
from __future__ import annotations

import sys
import schemarin.app as _mod

globals().update({k: v for k, v in _mod.__dict__.items() if not k.startswith("__")})
sys.modules[__name__] = _mod

if __name__ == "__main__":
    from schemarin.cli import main
    sys.exit(main())