# Added support for nargs in other places

## What happens now
The behavior described below is not available today. The project keeps doing what it already did, and users cannot rely on any of these outcomes yet.

## What should happen
After the work is finished, all of the following are true:
- Added support for nargs in other places.
- You can now consume value directly, and it behaves the way you expect.
- You can now add to parser directly, and it behaves the way you expect.
- You can now add argument directly, and it behaves the way you expect.
- You can now parse args directly, and it behaves the way you expect.

## About this project
click is a Python package for creating beautiful command line interfaces in a composable way with as little amount of code as necessary. It's the "Command Line Interface Creation Kit". It's highly configurable but comes with good defaults out of the box

## Problem this solves
The current version does not give users the outcomes below, so people have to work around the gap or stop using the project for this job.

## What changed
Previously the outcomes above were missing. Now users get them, and nothing outside this ticket changes.

## Impact
correctness, usability of how the project behaves

## User experience
Today a user gets the current behavior and has to work around what is missing. After the change the user gets this instead: Added support for nargs in other places.

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, Python, c. The work is done on Linux inside a container that provides python Python 3.12.16, c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
