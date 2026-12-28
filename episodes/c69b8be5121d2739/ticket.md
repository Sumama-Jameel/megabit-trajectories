# Reject unmatched closing braces in FMT_COMPILE (#5062)

## What happens now
The change below adds the following behavior to the project.

## What should happen
After the work is finished, all of the following are true:
- Reject unmatched closing braces in FMT_COMPILE (#5062).
- Reject unmatched closing braces in FMT_COMPILE.
- Test unmatched compiled braces without compile-error projects.

## About this project
{fmt} is an open-source formatting library providing a fast and safe alternative to C stdio and C++ iostreams

## Problem this solves
The change below adds the behavior listed below.

## What changed
The outcomes above are added. Nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
After the change the user gets: Reject unmatched closing braces in FMT_COMPILE (#5062).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
