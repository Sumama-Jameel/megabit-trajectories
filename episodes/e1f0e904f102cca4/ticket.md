# Don't remove process handle from queue twice (#5352)

## What happens now
The change below adds the following behavior to the project.

## What should happen
After the work is finished, all of the following are true:
- Don't remove process handle from queue twice (#5352).
- Uv_spawn() removed the handle from loop->handle_queue on error and.
- Uv_close() removed it again. uv__queue_remove() doesn't reset the.
- Handle's links, so the second call clobbers whatever they point to.
- Uv_close() must be called after a failed uv_spawn() anyway, so leave.

## About this project
libuv is a multi-platform support library with a focus on asynchronous I/O. It was primarily developed for use by [Node.js][], but it's also used by Luvit, Julia, uvloop, and others

## Problem this solves
The change below adds the behavior listed below.

## What changed
The outcomes above are added. Nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
After the change the user gets: Don't remove process handle from queue twice (#5352).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
