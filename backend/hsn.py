"""The official GST HSN / SAC directory: import, and item-name suggestions.

Source: datasets/hsn/HSN_SAC.xlsx, the GST portal's own download
(tutorial.gst.gov.in, updated 2026-09-25): sheet HSN_MSTR (goods; 2/4/6/8-digit
codes) and SAC_MSTR (services).

Suggestions match what OCR read for an item ("main") against each code's
*name*, not its full legal text. The 4-digit headings carry the real item
names ("1005 MAIZE (CORN)"); the long descriptions are full of incidental
words that would otherwise outrank the right answer, and the 6/8-digit lines
are often just "OTHER" or "SEED". So a code's name is its heading's leading
phrase, plus what the line itself adds when that isn't generic
("MAIZE (CORN) - SEED").

String similarity alone can't tell that an OCR'd "main" is maize rather than
"marine" or "manioc", so a short curated list of the major agri commodities
(datasets/hsn/major_items.csv: name, HSN code, Indian trade names such as
"makka" or "sarson") ranks above the directory. Every code in it is checked
against the official workbook by the tests.

Run `python -m backend.hsn` to import (idempotent).
"""

from __future__ import annotations

import csv
import os
import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz, process
from sqlalchemy.orm import Session

from backend import crud, models

DATASET_DIRECTORY = Path(__file__).resolve().parent.parent / "datasets" / "hsn"
DEFAULT_WORKBOOK = DATASET_DIRECTORY / "HSN_SAC.xlsx"
MAJOR_ITEMS_FILE = DATASET_DIRECTORY / "major_items.csv"

_SHEETS = (("HSN_MSTR", "HSN"), ("SAC_MSTR", "SAC"))

_STOPWORDS = frozenset(
    "a an and or of the its not whether other others in on for with than to by from as "
    "including such like".split()
)

# Pack sizes, units and packing printed in item names ("Guar Split-80Kg").
_UNIT_WORDS = frozenset("kg kgs qtl mt ltr nos pcs bale bales".split())

# A query word counts as matching a name word from this similarity (0-100,
# see _word_similarity).
_WORD_MATCH_CUTOFF = 60

# Words a tariff line adds to its heading ("main frame" in "Automatic data
# processing machines - large or main frame computers") say less about what
# the item *is* than the heading's own words.
_SUB_LINE_WEIGHT = 0.8

# The HSN chapters this business trades in rank above look-alikes elsewhere
# in the tariff: an OCR'd "main" is far likelier maize (10) than "man-made
# filaments" (54). Default: dairy, vegetables and pulses, fruit and nuts,
# spices, cereals, milling products, oilseeds, gums, oils, sugar, oil-cake
# and fodder, cotton. Comma-separated 2-digit chapters; empty disables.
PRIORITY_CHAPTERS = frozenset(
    chapter.strip()
    for chapter in os.getenv("HSN_PRIORITY_CHAPTERS", "04,07,08,09,10,11,12,13,15,17,23,52").split(",")
    if chapter.strip()
)

# Priors multiply the match score, so they settle close calls without
# lifting a poor match over a good one: this company's reviewer-confirmed
# items, then the major commodities, then the priority chapters.
_LEARNED_WEIGHT = 1.4
_MAJOR_WEIGHT = 1.3
_PRIORITY_WEIGHT = 1.15

# A code under the HSN printed on the same line is strong evidence on its own.
_PRINTED_HSN_BOOST = 50
_EXACT_HSN_BOOST = 5
_HEADING_BOOST = 3


def normalize_code(raw) -> str:
    """The workbook's code as a string of digits.

    A few HSN cells lost their leading zero ("30559" for 030559) or carry a
    space ("2307 00"); HSN codes always have an even number of digits.
    """
    code = "".join(ch for ch in str(raw) if ch.isdigit())
    return f"0{code}" if len(code) % 2 else code


def read_workbook(path: Path = DEFAULT_WORKBOOK) -> list[tuple[str, str, str]]:
    """(code, description, kind) rows from the GST workbook."""
    import openpyxl

    workbook = openpyxl.load_workbook(path, read_only=True)
    rows: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    try:
        for sheet_name, kind in _SHEETS:
            if sheet_name not in workbook.sheetnames:
                continue
            for row in workbook[sheet_name].iter_rows(min_row=2, values_only=True):
                if not row or len(row) < 2 or row[0] is None:
                    continue
                description = row[1]
                if not isinstance(description, str):
                    # One cell was typed as a formula ("=--- LUNGI").
                    description = getattr(description, "text", None)
                    if not isinstance(description, str):
                        continue
                    description = description.lstrip("=").strip(" -")
                description = " ".join(description.split())
                code = normalize_code(row[0])
                if not code or not description or code in seen:
                    continue
                seen.add(code)
                rows.append((code, description, kind))
    finally:
        workbook.close()
    return rows


def import_directory(db: Session, path: Path = DEFAULT_WORKBOOK, force: bool = False) -> int:
    """Load the workbook into hsn_codes. Skips if already loaded, unless forced."""
    if db.query(models.HsnCode).first() is not None and not force:
        return 0
    if force:
        db.query(models.HsnCode).delete()
    rows = read_workbook(path)
    db.bulk_save_objects(
        [models.HsnCode(code=code, description=description, kind=kind) for code, description, kind in rows]
    )
    db.commit()
    reset_index()
    return len(rows)


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------


def _words(text: str) -> list[str]:
    """Alphabetic words worth matching on, in order, without repeats."""
    words = re.findall(r"[a-z]+", text.lower())
    return list(dict.fromkeys(word for word in words if word not in _STOPWORDS and len(word) > 1))


def _query_words(text: str) -> list[str]:
    # Tokens with digits ("80kg", "50") are pack sizes, not the item.
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return list(
        dict.fromkeys(
            token for token in tokens
            if token.isalpha() and len(token) > 1 and token not in _STOPWORDS and token not in _UNIT_WORDS
        )
    )


def _leading_phrase(description: str) -> str:
    """Text up to the first comma or semicolon outside brackets:
    "SOYA-BEAN OIL AND ITS FRACTIONS, WHETHER OR NOT..." -> "SOYA-BEAN OIL AND ITS FRACTIONS"."""
    depth = 0
    for position, char in enumerate(description):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(depth - 1, 0)
        elif char in ",;" and depth == 0:
            return description[:position].strip(" :.-")
    return description.strip(" :.-")


def _strip_prefix(text: str, prefix: str) -> str:
    """`text` without a leading copy of `prefix`, ignoring spacing and
    punctuation (tariff lines often repeat their heading: "WHEAT AND MESLIN
    DURUM WHEAT : OTHER"). Unchanged if it doesn't start with it."""
    wanted = [char for char in prefix.upper() if char.isalnum()]
    matched = 0
    position = 0
    while matched < len(wanted) and position < len(text):
        char = text[position].upper()
        position += 1
        if not char.isalnum():
            continue
        if char != wanted[matched]:
            return text
        matched += 1
    return text[position:] if wanted and matched == len(wanted) else text


def _is_generic(phrase: str) -> bool:
    return not _words(phrase) or phrase.strip().upper().startswith("OTHER")


def _own_name(description: str, heading: str | None, heading_description: str | None) -> str:
    """What a code adds to its heading: "SEED" under MAIZE (CORN), or "" when
    it's just "OTHER" or a repeat of the heading."""
    # Some rows carry their chapter first: "COFFEE, TEA, MATE AND SPICES~Coffee...".
    own = description.rsplit("~", 1)[-1]
    for prefix in (heading_description, heading):
        if prefix:
            own = _strip_prefix(own, prefix)
    # "DURUM WHEAT : OTHER" is "OTHER" under "DURUM WHEAT".
    parts = [_leading_phrase(part) for part in own.split(":")]
    return " - ".join(part for part in parts if not _is_generic(part))


# --------------------------------------------------------------------------
# Index
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Entry:
    code: str
    kind: str
    name: str
    description: str
    # Words of the heading (or of the whole name, for headings and services)
    # and the words the tariff line adds to it.
    heading_words: tuple[str, ...]
    line_words: tuple[str, ...]


@dataclass
class _Index:
    entries: list[_Entry]
    vocabulary: list[str]
    by_word: dict[str, list[int]]


_index: _Index | None = None
# The review UI asks for every item row at once; build the index once.
_index_lock = threading.Lock()


def reset_index() -> None:
    global _index
    with _index_lock:
        _index = None


def _build_index(db: Session) -> _Index:
    rows = db.query(models.HsnCode.code, models.HsnCode.description, models.HsnCode.kind).all()
    heading_descriptions = {
        code: description.rsplit("~", 1)[-1]
        for code, description, kind in rows
        if kind == "HSN" and len(code) == 4
    }

    entries: list[_Entry] = []
    for code, description, kind in rows:
        if kind == "HSN" and len(code) <= 2:
            continue  # chapters ("LIVE ANIMALS") are too broad to be an item
        if kind == "HSN" and len(code) > 4 and code[:4] in heading_descriptions:
            heading_description = heading_descriptions[code[:4]]
            heading = _leading_phrase(heading_description)
            own = _own_name(description, heading, heading_description)
        else:
            heading = _own_name(description, None, None) or _leading_phrase(description)
            own = ""
        heading_words = tuple(_words(heading))
        line_words = tuple(word for word in _words(own) if word not in heading_words)
        if heading_words or line_words:
            entries.append(
                _Entry(
                    code=code,
                    kind=kind,
                    name=f"{heading} - {own}" if own else heading,
                    description=description,
                    heading_words=heading_words,
                    line_words=line_words,
                )
            )

    by_word: dict[str, list[int]] = {}
    for position, entry in enumerate(entries):
        for word in entry.heading_words + entry.line_words:
            by_word.setdefault(word, []).append(position)

    return _Index(entries=entries, vocabulary=list(by_word), by_word=by_word)


def _get_index(db: Session) -> _Index:
    global _index
    with _index_lock:
        if _index is None:
            _index = _build_index(db)
        return _index


# --------------------------------------------------------------------------
# Suggestions
# --------------------------------------------------------------------------


def _name_score(
    query_words: list[str],
    heading_words: tuple[str, ...],
    line_words: tuple[str, ...],
    similarity,
) -> float:
    """0-100: how well a name matches the query, word by word.

    Mostly: how well each query word is matched (a line word counts for
    less than a heading word). Partly: how much of the name the query
    accounts for, so "Maize (corn)" beats a long name that merely contains
    a matching word.
    """
    weighted = [(word, 1.0) for word in heading_words] + [(word, _SUB_LINE_WEIGHT) for word in line_words]
    if not query_words or not weighted:
        return 0.0
    query_coverage = sum(
        max(similarity(query_word, word) * weight for word, weight in weighted)
        for query_word in query_words
    ) / len(query_words)
    name_coverage = sum(
        max(similarity(query_word, word) for query_word in query_words) * weight
        for word, weight in weighted
    ) / sum(weight for _, weight in weighted)
    return 0.75 * query_coverage + 0.25 * name_coverage


def _display(name: str) -> str:
    return name[:1].upper() + name[1:].lower()


def suggest_items(db: Session, query: str, hsn: str | None = None, limit: int = 8) -> list[dict]:
    """Known items similar to `query`, best first, each with its HSN code.

    Sources ("source" in each result): "confirmed" - this company's
    reviewer-confirmed items (field "item" in master_values, HSN in
    entity_name); "major" - the curated major commodities; "hsn" / "sac" -
    the GST directory. `hsn` is the code printed on the same line, if any.
    """
    index = _get_index(db)
    query_words = _query_words(query or "")
    printed_hsn = "".join(ch for ch in (hsn or "") if ch.isdigit())
    if len(printed_hsn) < 4:
        printed_hsn = ""  # a chapter alone says too little to rank on

    # For each query word, the vocabulary words that resemble it: a cheap
    # first pass, then the full word similarity on what it keeps.
    similar: dict[str, dict[str, float]] = {}
    for query_word in query_words:
        similar[query_word] = {}
        for word, _, _ in process.extract(
            query_word, index.vocabulary, scorer=fuzz.ratio, score_cutoff=45, limit=150
        ):
            score = _word_similarity(query_word, word)
            if score:
                similar[query_word][word] = score

    def directory_similarity(query_word: str, word: str) -> float:
        return similar[query_word].get(word, 0.0)

    candidates: set[int] = set()
    for matches in similar.values():
        for word in matches:
            candidates.update(index.by_word[word])
    if printed_hsn:
        candidates.update(
            position for position, entry in enumerate(index.entries)
            if entry.code.startswith(printed_hsn[:4])
        )

    def under_printed_hsn(code: str | None) -> bool:
        return bool(printed_hsn and code and (code.startswith(printed_hsn) or printed_hsn.startswith(code)))

    # (rank, suggestion): "score" in a suggestion is how well its name
    # matches what was read; the rank adds the priors and the printed HSN.
    ranked: list[tuple[float, dict]] = []

    for position in candidates:
        entry = index.entries[position]
        match = _name_score(query_words, entry.heading_words, entry.line_words, directory_similarity)
        rank = match
        if entry.kind == "HSN" and entry.code[:2] in PRIORITY_CHAPTERS:
            rank *= _PRIORITY_WEIGHT
        if len(entry.code) == 4:
            rank += _HEADING_BOOST
        if under_printed_hsn(entry.code):
            rank += _PRINTED_HSN_BOOST + (_EXACT_HSN_BOOST if entry.code == printed_hsn else 0)
        ranked.append(
            (
                rank,
                {
                    "name": _display(entry.name),
                    "description": entry.description,
                    "hsn_code": entry.code,
                    "source": entry.kind.lower(),
                    "score": match,
                },
            )
        )

    def add_listed(name: str, variants: list[str], hsn_code: str | None, source: str, weight: float) -> None:
        match = max(
            _name_score(query_words, tuple(_words(variant)), (), _word_similarity)
            for variant in variants
        )
        if query_words and match < _WORD_MATCH_CUTOFF:
            return
        if not query_words and not under_printed_hsn(hsn_code):
            return
        # With nothing typed, the ones under the printed HSN still lead.
        rank = (match or _WORD_MATCH_CUTOFF) * weight
        if under_printed_hsn(hsn_code):
            rank += _PRINTED_HSN_BOOST
        ranked.append(
            (rank, {"name": name, "description": name, "hsn_code": hsn_code, "source": source, "score": match})
        )

    for item in load_major_items():
        add_listed(item.name, [item.name, *item.aliases], item.hsn_code, "major", _MAJOR_WEIGHT)

    for learned in crud.get_master_values_for_field(db, "item"):
        add_listed(learned.value, [learned.value], learned.entity_name, "confirmed", _LEARNED_WEIGHT)

    # Best first; on a tie the broader code, which is what invoices usually print.
    ranked.sort(key=lambda pair: (-pair[0], len(pair[1]["hsn_code"] or "")))

    # One entry per name - many tariff lines under a heading share it - and
    # no directory entry repeating a code already offered by a better name.
    suggestions: list[dict] = []
    seen_names: set[str] = set()
    seen_codes: set[str] = set()
    for rank, suggestion in ranked:
        if rank <= 0 or len(suggestions) == limit:
            break
        name = suggestion["name"].lower()
        in_directory = suggestion["source"] in ("hsn", "sac")
        if name in seen_names or (in_directory and suggestion["hsn_code"] in seen_codes):
            continue
        seen_names.add(name)
        seen_codes.add(suggestion["hsn_code"])
        suggestion["score"] = round(suggestion["score"], 1)
        suggestions.append(suggestion)
    return suggestions


def _word_similarity(query_word: str, word: str) -> float:
    """0-100, or 0 below the match cutoff.

    Edit similarity, plus a little for a shared start between words of
    similar length - what an OCR misreading usually keeps ("main" is nearer
    "maize" than "cumin"; "tur" is still not "turmeric").
    """
    score = fuzz.ratio(query_word, word)
    if min(len(query_word), len(word)) >= 0.7 * max(len(query_word), len(word)):
        shared = 0
        for query_char, char in zip(query_word, word):
            if query_char != char:
                break
            shared += 1
        score = min(score + 4 * min(shared, 3), 100.0)
    return score if score >= _WORD_MATCH_CUTOFF else 0.0


@dataclass(frozen=True)
class MajorItem:
    name: str
    hsn_code: str
    aliases: tuple[str, ...]


@lru_cache(maxsize=None)
def load_major_items(path: Path = MAJOR_ITEMS_FILE) -> tuple[MajorItem, ...]:
    if not path.exists():
        return ()
    with path.open(newline="", encoding="utf-8") as handle:
        return tuple(
            MajorItem(
                name=row["name"].strip(),
                hsn_code=row["hsn_code"].strip(),
                aliases=tuple(alias.strip() for alias in (row.get("aliases") or "").split("|") if alias.strip()),
            )
            for row in csv.DictReader(handle)
        )


if __name__ == "__main__":
    from backend.database import Base, SessionLocal, engine

    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        imported = import_directory(session)
        total = session.query(models.HsnCode).count()
        print(f"HSN directory: {imported} rows imported ({total} in database).")
    finally:
        session.close()
