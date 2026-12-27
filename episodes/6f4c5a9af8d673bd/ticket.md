# Colored text comes out scrambled when I write into a plain character buffer

## What happens now
When I ask the library to write a styled value straight into a plain character buffer, the color and emphasis markers are put into the buffer, but the value itself is then written on top of the very beginning of that buffer. The end result is broken output: the markers get covered or mixed into the middle of the text, and the marker that turns color off ends up in the wrong spot. The same value written into an output stream comes out fine, so the problem only shows up with the plain buffer style of writing.

## What should happen
The markers and the value are written one after another, in the right order, into the buffer.
Colored text written into a plain character buffer matches colored text written into a stream.
The marker that turns color off comes after the value, not before or inside it.

## About this project
{fmt} is an open-source formatting library for C++ that offers a fast and safe replacement for the old C printing functions and for C++ iostreams. It also includes a color support part that can wrap a value in terminal color and emphasis markers.

## Problem this solves
I cannot get correct colored text when I ask the library to write directly into a character buffer of my own. Today I have to switch to a stream or a growable output just to get the colors right.

## What changed
Writing a styled value into a plain character buffer now keeps the markers and the value in the correct order, and the color-off marker goes after the value. Everything written into a stream or a growable output stays exactly as it was.

## Impact
Correctness of colored output when writing into a plain buffer. Speed and ease of use are unchanged.

## User experience
Before: a program that writes a styled value into a character buffer printed broken markers with the text written over them, so the terminal showed nonsense. After: that same program prints the value with its colors intact and everything after it stays where it belongs.

## What I ran
I did not run any commands. I only looked at the color support header and the compile-time formatting header to check the names I mention here.

## Environment
Linux inside a container, c++ (Debian 14.2.0-19) 14.2.0, cmake 3.31.6.