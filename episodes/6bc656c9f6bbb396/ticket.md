# Mi_collect: also purge the arenas on a thread without a theap

## What happens now
The change below adds the following behavior to the project.

## What should happen
After the work is finished, all of the following are true:
- Mi_collect: also purge the arenas on a thread without a theap.
- On a thread that never allocated, the theap is not initialized and mi_collect returned right away, which also skipped the arena purge even though it does not need a theap.
- Now it still purges the arenas in that case, without initializing the thread.

## About this project
This project is a software project with a test suite that checks how it behaves

## Problem this solves
The change below adds the behavior listed below.

## What changed
The outcomes above are added. Nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
After the change the user gets: Mi_collect: also purge the arenas on a thread without a theap.

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
