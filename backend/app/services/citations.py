"""Links every statement of an answer to the passage that supports it (pure logic, no I/O).

Small models write correct answers but often put the wrong passage number behind them: in our
evaluation one answer in five pointed to a page without the fact (see evals/). A wrong source is
worse than none, so the model's number is only a hint. Each statement is compared with the
passages, and the passage that shares its numbers and rare words wins.
"""

import math
import re

# "[1]", "[1, 3]", "[passage 2]", "[1 and 2]"
CITATION_RE = re.compile(
    r"\[\s*(?:passages?\s+)?\d{1,2}(?:\s*(?:,|;|&|and)\s*(?:passages?\s+)?\d{1,2})*\s*\]", re.IGNORECASE
)
SHOWN_CITATION_RE = re.compile(r"\s*\[\d{1,2}\]")
NOT_FOUND_RE = re.compile(r"[`*\"']*\bNOT[_ ]FOUND\b[`*\"'.]*")
# The end of the text so far may be the beginning of a citation or of NOT_FOUND: wait for the rest.
UNFINISHED_RE = re.compile(
    r"(?:\s*\[[^\[\]\n]{0,40}|\s*[`*\"']*N(?:O(?:T(?:[_ ](?:F(?:O(?:U(?:N(?:D)?)?)?)?)?)?)?)?|\s+)$"
)

# Tokens with a digit stay whole ("7", "10:00", "MM2-133"), other words need three letters.
TERM_RE = re.compile(r"[^\W_]*\d[^\W_]*(?:[-.,:/][^\W_]*\d[^\W_]*)*|[^\W\d_]{3,}")
# "1. Remove the filter" is one sentence, and its number isn't a fact.
SENTENCE_END_RE = re.compile(r"(?<=[.!?…])(?<!^\d\.)(?<!\n\d\.)(?<!\n\d\d\.)\s+|\n+")
LIST_NUMBER_RE = re.compile(r"^\s*\d{1,2}[.)]\s", re.MULTILINE)

KEEP_HINT = 0.8  # trust the model's number if its passage is almost as good as the best one
MIN_SUPPORT = 0.5  # share of a statement that must be found in a passage to cite it unasked
MIN_QUOTE = 0.4  # the same for highlighting one sentence of a passage
MORE_TERMS = 5  # another sentence is highlighted as well if it adds this many terms, or a number
MIN_TERMS = 3  # a sentence with fewer terms says too little to find its source


def _has_digit(term: str) -> bool:
    return any(char.isdigit() for char in term)


def terms(text: str) -> set[str]:
    """The words that identify a statement. Cutting words to six letters is a crude but
    language-independent way to match "vacations" with "vacation" or "отпуска" with "отпуск"."""
    found = (match.group().casefold() for match in TERM_RE.finditer(LIST_NUMBER_RE.sub("", text)))
    return {word.replace(",", "") if _has_digit(word) else word[:6] for word in found}


def _overlap(wanted: set[str], texts: list[set[str]]) -> list[float]:
    """For each text: which share of the wanted terms it contains, 0 to 1. Terms that occur in few
    of the texts count more, and so do numbers: they are what a fact stands or falls with."""
    weights = {}
    for term in wanted:
        rarity = math.log(1 + len(texts) / max(1, sum(term in text for text in texts)))
        weights[term] = rarity * (2 if _has_digit(term) else 1)
    total = sum(weights.values())
    return [sum(weights[term] for term in wanted & text) / total if total else 0.0 for text in texts]


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for match in SENTENCE_END_RE.finditer(text):
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if b > a]


def _claim_spans(statement: str) -> list[tuple[int, int]]:
    """Like sentence_spans(), but an introduction ("The rules are:") stays with the sentence after it
    and a short remark ("Not on Fridays.") with the one before: they say too little to find a source."""
    spans: list[tuple[int, int]] = []
    for start, end in sentence_spans(statement):
        before = statement[slice(*spans[-1])] if spans else ""
        incomplete = before.endswith(":") or len(terms(before)) < MIN_TERMS
        if spans and (incomplete or len(terms(statement[start:end])) < MIN_TERMS):
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((start, end))
    return spans


def find_quotes(statements: list[str], passage: str) -> list[list[int]]:
    """[start, end] of the sentences in the passage that the statements are based on."""
    spans = sentence_spans(passage)
    sentences = [terms(passage[a:b]) for a, b in spans]
    in_passage = set().union(*sentences)
    chosen: set[int] = set()
    for statement in statements:
        for a, b in sentence_spans(statement):
            wanted = terms(statement[a:b]) & in_passage
            first = True
            while wanted:  # one sentence of an answer can combine several of the passage
                scores = _overlap(wanted, sentences)
                best = max(range(len(scores)), key=scores.__getitem__)
                new = wanted & sentences[best]
                worth_it = scores[best] >= MIN_QUOTE if first else len(new) >= MORE_TERMS or any(map(_has_digit, new))
                if not worth_it:
                    break
                chosen.add(best)
                wanted -= new
                first = False
    return [list(spans[i]) for i in sorted(chosen)]


class AnswerStream:
    """Turns the model's raw output into display text while it is still being written.

    Passages are renumbered in the order they are cited, so the reader sees [1], [2], [3] and not
    [4], [1], [5]. Nothing is released until there is real content: an answer that turns out to be
    NOT_FOUND or a bare list of numbers never flashes on the screen. The complete `text` can contain
    more numbers than the pieces released before, because some are added in hindsight.
    """

    def __init__(self, passages: list[str], question: str = ""):
        self.text = ""
        self.cited: list[int] = []  # indexes of passages; the position + 1 is the number shown
        self.not_found = False
        self._passages = [terms(passage) for passage in passages]
        self._question = terms(question)
        self._held = ""
        self._unseen = ""  # checked, but not released yet
        self._statement = ""  # text since the last citation
        self._last = ""  # the statement before that citation
        self._claims: dict[int, list[str]] = {}

    @property
    def has_content(self) -> bool:
        return bool(re.search(r"\w", SHOWN_CITATION_RE.sub("", self.text)))

    def feed(self, piece: str) -> str:
        """Add model output. Returns the display text that can be shown now."""
        self._held += piece
        unfinished = UNFINISHED_RE.search(self._held)
        end = unfinished.start() if unfinished else len(self._held)
        ready, self._held = self._held[:end], self._held[end:]
        self._add(ready)
        return self._release()

    def finish(self) -> str:
        """The model is done. Returns the last piece; `text` now holds the complete answer."""
        ready, self._held = self._held.rstrip(), ""
        self._add(ready)
        rest = self._release()
        self._cite_the_rest()
        return rest

    def quotes(self, passage_index: int, passage: str) -> list[list[int]]:
        return find_quotes(self._claims.get(passage_index, []), passage)

    def _release(self) -> str:
        if self.not_found or not self.has_content:
            return ""
        piece, self._unseen = self._unseen, ""
        return piece

    def _add(self, raw: str) -> None:
        refusal = NOT_FOUND_RE.search(raw)
        if refusal:
            if not self.cited:  # "The passages don't say. NOT_FOUND"
                self.not_found = True
                return
            raw = NOT_FOUND_RE.sub("not stated in your documents", raw)
        position = 0
        for match in CITATION_RE.finditer(raw):
            before = raw[position : match.start()]
            if (self.text + before).count("`") % 2:  # inside code: args[0]
                continue
            numbers = [int(n) - 1 for n in re.findall(r"\d+", match.group())]
            numbers = [n for n in numbers if 0 <= n < len(self._passages)]
            if not numbers:  # "[42]" with five passages is part of the text
                continue
            position = match.end()
            statement = before.rstrip()
            self._write(statement)
            self._cite(numbers, gap=" " if before != statement else "")
        self._write(raw[position:])

    def _write(self, text: str) -> None:
        self.text += text
        self._unseen += text
        self._statement += text

    def _cite(self, hints: list[int], gap: str) -> None:
        """Put the numbers of the supporting passages behind the current statement."""
        sources = []
        if self._statement.strip():
            *earlier, (self._last, source) = self._split(self._statement, hints[0])
            before = self.text[: -len(self._statement)]
            self.text = before + "".join(self._numbered(*piece) for piece in earlier) + self._last
            sources, hints = [source], hints[1:]
        sources += [self._source_of(self._last, hint) for hint in hints]

        just_cited = re.search(r"(?:\s*\[\d+\])*$", self.text).group()
        for source in sources:
            mark = f"[{self._number(source)}]"
            if mark not in just_cited:
                self._claims.setdefault(source, []).append(self._last)
                self.text += gap + mark
                self._unseen += gap + mark
                just_cited += mark
                gap = ""
        self._statement = ""

    def _split(self, statement: str, hint: int | None) -> list[tuple[str, int | None]]:
        """Cut a statement where its source changes. Small models often put a single number behind
        several sentences that come from different passages."""
        overall = self._source_of(statement, hint)
        spans = _claim_spans(statement)
        sources = [self._source_of(statement[start:end], overall) for start, end in spans]
        pieces, start = [], 0
        for i, (_, end) in enumerate(spans[:-1]):
            if sources[i] != sources[i + 1]:
                pieces.append((statement[start:end], sources[i]))
                start = end
        return [*pieces, (statement[start:], sources[-1])]

    def _numbered(self, statement: str, source: int | None) -> str:
        if source is None:
            return statement
        self._claims.setdefault(source, []).append(statement)
        return f"{statement} [{self._number(source)}]"

    def _number(self, source: int) -> int:
        if source not in self.cited:
            self.cited.append(source)
        return self.cited.index(source) + 1

    def _source_of(self, statement: str, hint: int | None) -> int | None:
        wanted = terms(statement)
        if len(wanted) < 2:  # "Yes." can only be judged together with the question
            wanted |= self._question
        scores = _overlap(wanted, self._passages)
        best = max(range(len(scores)), key=scores.__getitem__)
        if hint is not None and scores[hint] >= KEEP_HINT * scores[best]:
            return hint
        return best if scores[best] >= MIN_SUPPORT else hint

    def _cite_the_rest(self) -> None:
        """Small models forget citations. Add one to each line that ends without a source, if a
        passage clearly supports it."""
        if self.not_found or self.text.count("```"):
            return
        lines = self.text.split("\n")
        for i, line in enumerate(lines):
            rest = SHOWN_CITATION_RE.split(line)[-1].rstrip()
            is_table = line.lstrip().startswith("|")  # a number behind a row would break it
            if len(terms(rest)) < MIN_TERMS or rest.endswith(":") or is_table:
                continue
            before = line.rstrip().removesuffix(rest)
            lines[i] = before + "".join(self._numbered(*piece) for piece in self._split(rest, None))
        self.text = "\n".join(lines)
