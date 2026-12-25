"""Local lexical ranking and reciprocal rank fusion for repository evidence."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from heapq import nsmallest
from math import log1p
import re
import unicodedata

_WORD = re.compile(r"\w+(?:(?:::|[./\\:-])\w+)*")
_PART = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class RetrievalPolicy:
    k1: float = 1.2
    b: float = 0.75
    smoothing: int = 60
    channel_limit: int = 48
    unit: str = "structural"
    subtokens: bool = True
    depth: int = 1
    anchor_weight: float = 1.0

    def __post_init__(self):
        if not (0 < self.k1 <= 3 and 0 <= self.b <= 1 and 1 <= self.smoothing <= 120
                and 10 <= self.channel_limit <= 64 and 1 <= self.depth <= 2
                and 1 <= self.anchor_weight <= 1.25 and self.unit in {"file", "window", "structural"}):
            raise ValueError("Invalid bounded retrieval policy")


DEFAULT_POLICY = RetrievalPolicy()


def tokens(text: str, *, subtokens: bool = True):
    """Keep folded full terms and add unique source-code components."""
    for match in _WORD.finditer(unicodedata.normalize("NFC", text)):
        word = match.group()
        folded = word.casefold()
        yield folded
        if not subtokens:
            continue
        parts = set()
        for item in _PART.findall(word):
            boundaries = [0]
            for index in range(1, len(item)):
                previous, char = item[index - 1:index + 1]
                following = item[index + 1:index + 2]
                if char.isupper() and (previous.islower() or previous.isdigit()
                        or previous.isupper() and following.islower()):
                    boundaries.append(index)
            boundaries.append(len(item))
            parts.add(item.casefold())
            parts.update(item[start:end].casefold() for start, end in zip(boundaries, boundaries[1:]))
        yield from sorted(parts - {folded})


@dataclass(frozen=True)
class LexicalUnit:
    start: int
    end: int
    counts: Counter
    length: int


def lexical_units(path, lines, symbols, policy, check):
    if not lines:
        return (), False
    by_line = {}
    if policy.unit == "structural":
        # Prefer the innermost declaration. Adjacent portions of an outer
        # declaration become separate ranges, so terms are only counted once.
        for row in symbols:
            line = row.get("definition_line", row["start_line"])
            by_line[line] = max(by_line.get(line, line), row["end_line"])
    width = 256 if policy.unit == "file" else 32
    path_terms = Counter(tokens(path, subtokens=policy.subtokens))
    result = []
    counts = path_terms.copy()
    start = 1
    limited = False
    token_count = 0
    for number, line in enumerate(lines, 1):
        if number % 32 == 1:
            check()
        if number > start and (number - start >= width or number in by_line
                               or (start in by_line and number > by_line[start])):
            if counts:
                result.append(LexicalUnit(start, number - 1, counts, counts.total()))
            start, counts = number, path_terms.copy()
        # Bound parsing of a very long line independently of the exact text channel.
        limit = 4096
        limited |= len(line) > limit
        terms = list(tokens(line[:limit], subtokens=policy.subtokens))
        if token_count + len(terms) > 48_000:
            if counts:
                result.append(LexicalUnit(start, max(start, number - 1), counts, counts.total()))
            return tuple(result), True
        token_count += len(terms)
        counts.update(terms)
    if counts:
        result.append(LexicalUnit(start, len(lines), counts, counts.total()))
    return tuple(result), limited


def rank_bm25(documents, query, policy, check):
    query_terms = set(tokens(query, subtokens=policy.subtokens))
    if not documents or not query_terms:
        return []
    frequency = Counter()
    length = 0
    for index, (_, unit) in enumerate(documents):
        if index % 64 == 0:
            check()
        length += unit.length
        frequency.update(term for term in query_terms if term in unit.counts)
    size = len(documents)
    mean_length = length / size
    idf = {term: log1p((size - count + 0.5) / (count + 0.5)) for term, count in sorted(frequency.items())}

    def scores():
        for index, (path, unit) in enumerate(documents):
            if index % 64 == 0:
                check()
            norm = policy.k1 * (1 - policy.b + policy.b * unit.length / mean_length)
            score = sum(idf_value * count * (policy.k1 + 1) / (count + norm)
                        for term, idf_value in idf.items() if (count := unit.counts.get(term)))
            if score:
                yield path, unit, score

    return nsmallest(policy.channel_limit, scores(), key=lambda row: (-row[2], row[0], row[1].start))


def fuse(channels, policy, anchors=()):
    """One vote per candidate per channel. Keep comparable ranks and raw scores."""
    combined = {}
    for channel, candidates in channels.items():
        seen = set()
        for candidate in candidates:
            key, row, score, reason = candidate
            if key in seen:
                continue
            seen.add(key)
            rank = len(seen)
            current = combined.get(key)
            if current is None:
                current = combined[key] = {**row, "channels": [], "rrf_score": 0.0}
            elif row.get("exact") or row["kind"] == "declaration" and current["kind"] == "occurrence":
                current.update(row)
            path = row["source_evidence"]["path"]
            weight = policy.anchor_weight if channel in {"structure", "graph"} and path in anchors else 1
            current["rrf_score"] += weight / (policy.smoothing + rank)
            current["channels"].append({"backend": channel, "rank": rank, "score": score, "reason": reason})
    return [row for _, row in sorted(combined.items(), key=lambda item: (
        not item[1].get("exact"), not item[1].get("explicit_seed"), -item[1]["rrf_score"], item[0],
    ))]
