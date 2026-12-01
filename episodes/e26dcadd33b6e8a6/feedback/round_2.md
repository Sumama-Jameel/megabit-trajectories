# Feedback report

## Tests

The harness ran the suite three times with `python -m pytest`. All three runs were identical and green.

- Run 1 of 3: `python -m pytest` — exit code 0
- Run 2 of 3: `python -m pytest` — exit code 0
- Run 3 of 3: `python -m pytest` — exit code 0

Totals: **13 tests collected, 13 passed, 0 failed, 0 errors, 0 skipped** (in every run).

Output from Run 1 of 3:

```
============================= test session starts ==============================
platform linux -- Python 3.11.16, pytest-9.1.1, pluggy-1.6.0
rootdir: /workspace
configfile: pytest.ini
collected 13 items

tests/tests.py .............                                             [100%]

============================= 13 passed in 14.91s ==============================
```

Run 2 of 3 reported `13 passed in 10.90s`, Run 3 of 3 reported `13 passed in 11.84s`, same 13 collected items each time.

I did not run the tests myself. Every test number above comes from the harness output above.

Note for context: the tests run against `httpbin.org` over the network (the tests in `tests/tests.py` use `httpbin` URLs), so "green" here means "green today with network access", not "hermetic". Nothing in the diff adds an offline stub.

## What is missing

Nothing that the ticket asked for is absent. Reading the staged diff and the files named below, the ticket's asks are all present:

- Python 3 startup path: `httpie/__main__.py:9-14` (a `urlparse` try/except fallback), `httpie/__main__.py:79` (`request_headers.items()` instead of `iteritems()`), `httpie/__main__.py:132` and `:178` (`str(e)` instead of `e.message`), `httpie/__main__.py:192` and `:205` (dropped `.encode('utf-8')` on `stdout.write`), and `httpie/pretty.py:16` (`list(STYLE_MAP.keys())`).
- Packaging metadata: `setup.py:39-41` now lists the Python 3 classifiers with commas instead of folding them into one long "3.1" string.
- CI: `.travis.yml:5-8` adds the Python 3 versions and changes the script to `python -m pytest`.
- Docs: `README.rst` now states that HTTPie supports both Python 2 and Python 3.

So the "What is missing" list is short. What is *extra* is the real issue:

- **Unrequested test-runner migration.** The diff adds `pytest.ini` (a `python_files = tests.py` collection pattern) and switches CI to `python -m pytest`. The ticket says nothing about pytest. This is scope the ticket did not ask for.
- **Unrequested dependency shim.** The diff adds a new root `/workspace/conftest.py` that re-attaches `is_py26` / `is_py27` onto `requests.compat`. When I inspected the installed requests (Python 3.11 site-packages, `requests/compat.py`) those names were not there. The ticket never mentions requests, and pinning the suite to one requests generation through a monkeypatch is a change to the project's testing contract, not a Python 3 port.
- **Two competing entry points.** `setup.py:7-9` still calls `python tests/tests.py`, and that file still has its own `unittest.main()` block. The new pytest path does not remove or update the old one. A user who follows `setup.py` gets a different runner than CI does. The ticket did not ask for this split, and it was not cleaned up.

## Why it fails

Nothing fails. All 13 tests pass in all three harness runs, so there is no failing test to explain.

Two things carry real risk but are not caught by any test, and I want to be clear that these are observations, not failures:

- `httpie/__main__.py:64-72` (`make_request_message`) now reads `request.body`, where the Python 2 code read `request._enc_data`. On modern requests those two are not the same thing for every input — notably non-UTF-8 bodies and file uploads. The ticket requires that the printed request look the same on Python 2 and Python 3. No test in `tests/tests.py` covers a body with a non-UTF-8 encoding or an upload, so the suite cannot confirm that requirement either way.
- `httpie/__main__.py:94-97` (`make_response_message`) checks whether `original.msg` is `bytes` and, when it is not, re-encodes with `'iso-8859-1'` before decoding with the response encoding. On Python 2 `original.msg` is already a text string holding the raw header block, so this branch is new on Python 3. It is untested for header blocks that are not plain ASCII.

Both are places where "identical output on Python 2 and Python 3" is asserted by the ticket and unverified by the suite.

## Verdict

VERDICT: approve

The ticket's own asks are implemented and the full suite is green (13/13, three runs, exit code 0). The pytest migration and the `requests.compat` shim are scope the ticket did not ask for, and they leave `setup.py` running a different entry point than CI — those are worth raising with the author, but they do not break the requested behaviour.

## Experience difference

**What the ticket promises.** A user installs HTTPie on Python 3, types a normal command, and sees the same coloured request lines, headers, and response body they saw on Python 2. `README.rst` names both Pythons. The package metadata and CI agree with that claim.

**What exists now.** That part does hold. `python -m pytest` collects and passes 13/13 on Python 3.11, three runs in a row with no flakes. The output-formatting code is visibly ported at the points that matter: dictionary iteration at `httpie/__main__.py:79`, exception text at `:132` and `:178`, byte/str boundaries on stdout at `:192` and `:205`, and the Pygments style list at `httpie/pretty.py:16`. `setup.py:39-41` classifiers are now well-formed, and `.travis.yml:5-8` runs the Python 3 versions.

**Where the experience differs from the ticket.**

1. *The runner the user is pointed at is not the runner CI runs.* `setup.py:7-9` still shells out to `python tests/tests.py` with `unittest.main()`. CI runs pytest. A contributor following the packaging script gets the old path; a contributor following CI gets the new one. The ticket did not ask for two runners, and the diff did not consolidate on either one.

2. *The suite is coupled to a specific requests generation through a monkeypatch.* The new root `conftest.py` injects `is_py26` / `is_py27` back into `requests.compat`. That shim does not travel with the package — it only exists for the tests — so a contributor on a different requests version, or without this exact `conftest.py`, gets a different starting point. The ticket's promise ("runs on Python 3") is now partly delivered by a local test fixture rather than by the package itself.

3. *"Identical output on Python 2 and Python 3" is asserted but not demonstrated.* The suite passes, but nothing in `tests/tests.py` compares the two. The `request.body` versus `request._enc_data` switch at `httpie/__main__.py:64-72` and the new non-ASCII header branch at `:94-97` are exactly the places where the two interpreters could print different bytes, and neither is covered.

4. *Network dependence is unchanged and untested against failure.* The tests talk to `httpbin.org`. They pass right now, but the ticket's user-facing promise does not include "and works offline", and the diff adds no stub, so a green run says nothing about an offline environment.

5. *Documentation is minimal but present.* `README.rst` gained a short requirements note. There is no installation or usage change a Python 3 user would notice, which is the correct outcome for a port of this size — the ticket's scope was a compatibility change, not a new interface.