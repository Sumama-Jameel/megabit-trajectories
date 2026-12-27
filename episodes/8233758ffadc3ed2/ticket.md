# Handle trailing empty write buffers (#5188)

## What happens now
The behavior described below is not available today. The project keeps doing what it already did, and users cannot rely on any of these outcomes yet.

## What should happen
After the work is finished, all of the following are true:
- Handle trailing empty write buffers (#5188).
- This optimizes the Unix write request bookkeeping when a write completes the last non-empty buffer but the request still has trailing zero-length buffers.
- Previously uv__write_req_update() stopped on the first trailing empty buffer, left the write request incomplete, and caused the stream code to arm POLLOUT even though there were no bytes left to write.
- The fix advances the write index past empty buffers after accounting for the bytes written, so requests whose remaining buffers are all empty complete immediately, without an extra iteration of poll.

## About this project
libuv is a multi-platform support library with a focus on asynchronous I/O. It was primarily developed for use by [Node.js][], but it's also used by Luvit, Julia, uvloop, and others

## Problem this solves
The current version does not give users the outcomes below, so people have to work around the gap or stop using the project for this job.

## What changed
Previously the outcomes above were missing. Now users get them, and nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
Today a user gets the current behavior and has to work around what is missing. After the change the user gets this instead: Handle trailing empty write buffers (#5188).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
