# HTTPie does not start on Python 3

## What happens now

HTTPie only works on Python 2 today. On a machine running Python 3 the program stops
with an error as soon as it starts, before it can print anything: it looks for the
address-splitting tool inside Python 2's own old module, walks the request headers with
a call that only exists in Python 2, and writes its output in a way Python 3 rejects.
The colours list in the pretty-printing part is built from a dictionary view, which is
also Python 2 only. The supported-versions list in setup.py names only 2.6 and 2.7, with
the Python 3 entries sitting there as notes, and the README says nothing about Python 3.

## What should happen

If I run HTTPie on Python 3, it should start and print the request and the response with
the same colours and the same wording I get on Python 2. It should keep working the same
way on Python 2 as well. The list of supported versions in setup.py, the versions the
project checks in its continuous-integration setup, and the README should all say that
Python 2.6 and above works, Python 3 included.

## About this project

HTTPie is a small command-line tool for talking to web servers. You type a web address
and it prints the request you are sending and the answer you get back, with the parts
coloured so you can read them quickly. It is meant for developers and for anyone who
wants to see what happens under the hood when a page or an API is called.

## Problem this solves

Right now anyone whose computer runs Python 3 cannot use the tool at all, because the
first thing it does fails. Many people no longer have Python 2 available, so the tool is
closed to them unless it runs on Python 3 as well.

## What changed

The program now starts on Python 3 and prints requests and responses there, with the
same colours and the same text as before. The way it reads addresses, headers and
responses no longer depends on parts that only exist in Python 2, and the output is
written in a form both Python 2 and Python 3 accept. The supported-versions list in
setup.py now names 2.6, 2.7, 3.1, 3.2 and 3.3 instead of hiding the Python 3 entries in
a note, and the Python 3 entries in the continuous-integration setup are switched on
rather than commented out. The README now lists Python 2.6 and above, including Python 3,
in its requirements. Nothing visible was removed: on Python 2 the output stays the same.

## Impact

Compatibility and packaging information. Nothing about speed or memory changes, and the
printed output on Python 2 stays identical.

## User experience

Today I install the tool on a laptop with Python 3 and type the command for any address;
it exits right away with an error and I never see the request or the response. After
this, I type the same command and get the coloured request and response, and the README
tells me which Python versions are supported, so I know the tool works on the Python I
already have.

## Hints

- /workspace/httpie/__main__.py
- /workspace/httpie/pretty.py
- /workspace/tests/tests.py
- /workspace/setup.py
- /workspace/.travis.yml
- /workspace/README.rst
