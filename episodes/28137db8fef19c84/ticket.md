# Use UTC for sys_time with any duration (#5061)

## What happens now
The change below adds the following behavior to the project.

## What should happen
After the work is finished, all of the following are true:
- Use UTC for sys_time with any duration (#5061).
- Set the zone name before choosing the duration-specific formatting path.
- On glibc, non-integral-second durations otherwise retain gmtime's GMT name while integral seconds produce UTC.
- Cover coarse and fractional durations, floating-point seconds, and both negative-remainder adjustment paths.

## About this project
{fmt} is an open-source formatting library providing a fast and safe alternative to C stdio and C++ iostreams

## Problem this solves
The change below adds the behavior listed below.

## What changed
The outcomes above are added. Nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
After the change the user gets: Use UTC for sys_time with any duration (#5061).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
