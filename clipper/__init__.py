"""The bot. Runs as `python -m clipper.<module>`.

The repo is public, so its job logs are public too. Everything the bot prints goes through a filter
that hides email addresses (Upload-Post puts the owner's address in its replies).
"""
import re
import sys

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def hide_emails(text):
    return _EMAIL.sub("[email hidden]", text)


class _Private:
    def __init__(self, stream):
        self._stream = stream

    def write(self, text):
        self._stream.write(hide_emails(text) if isinstance(text, str) else text)
        return len(text)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def __getattr__(self, name):
        return getattr(self._stream, name)


if not isinstance(sys.stdout, _Private):
    sys.stdout, sys.stderr = _Private(sys.stdout), _Private(sys.stderr)
