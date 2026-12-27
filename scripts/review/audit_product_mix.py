#!/usr/bin/env python3
"""Public CLI boundary for the read-only product-mix audit."""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

_spec = importlib.util.spec_from_file_location("product_mix_audit", Path(__file__).resolve().parents[2] / "collectors" / "product_mix_audit.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
main = _module.main

if __name__ == "__main__":
    raise SystemExit(main())
