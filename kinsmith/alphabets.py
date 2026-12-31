"""A name in Cyrillic or Greek letters, and the ways it is written in Latin ones.

Letters are matched one name at a time against every usual spelling, so that English, French, German and library
ways of writing all find it, even mixed. It is used to keep living people private, so it errs towards a match.
"""

import re
from functools import lru_cache

# Each letter as it reads once lower-cased and stripped of accents (so й is и, and ё is е), then its spellings.
# A pair of letters is read before a single one. An empty spelling means the letter may be left out.
SPELLINGS = """
а a
б b
в v w f ff
г g h gh
ґ g
д d
е e ye je ie yo jo io o
є ye ie je e
ж zh j z sch sh
з z s
и i y j ee yi
і i y yi ji
к k c q
л l ll
м m mm
н n nn
о o oh
п p
р r rr
с s ss c
т t tt
у u ou oo w
ф f ph ff v
х kh h ch x
ц ts tz c z cz
ч ch tch c tsch cz tsh
ш sh sch ch s sz
щ shch sch shtch chtch schtsch stch szcz sht sc
ъ a u -
ы y i
ь y i j -
э e
ю yu iu ju u iou you
я ya ia ja a
ђ dj d
ј j y i
љ lj ly l
њ nj ny n
ћ c ch tj tch
џ dz dzh j
ѕ dz
ии ii iy yi y i ij yj yy ji jj
ыи yy y yj i ij yi
ая aya aia aja aa a
кс x ks
дж j dj dzh dzj g dz dsch

α a
β v b
γ g y gh j
δ d dh th
ε e
ζ z
η i e ee y
θ th t
ι i y j
κ k c
λ l ll
μ m mm
ν n nn
ξ x ks
ο o
π p pp
ρ r rh rr
σ s ss
τ t tt
υ y u i v f
φ f ph
χ ch h kh x
ψ ps
ω o
ου ou u oo
μπ b mp mb
ντ d nt nd
γκ g gk nk ng
γγ ng g gg
γι gi yi y g j i
ει ei i y
οι oi i y
αι ai e ae
ευ eu ev ef
αυ au av af
τσ ts tz c
τζ tz j dz
"""
LATIN = {
    letters: ["" if x == "-" else x for x in spellings]
    for letters, *spellings in filter(None, map(str.split, SPELLINGS.splitlines()))
}


def foreign(word):
    """Whether this holds a Greek or a Cyrillic letter."""
    return not word.isascii() and any("\u0370" <= c <= "\u052f" for c in word)


def _letters(word):
    """The word cut into what the table knows: pairs first, then single characters."""
    place = 0
    while place < len(word):
        size = 2 if word[place : place + 2] in LATIN else 1
        yield word[place : place + size]
        place += size


@lru_cache(maxsize=4096)
def _choices(word):
    """For each letter, or pair read as one, the ways it is written. A letter not in the table writes itself."""
    return tuple(tuple(LATIN.get(x, (x,))) for x in _letters(word))


def _ends(word, text, starts):
    """The places in the text where a spelling of the word can end, having begun at one of the starts.

    A table of places reached, filled one letter at a time. However many ways the letters could be split between
    them, a place is looked at once for each letter, so the time grows with the lengths and no faster.
    """
    for spellings in _choices(word):
        starts = {at + len(s) for at in starts for s in spellings if text.startswith(s, at)}
        if not starts:
            break
    return starts


def same(one, two):
    """Whether two words, lower-cased and without accents, are one name, in whichever alphabet each is written."""
    if one == two:
        return True
    if foreign(one) == foreign(two):
        return False
    other, latin = (one, two) if foreign(one) else (two, one)
    if len(other) == len(latin) == 1:  # an initial is the first letter of any way of writing it
        return any(spelling.startswith(latin) for spelling in LATIN.get(other, ()))
    return len(other) <= 40 and len(latin) in _ends(other, latin, {0})


def run_together(one, two, text):
    """Whether these two words stand joined in the other alphabet, as in an address."""
    if max(len(one), len(two)) > 40:
        return False
    if not (foreign(one) or foreign(two)):
        runs = [] if text.isascii() else re.findall("[\u0370-\u052f]+", text)
        return any(same(one, run[:n]) and same(two, run[n:]) for run in runs for n in range(1, len(run)))
    return bool(_ends(two, text, _ends(one, text, range(len(text) + 1))))
