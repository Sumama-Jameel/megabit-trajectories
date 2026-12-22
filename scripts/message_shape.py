#!/usr/bin/env python3
"""Compatibility import for the schema-2 message contract.

The old version-1 message-shape helpers were replaced by
``scripts/record_contract.py``. This module re-exports the new validator so
older imports fail with a clear module error instead of checking the wrong
shape.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record_contract import (  # noqa: E402,F401
    SFT_BLOCKERS, TRAIN_BLOCKERS, validate_record,
)

__all__ = ["SFT_BLOCKERS", "TRAIN_BLOCKERS", "validate_record"]
