# Set uv_fs_copyfile timestamps after the copy (#5430)

## What happens now
The change below adds the following behavior to the project.

## What should happen
After the work is finished, all of the following are true:
- Set uv_fs_copyfile timestamps after the copy (#5430).
- Uv_fs_copyfile() gives the destination the source's access and.
- Modification times with futimens(), but it does that before the data.
- The writes that follow update the modification time again,.
- So the copy ends up with the time of the copy as its mtime instead of.

## About this project
libuv is a multi-platform support library with a focus on asynchronous I/O. It was primarily developed for use by [Node.js][], but it's also used by Luvit, Julia, uvloop, and others

## Problem this solves
The change below adds the behavior listed below.

## What changed
The outcomes above are added. Nothing outside this ticket changes.

## Impact
correctness of how the project behaves

## User experience
After the change the user gets: Set uv_fs_copyfile timestamps after the copy (#5430).

## What I ran
I did not run any commands. The outcomes above come from the project's own change record.

## Environment
The project uses C++, c. The work is done on Linux inside a container that provides c cc (Debian 14.2.0-19) 14.2.0, cmake cmake version 3.31.6, cpp c++ (Debian 14.2.0-19) 14.2.0.
