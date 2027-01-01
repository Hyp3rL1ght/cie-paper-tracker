"""Write launcher diagnostics even when redirected to a legacy code page."""

import sys


def report(message, *, error=False):
    stream = sys.stderr if error else sys.stdout
    try:
        print(message, file=stream, flush=True)
    except UnicodeEncodeError as exc:
        escaped = message.encode(exc.encoding, "backslashreplace").decode(exc.encoding)
        print(escaped, file=stream, flush=True)
