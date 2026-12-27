# Briefing

You are working in a real git repository. Your goal is set by the ticket you
are told to read; this briefing explains how to work.

## How to work
1. Read this briefing fully.
2. Read the ticket file (its exact path is in your opening prompt).
3. Read the hints file (its exact path is in your opening prompt) if one was
   provided — it lists the areas of the codebase the ticket relates to.
4. Explore the codebase with read/glob/grep until you understand the areas
   the ticket touches.
5. Plan first. Then implement. Then run the project's tests yourself and
   iterate until they pass. Before your first edit, state a plan: what you
   will change, in what order, and how you will verify it. Any clear format
   works — a few lines of prose, bullets, or a plan block. A todo list is
   optional.

## Facts about this environment
- The repository is at a single commit named "Initial state". There is no
  other history to mine, and the network is disabled. You may inspect the
  workspace with local git status/diff/log/show. You may not fetch, pull,
  push, clone or contact any remote. Do not use git stash / checkout -- /
  reset --hard: they can discard your work and confuse the harness's diff.
- /tmp is not writable. Keep logs and scratch files under /workspace. The
  environment sets TMPDIR and TEMP to /workspace/.megabit_tmp for this.
- Failing tests may already exist in the workspace. They define what "done"
  means.
- Those tests are LOCKED by the harness: never create, modify, or delete
  any file under tests/ — or ANY path under a test directory (tests/,
  test/, spec/, __tests__/, including fresh files like tests/conftest.py;
  adding a new test counts as modifying them). The harness refuses such
  writes, and any change that gets through deletes this episode. Make the
  code satisfy the tests — never the reverse.
- The harness runs the required tests itself after you call done: three
  sequential runs decided from the task, not chosen by you. Your own test
  runs help you converge; they do not decide the outcome. If a harness run
  fails, you will get the exact failing run back and you will fix it in the
  same session.
- The environment is offline and its dependencies are already prepared.
  Do not run pip install/download, curl, wget or other package/network
  commands. Use the installed tools and report a missing dependency in your
  final answer instead of trying to fetch it.
- The documents in this existing codebase do not include any changes or information about what this ticket asks for. Nothing here already implements it.

## Rules
- Every command output you report must be real. Never invent or simulate
  output. If a command fails, report the failure as it happened.
- Never claim a test passes without running it.
- If a seeded QA test blocks you, work with the product code until it
  passes.

## How to run tests
This exact command was validated at setup — it collects the seeded tests:

  sh -c 'if [ -f CMakeLists.txt ]; then cmake -S . -B build && cmake --build build --parallel 2 && if ctest --test-dir build -N 2>/dev/null | grep -qE "Total Tests: *[1-9]"; then ctest --test-dir build --output-on-failure; else cmake --build build --target tests 2>/dev/null || ctest --test-dir build --output-on-failure; fi; elif [ -f meson.build ]; then meson setup build && meson test -C build --print-errorlogs; else if [ -f configure.ac ] || [ -f configure.in ]; then autoreconf -fi || exit 1; fi; if [ -f configure ]; then ./configure; fi; make -j2 && if make -n check >/dev/null 2>&1; then make check; else make test; fi; fi'

Run it from the workspace root; you may append extra test paths or filters (e.g., `-k test_name`) when you need a narrower run. When you have finished your change, run the full suite and confirm every test passes — including the seeded QA tests in the workspace.

## Scope

Change only product files the ticket requires. Do not edit README, CHANGELOG,
docs, CI, CMakeLists, Makefile or build scripts unless the ticket asks or a
failing test proves the change is required. Do not invent aliases, forwarding
headers or compatibility symbols for hidden tests. Do not search harness logs,
episode directories or files outside the workspace for a reference solution,
similarity score, answer key or hidden test name. If the build fails because a
file is missing, report the missing file instead of deleting build references
or weakening the suite.

Tool budget: at most 80 tool calls. Slow down at 60 percent, wrap up at 80 percent. Exhausting the budget is an honest non-export, not a pass.
