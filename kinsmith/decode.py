"""The one way the bytes of a file are read as text: by the importer, by `save` and by search.

A reading is sure when the file is UTF-8 or UTF-16, or keeps to the character set that it or its sender names, or holds
nothing but ASCII words and signs. Anything else is a guess: what is found in a guess is there, and what is not found
may be there all the same.
"""

import codecs
import re

from .case import require

# The character sets files and pages really use. Some others Python knows take minutes over a large page.
CHARSETS = {"ascii", "utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "mac-roman", "mac-cyrillic"}
CHARSETS |= {f"iso8859-{n}" for n in range(1, 17)} | {f"cp{n}" for n in (*range(1250, 1259), 437, 850, 852, 866, 874)}
CHARSETS |= {"koi8-r", "koi8-u", "shift_jis", "cp932", "euc_jp", "iso2022_jp", "euc_kr", "cp949", "big5", "cp950"}
CHARSETS |= {"big5hkscs", "gb2312", "gbk", "gb18030"}
# What a GEDCOM file writes behind CHAR.
GEDCOM = {"ANSI": "cp1252", "ASCII": "cp1252", "WINDOWS-1252": "cp1252", "CP1252": "cp1252", "IBMPC": "cp437"}
GUESS = b"\xa0\n"  # what a file of words begins with when the page it was taken from could only be guessed at
CONTROLS = re.compile(r"[\x00-\x08\x0e-\x1a\x1c-\x1f]")
# The soft hyphen and the marks of no width: they stand inside a word and cannot be seen.
UNSEEN = "\u00ad\u200b\u200c\u200d\u200e\u200f\u2060\ufeff"


def declared(data, content_type=""):
    """The character set that the headers, or else the page itself, name. "" when neither names a known one."""
    pattern = r"charset=[\"']?([\w-]+)"
    named = re.search(pattern, content_type) or re.search(pattern, data[:4096].decode("ascii", errors="replace"))
    try:
        found = codecs.lookup(named[1]).name if named else ""
    except (LookupError, ValueError):
        return ""
    return found if found in CHARSETS else ""


def gedcom_charset(data):
    """The character set a GEDCOM file is to be read by."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    if data[:2] in (b"0\x00", b"\x000"):
        return "utf-16-le" if data[:1] == b"0" else "utf-16-be"
    said = re.search(rb"[\r\n][ \t]*1 +CHAR +([^\r\n]*)", data[:65536])
    name = said[1].decode("ascii", errors="replace").strip().upper() if said else ""
    require(
        name != "ANSEL", "This file uses the old ANSEL character set. Export it again as UTF-8 from the same program"
    )
    return GEDCOM.get(name, "utf-8-sig")


def _wide(data):
    """Which UTF-16 this is, or "". Without a mark it shows by the empty half of every space and line end."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    sample = data[:65536]
    even, odd = sample[::2].count(0), sample[1::2].count(0)
    if max(even, odd) * 100 <= len(sample) or min(even, odd) * 10 > max(even, odd):
        return ""
    return "utf-16-le" if odd > even else "utf-16-be"


def _hides_nothing(text):
    """Whether a guess can have lost no word: beyond ASCII it has no letter, and no sign inside a word."""
    others = set(re.findall(r"[^\x00-\x7f]", text))
    inside = r"[A-Za-z][^\x00-\x7f\xa0\u2018\u2019\u2013\u2014\u2026]+[A-Za-z]"  # not an apostrophe or a dash
    return not any(c.isalpha() for c in others) and not re.search(inside, text)


def decode(data, charset=""):
    """(the text, whether that is sure), or (None, False) for what cannot be read as text at all.

    `charset` is the one that the file or its sender names. UTF-8 that holds more than ASCII comes before it: such
    bytes are no accident, and pages are often labelled wrongly.
    """
    wide = _wide(data)
    named = [wide] if wide else [*([] if data.isascii() else ["utf-8-sig"]), *filter(None, [charset]), "utf-8-sig"]
    for codec in named:
        try:
            return data.decode(codec), True
        except (UnicodeError, LookupError):
            pass
    if wide:
        return None, False
    text = data.decode("utf-8", errors="replace")
    bad = text.count("\ufffd")
    if bad < len(re.findall(r"[^\x00-\x7f]", text)) - bad:  # mostly UTF-8 with a little of it broken
        return text, False
    try:
        text = data.decode("cp1252")
    except UnicodeError:
        return None, False
    return text, not data.startswith(GUESS) and _hides_nothing(text)
