"""Lesson search: a small BM25 ranking over every lesson's title and text. No index on disk;
it is built in memory from the content and rebuilt when a lesson file changes."""

from __future__ import annotations

import math
import re
from collections import Counter

from server.content import Content

WORD_RE = re.compile(r"[a-z0-9][a-z0-9_+#.-]*[a-z0-9+#]|[a-z0-9]")
TITLE_WEIGHT = 4  # a word in the title counts as this many words in the text
TITLE_BONUS = 3.0  # added per query word that is (the start of) a title word
K1, B = 1.2, 0.75
STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "it", "for", "on", "with", "how", "what", "do", "i"}


def stem(word: str) -> str:
    """A light plural stemmer: dictionaries -> dictionary, joins -> join, class stays class."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "ches", "shes", "xes", "zes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def words(text: str) -> list[str]:
    """The words of a text for searching: lower case, without common words, plurals reduced (stem)."""
    return [stem(w) for w in WORD_RE.findall(text.lower()) if w not in STOP]


def _plain(markdown: str) -> str:
    """A lesson as plain text: without hidden comments, block markers (:::, --- tests ---) and Markdown symbols."""
    text = re.sub(r"<!--.*?-->", " ", markdown, flags=re.S)
    text = re.sub(r"^:::.*$|^--- *\w+ *---$", " ", text, flags=re.M)
    return re.sub(r"[`*#>|\[\]]", " ", text)  # keep _: it is part of names like project_budget


class LessonSearch:
    """Search over all lessons. It keeps word counts per lesson in memory and ranks with BM25."""

    def __init__(self, content: Content):
        """Empty at first: the counts are built on the first search (see _build)."""
        self.content = content
        self._key: tuple = ()
        self.docs: dict[str, Counter] = {}
        self.lengths: dict[str, int] = {}
        self.texts: dict[str, str] = {}
        self.df: Counter = Counter()
        self.titles: dict[str, set[str]] = {}

    def _build(self) -> None:
        """Count the words of every lesson. Does nothing when no lesson file changed since the last build.
        A word in the title is counted TITLE_WEIGHT times more, so title matches rank higher."""
        key = tuple(sorted(self.content.lessons))
        signature = (key, self.content._signature)
        if signature == self._key:
            return
        self._key = signature
        self.docs, self.lengths, self.texts, self.df, self.titles = {}, {}, {}, Counter(), {}
        for lesson_id, lesson in self.content.lessons.items():
            raw = self.content.lesson_data(lesson_id)["raw"]
            text = _plain(raw)
            counts = Counter(words(text))
            self.titles[lesson_id] = set(words(lesson.title))
            for w in self.titles[lesson_id]:
                counts[w] += TITLE_WEIGHT
            self.docs[lesson_id] = counts
            self.lengths[lesson_id] = sum(counts.values())
            self.texts[lesson_id] = text
            self.df.update(counts.keys())

    def snippet(self, lesson_id: str, terms: list[str], size: int = 160) -> str:
        """A line of the lesson that has one of the search words, cut to about `size` characters. "" if none."""
        title = self.content.lessons[lesson_id].title.strip().lower()
        for line in self.texts[lesson_id].splitlines():
            clean = " ".join(line.replace("$", "").replace("\\", "").split())
            if clean.lower() == title:
                continue  # the heading repeats the title the result already shows
            low = clean.lower()
            hit = next((low.find(t.rstrip("y")) for t in terms if t.rstrip("y") in low), -1)
            if hit >= 0 and len(clean) > 20:
                start = max(0, hit - 50)
                return ("…" if start else "") + clean[start : start + size] + ("…" if len(clean) > start + size else "")
        return ""

    def search(self, query: str, limit: int = 8) -> list[dict]:
        """The best `limit` lessons for the query, best first. The last word may be half typed.
        Lessons are reloaded first, so a lesson you just edited is found."""
        self.content.reload()
        self._build()
        terms = words(query)
        if not terms or not self.docs:
            return []
        n = len(self.docs)
        avg = sum(self.lengths.values()) / n
        scores: dict[str, float] = {}
        for lesson_id, counts in self.docs.items():
            score = 0.0
            for i, term in enumerate(terms):
                # The last word may be half typed: match words that start with it.
                if i == len(terms) - 1 and term not in counts:
                    matches = [w for w in counts if w.startswith(term)] if len(term) >= 2 else []
                    tf = sum(counts[w] for w in matches)
                    df = max((self.df[w] for w in matches), default=0)
                else:
                    tf, df = counts.get(term, 0), self.df.get(term, 0)
                if not tf:
                    continue
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.lengths[lesson_id] / avg))
            # A word of the title is the strongest sign: "classes" should find "Classes and dataclasses" first.
            title = self.titles[lesson_id]
            score += TITLE_BONUS * sum(1 for t in terms if any(w == t or w.startswith(t) for w in title))
            if score:
                scores[lesson_id] = score
        best = sorted(scores, key=lambda k: -scores[k])[:limit]
        tracks = {t.id: t.title for t in self.content.tracks}
        return [
            {
                "id": lesson_id,
                "title": self.content.lessons[lesson_id].title,
                "track": tracks.get(self.content.lessons[lesson_id].track_id, ""),
                "snippet": self.snippet(lesson_id, terms),
            }
            for lesson_id in best
        ]
