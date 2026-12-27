# Use the compiled string's character type in formatted_size and format_to_n

## What happens now
The behavior described below is not available today. The project keeps doing what it already did, and users cannot rely on any of these outcomes yet.

## What should happen
After the work is finished, all of the following are true:
- Use the compiled string's character type in formatted_size and format_to_n (#5077).
- Use the compiled format's character type for buffer operations.
- Simplify compiled wide-buffer regression coverage.

## About this project
{fmt} is an open-source formatting library providing a fast and safe alternative to C stdio and C++ iostreams

## Problem this solves
The current version does not give users the outcomes below, so people have to work around the gap or stop using the project for this job.

## What changed
Previously the outcomes above were missing. Now users get them, and nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
Today a user gets the current behavior and has to work around what is missing. After the change the user gets this instead: Use the compiled string's character type in formatted_size and format_to_n (#5077).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
