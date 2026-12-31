"""What of a run may be published: the answer and the marks, with every path from this computer taken out."""

import re

KEPT = (
    "case kit run score lesson passed verdict notes model effort max_usd tools models_used one_model usd tokens "
    "minutes ended refused agent_version kit_commit kit_changed date"
).split()
COUNTED = ("outside", "searched_images")  # lists that hold commands, addresses and paths: only how many

# Wherever the folder was, a cited page is named from the archive on.
BEFORE_ARCHIVE = re.compile(
    r"(?<![\w.\-])(?:file://)?~?/[^\n\"']*?/(?=archive/(?:images/|indexes/|catalogue/|README\.txt))"
)
# A path may hold spaces, so nothing after its start on that line can be trusted.
PATH = re.compile(
    r"(?:file://|\\\\|(?<![A-Za-z])[A-Za-z]:[\\/]|(?<![\w.\-/])(?:~(?!\d)[\w.-]*)?/(?=[\w.~])"
    r"|(?<![\w-])(?:\.\./)+|(?<![\w-])(?:Users|home)[\\/]).*"
)


def _text(text, work):
    for folder in (str(work.resolve()), str(work), str(work.resolve()).replace("/private/", "/", 1)):
        text = text.replace(folder + "/", "")
    return PATH.sub("[path]", BEFORE_ARCHIVE.sub("", text))


def clean(value, work):
    """The same value with paths inside `work` made relative and every other path gone."""
    if isinstance(value, str):
        return _text(value, work)
    if isinstance(value, list):
        return [clean(v, work) for v in value]
    if isinstance(value, dict):
        return {clean(k, work): clean(v, work) for k, v in value.items()}
    return value


def marks(report, work):
    kept = {k: clean(report[k], work) for k in KEPT if k in report}
    kept.update({k: len(report[k]) if isinstance(report[k], list) else report[k] for k in COUNTED if k in report})
    return kept
