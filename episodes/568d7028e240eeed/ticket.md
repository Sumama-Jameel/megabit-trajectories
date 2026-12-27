# No easy way to check if two JSON values are the same

## What happens now
I have two JSON values and I want to know if they are the same. The library has no ready-made way to do that. It can read JSON, print JSON, and build new JSON, but asking it "are these two values equal?" is not supported. I have to write my own checking code, and that is easy to get wrong for nested values.

## What should happen
The library gives me a new function called CJSON_Compare. It takes two JSON values and tells me whether they are the same.

## About this project
cJSON is a small library for programs that need to read, change, and write JSON data. It is written in C and used by many programs that handle JSON text.

## Problem this solves
When I need to check that two pieces of JSON match, I have no ready-made answer from the library. I end up writing my own comparison, which takes extra work and can miss cases.

## What changed
The library now offers CJSON_Compare as a public function. Anyone using the library can hand it two JSON values and get a direct answer about whether they are equal.

## Impact
Correctness and ease of use. Users get a reliable answer from the library instead of hand-written checks that can have mistakes.

## User experience
Before: I had to walk through both JSON values myself and compare every part, then guess if I covered all cases. After: I call CJSON_Compare with my two values and it answers whether they are the same.

## What I ran
I did not run any build or test commands. I only looked at the library's published list of functions to confirm that no comparison function is offered today.

## Environment
C and C++ toolchain (gcc 14.2.0, cmake 3.31.6) on Linux inside a container.