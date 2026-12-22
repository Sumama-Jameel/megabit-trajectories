#!/usr/bin/env python3
"""Retired version-1 helper.

Version 2 records are already valid chat sequences: each attempt has one
assistant turn per call group and every tool result follows its call. There is
no split parallel call to merge and no ``.sample.jsonl`` file to edit.

Use ``verify.py`` and ``check_shape.py`` to inspect schema-2 records, or
``convert_formats.py`` to write converted copies without touching the corpus.
"""
import sys

print(__doc__.strip(), file=sys.stderr)
raise SystemExit(2)
