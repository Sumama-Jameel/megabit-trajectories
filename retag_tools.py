#!/usr/bin/env python3
"""Retired version-1 tool alias helper.

Version 2 keeps every tool name exactly as the model called it (``execute``
stays ``execute``, ``todowrite`` stays ``todowrite``). Rewriting names would
break the schema-2 record contract, so this helper no longer runs.

Use ``verify.py`` and ``check_shape.py`` to inspect records. A trainer that
needs another name should adapt at load time and keep the source unchanged.
"""
import sys

print(__doc__.strip(), file=sys.stderr)
raise SystemExit(2)
