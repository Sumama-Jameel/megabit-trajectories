# Unix,process: never shrink the stdio socket pair buffers (#5230)

## What happens now
The behavior described below is not available today. The project keeps doing what it already did, and users cannot rely on any of these outcomes yet.

## What should happen
After the work is finished, all of the following are true:
- Unix,process: never shrink the stdio socket pair buffers (#5230).
- Commit 78940725 ("macos: increase child process stdio buffer size") set.
- SO_SNDBUF and SO_RCVBUF to 64 KiB on the socket pairs created for.
- UV_CREATE_PIPE stdio, to lift macOS' 8 KiB default.
- Unconditionally though, and on Linux, where AF_UNIX stream sockets get.

## About this project
libuv is a multi-platform support library with a focus on asynchronous I/O. It was primarily developed for use by [Node.js][], but it's also used by Luvit, Julia, uvloop, and others

## Problem this solves
The current version does not give users the outcomes below, so people have to work around the gap or stop using the project for this job.

## What changed
Previously the outcomes above were missing. Now users get them, and nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
Today a user gets the current behavior and has to work around what is missing. After the change the user gets this instead: Unix,process: never shrink the stdio socket pair buffers (#5230).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
