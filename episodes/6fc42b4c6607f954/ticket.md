# Program crashes when the number helper is given an empty item

## What happens now
The helper that sets a number on a JSON item, cJSON_SetNumberHelper, writes straight into the item without checking whether the item is there. If a program calls it with an empty (NULL) item, the program crashes with a segmentation fault. Only the wrapper macro checks for an empty item first; the helper itself does not.

## What should happen
- Calling cJSON_SetNumberHelper with an empty (NULL) item no longer crashes the program.
- The helper returns NAN (Not-a-Number) when the item is empty, the same way other parts of the library handle bad input.
- Applications using the library are no longer brought down by this call.

## About this project
cJSON is a small C library for reading and writing JSON. People use it to load JSON data from files or the network and to build JSON output. It is free to use under the terms in the project license.

## Problem this solves
One bad call with an empty item brings the whole application down. Anyone who feeds untrusted data into the library could crash a program built with it, which is a denial of service risk.

## What changed
The helper now checks for an empty item at the start of the call. When the item is empty it returns NAN instead of writing into nothing. Nothing else about the library changes.

## Impact
Correctness and safety: the library no longer crashes on this call, and the empty-item result matches the error style used elsewhere in the library.

## User experience
Before: passing an empty item to cJSON_SetNumberHelper crashes the program with a segmentation fault. After: the same call returns NAN and the program keeps running.

## What I ran
I read the library source to confirm the helper has no empty-item check. I did not run the program.

## Environment
C and C++ toolchain (gcc and g++ 14.2.0, cmake 3.31.6) on Linux inside a container (Debian).