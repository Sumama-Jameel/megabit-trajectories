# Feedback report

## Tests

The pipeline ran the suite three times. All three runs collected **zero tests**.

Command: `python -m pytest` (rootdir `/workspace`, Python 3.11.16, pytest 9.1.1)

Run 1 of 3 — exit code 5, classification `substantive`:

```
============================= test session starts ==============================
platform linux -- Python 3.11.16, pytest-9.1.1, pluggy-1.6.0
rootdir: /workspace
collected 0 items

============================ no tests ran in 0.01s ==============================
```

Run 2 of 3 and Run 3 of 3 produced the same output (`collected 0 items`, `no tests ran`, exit code 5).

Totals: **0 tests collected, 0 passed, 0 failed, 0 errors.** The exit code 5 means "no tests were collected", so the suite did not execute a single test. There is therefore **no passing evidence** that the Python 3 port works.

The reason is visible in the repository layout: the only test module is `/workspace/tests/tests.py`. Pytest's default collection patterns are `test_*.py` and `*_test.py`; `tests.py` matches neither, so nothing is collected. `/workspace/setup.py` has no `test_suite`/pytest configuration and there is no `pytest.ini`, `setup.cfg`, `tox.ini`, or `conftest.py` in the repo, so no custom pattern is registered either. Nothing in the uncommitted changes addresses this.

## What is missing

Ticket item by item, from `/megabit/ticket.md`:

- **`tests/tests.py` — add Python 3 test coverage.** Not done. The file is byte-for-byte unchanged in the staged diff. No test was added that exercises the new code paths, and the filename problem above means the file is not even collected.
- **Test discovery working under Python 3.** Not done and not mentioned anywhere in the change. This is the direct cause of the empty run.
- **`httpie/pretty.py` — make `AVAILABLE_STYLES` a list, not a dict.** Done. `httpie/pretty.py:16` now wraps it in `list()`.
- **`setup.py` — Python 3 classifiers.** Done. Classifiers 3.1/3.2/3.3 are listed and the missing commas are present.
- **`.travis.yml` — switch on the Python 3 entries.** Partially done. Python 3.2 is enabled, but 3.1 and 3.3 are not enabled while `setup.py` advertises all three, so the declared support range and the tested range do not match.
- **`README.rst` — document Python 3 support.** Partially done. A Requirements section was added, but it still reads "Python 2.6+ (including Python 3)" and does not name the supported 3.x versions, while `setup.py` claims 3.1/3.2/3.3.

Everything the ticket listed in `httpie/__main__.py` was addressed: the `urllib.parse` import has a Python 2 fallback (`__main__.py:10-15`), `iteritems()` became `.items()` (line 79), `e.message` became `str(e)` (lines 128 and 174), and the hard-coded `.encode('utf-8')` on the response headers and body was removed (lines 191 and 201).

## Why it fails

There are no failing tests, because no tests ran. The single reason the run is empty is collection: `tests/tests.py` does not match the default pytest discovery patterns, and the repository defines no override.

Note that the pre-existing test file was never offline-safe. Each of its tests calls `httpbin('get')` and friends, which perform live requests to `http://httpbin.org` (`tests/tests.py`, the `httpbin` helper and the `HttpbinTest.test_*` methods). So even if collection were fixed, the suite would depend on network access and on an external service. This is a pre-existing condition, not something the diff introduced, but it means "make the tests run" and "have a reliable green run" are two separate pieces of work.

Two behaviour changes in `httpie/__main__.py` are untested and carry risk that the empty run does not check:

- `make_request_message` (lines 65-72) replaced the old `request._enc_data` with `request.body`, and the body is only handled when it is `bytes`. A body of any other type reaches the `''.join(request_message)` at line 56 and would raise a `TypeError`.
- `make_response_message` (line 90) now uses `str(original.msg)`. `original.msg` is an `http.client.HTTPMessage`, whose `__str__` decodes with ASCII by default. Response headers containing non-ASCII bytes can raise `UnicodeDecodeError`. The previous code decoded using the response encoding, so this is a real behaviour change and not a pure refactor.

Both points are stated as risk, not as observed failures. I did not execute anything to confirm them.

## Verdict

VERDICT: changes_needed

## Experience difference

**What the ticket promises vs. what exists now.**

The ticket describes a project that runs on Python 3 and has test coverage proving it. What exists is a source tree edited so it *should* import and run on Python 3, with no test evidence at all, and a test command that exits 5 without touching a single test. For a user, "the tests pass" is currently indistinguishable from "the tests never ran" — the three pipeline runs all report the same empty result, which is easy to mistake for success if the exit code is not read.

**Command-line surface.** The visible behaviour is improved: `httpie` no longer forces UTF-8 bytes onto stdout, so on a non-UTF-8 terminal the response body and headers print as text instead of raising. `urlparse`, `.items()`, and `str(e)` are correct for both interpreters. The `--pretty=all|colors|solarized` option works because `AVAILABLE_STYLES` is now a list. What a user cannot currently do is confirm any of it: there is no test they can run to see it work.

**Test experience.** A user who follows the obvious path — `python -m pytest` — gets "collected 0 items" and exit code 5, not a test report. Running the file directly as a script is the only route to the existing tests, and those tests immediately reach out to `httpbin.org` over the network, so they will fail or hang in any offline or sandboxed environment. The ticket named `tests/tests.py` as the place to add Python 3 coverage and the file was left untouched, so there is no offline test, no unit test of `make_request_message` or `make_response_message`, and no test that asserts the Python 3 import path.

**Declared versus tested support.** `setup.py` claims 3.1, 3.2, and 3.3. `.travis.yml` enables 3.2 only. `README.rst` says "including Python 3" without naming versions. A user reading the packaging metadata is told about a wider range than CI actually exercises, and the 3.1 entry is not exercised at all.

**Unresolved correctness risk.** The two behaviour changes in `__main__.py` — replacing `_enc_data` with `body`, and `str(original.msg)` for headers — have no test covering them. If either breaks on a real response, nothing in this repository will surface it.
