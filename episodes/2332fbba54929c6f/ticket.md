# Allocate memory for the temporary buffer

## What happens now
The change below adds the following behavior to the project.

## What should happen
After the work is finished, all of the following are true:
- Allocate memory for the temporary buffer.
- Allocate memory for the temporary buffer when paring numbers.

## About this project
> Copyright (c) 2009-2017 Dave Gamble and cJSON contributors > > Permission is hereby granted, free of charge, to any person obtaining a copy > of this software and associated documentation files (the "Software"), to deal > in the Software without restriction, including without limitation the rights

## Problem this solves
The change below adds the behavior listed below.

## What changed
The outcomes above are added. Nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
After the change the user gets: Allocate memory for the temporary buffer.

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
