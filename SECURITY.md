# Security policy

## Reporting a vulnerability

Please report it privately rather than in a public issue:
**[report a vulnerability](https://github.com/davhodg/pyscopegui/security/advisories/new)**,
which is also under the repository's *Security* tab.

Say what you found, how to make it happen, and which version or commit you
were running -- *Help > About pyscopegui* has a box to copy that from.

Every report is read and answered as soon as possible. The fix and the
advisory are published together, and you are credited in the advisory unless
you would rather not be.

## Versions that get fixes

The latest release and `master`. Older releases are not patched: upgrading
is the fix.

## What to report

A way for someone else to run code, read or write files, or go online through pyscopegui
without your say: from a file meant to be data (`settings.json`, `layout.json`, a CSV or a page
of the manual), from another user on the same computer, or by an instrument maker's library
loaded from somewhere pyscopegui does not mean to look.

pyscopegui goes online only when asked: *Help > Check for updates*, and opening a web page you
chose.

It sends and receives over UDP multicast when you have a decoded CAN bus sent on to pycangui, or
open the *pycangui signals* instrument. That stays on this computer unless you choose *Local
network* in *Tools > Settings > UDP multicast*. Then every computer on the same network segment
can hear the frames, and can send signals in. *Off* stops it altogether.

It also talks to a scope that is on the network, at the address you give.

Any other use of the network is a fault to report.

Scripts run from *File > Run script...* or with `--run`, and the Python Console, are code, and run
as code: that is by design.
