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
of the manual), from another user on the same computer, or by a maker's library loaded from
somewhere other than where its installer puts it or the path in `PYSCOPEGUI_PS2000` or
`PYSCOPEGUI_PS2000A`.
