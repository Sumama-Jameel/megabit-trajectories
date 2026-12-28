# Use the compiled string's character type in formatted_size and format_to_n

## What happens now
The change below adds the following behavior to the project.

## What should happen
After the work is finished, all of the following are true:
- Use the compiled string's character type in formatted_size and format_to_n (#5077).
- Use the compiled format's character type for buffer operations.
- Simplify compiled wide-buffer regression coverage.

## About this project
{fmt} is an open-source formatting library providing a fast and safe alternative to C stdio and C++ iostreams

## Problem this solves
The change below adds the behavior listed below.

## What changed
The outcomes above are added. Nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
After the change the user gets: Use the compiled string's character type in formatted_size and format_to_n (#5077).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
