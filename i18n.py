"""Korean or English text for the request being served."""

import threading

current = threading.local()


def use(language):
    current.language = "en" if language == "en" else "ko"


def lang():
    return getattr(current, "language", "ko")


class Text(str):
    """Text in one language that remembers both, so it can be stored now and shown later in either."""


def t(ko, en):
    text = Text(en if lang() == "en" else ko)
    text.pair = (ko, en)
    return text


def pair(text):
    """(Korean, English) of a text from t() or of an error raised with one. Other text is the same in both."""
    if isinstance(text, BaseException):
        text = text.args[0] if text.args and isinstance(text.args[0], Text) else str(text)
    return getattr(text, "pair", (text, text))
