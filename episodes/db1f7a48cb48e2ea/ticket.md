# Stripping spaces and comments can run past the end of the text

## What happens now
The space-and-comment stripping step does not stop safely at the end of the text. If a quoted string ends with a backslash, or a comment is never closed, the routine keeps reading and writing past the end of the text I gave it. It picks up characters that are not part of my text and can write over memory that belongs to something else.

## What should happen
- The stripping of spaces, tabs, carriage returns, line feeds and comments stays inside the text I hand over.
- It stops at the end of the text and never reads or writes outside it.
- Quoted string contents are kept as they are.
- Everything else in the text comes back unchanged.

## About this project
This is a small C library for working with JSON text. It turns text into a tree of items, prints the tree back out as text, and has helpers for tidying a text buffer, such as removing extra spaces and comments before the text is used.

## Problem this solves
When my text ends with a backslash inside a quote, or has a comment that is never closed, the library walks off the end of my buffer. That can corrupt data around it or crash my program, so I cannot trust it with text I do not fully control.

## What changed
The whitespace and comment stripping now stops at the end of the text. It never reads or writes outside the buffer the caller passed in, quoted string contents are left alone, and the rest of the text comes back exactly as it was.

## Impact
Correctness and safety of how the library behaves on text input.

## User experience
Before, text that ends with a backslash inside a quote, or a comment that is never closed, could damage memory around my buffer and give a mangled result. Now the same input is handled, and the text outside the parts that were removed stays the same.

## What I ran
I only looked at the source of the stripping routine and its declaration in the header. I did not build or run the program.

## Environment
Linux inside a container, cc (Debian 14.2.0-19), cmake 3.31.6, c++ (Debian 14.2.0-19).