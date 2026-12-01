# Getting the ABI tags makes the whole list before it gives me the first one

## What happens now
When I ask for the ABI tags from this project, the answer is handed back as one finished list. The whole list is built first, and only then can I look at it. Because of that I cannot stop early after the first tag that fits, and a full list is created every single time I ask. The other tag helpers in the same file already give their results one at a time; only the two ABI helpers wait until everything is ready.

## What should happen
The ABI tags should come to me one at a time, so I can take the first one that fits and stop. Wherever a full list is truly needed, the project can gather the tags into a list at that point. The ABI values themselves stay exactly the same.

## About this project
This project is a library that works with Python packages. It helps other tools read and compare package names, versions, requirements, markers, and the tags that say which systems and Python builds a package can run on. The ABI tags describe which Python builds an extension module can load, so getting them right and getting them quickly matters to the tools that use this library.

## Problem this solves
I only need the first ABI tag that matches, because I stop searching as soon as I find one. Today I must wait for the entire list to be built before I can use even the first entry, which is wasted work in a step that runs again and again.

## What changed
The two ABI helpers now give their results one at a time instead of as a finished list. The tag code that needs a full list gathers the tags into a list where it needs one, and adds the extra "none" entry there. The ABI values that come out are unchanged, so nothing I rely on today breaks. The matching checks in the tests now gather the result into a list before comparing, so the checks still pass.

## Impact
Ease of use and speed: less work when only the first tag is needed, and no thrown-away list.

## User experience
Before: I ask for the ABI tags and the library builds the whole list before returning anything, so even the first tag is delayed. After: I ask for the ABI tags and the first one is ready right away, so I can use it and stop.

## Hints
- /workspace/src/packaging/tags.py
- /workspace/tests/test_tags.py