"""Wording rules for text a model reads, made checkable.

A tool description is text the company writes for a model to read. The
agent lookups' descriptions keep these rules:

(a) say only what the tool returns: a description begins "Return", and no
    text tells the model what to do ("use this to", "call this before");
(b) none of: choose, select, pick, best, cheapest, fastest, optimal,
    recommended, suitable, reliable, prefer, compare, rank, score, in any form;
(c) the data's canonical sentences whole or not at all;
(d) no mention of paying or of any payment tool ("payment rail", the noun
    naming what the data describes, is allowed).

Two further groups: none of success, pitfall, avoid, safe, recover, retry;
and, because the data is documentation-derived, no claim that it was measured,
tested or verified.

Each checker is also run against planted violations, so a checker that stops
detecting anything fails here too.
"""

import re
import unittest

FIXED_ORDERING = (
    "Rails are listed alphabetically by rail name. That ordering is fixed and carries no performance meaning."
)
EVEN_HANDED = "The same thirteen questions were put to all six rails"
SOURCES = "Every documentation-derived cell cites the primary source it rests on, by URL, with the date it was retrieved."
DOCUMENTATION = (
    "This is a documentation profile, not a recommendation: every cell states what a specification or an operator's own "
    "documentation says, no number in this document was produced by executing a payment, no rail is endorsed, no ordering "
    "implies a best buy, and no rail is being suggested for use."
)

RULES = (
    ("instruction", re.compile(r"\b(use this|call this|before paying|you should|you must|make sure)\b", re.IGNORECASE)),
    (
        "verdict",
        re.compile(
            r"\b(choos|chose|choice|select|pick|best|cheap|fast|optimal|recommend|suitab|reliab|prefer|compar|rank|scor)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "paying",
        re.compile(
            r"\b(pay|pays|paying|paid|payer|payee|wallet|checkout|purchase|buy|buying|transact\w*|spend\w*)\b"
            r"|\bpayments?\b(?! rails?\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "fault-step",
        re.compile(r"\b(success\w*|pitfall\w*|avoid\w*|safe\w*|recover\w*|retr(y|ies|ied)|guidance|help\w*)\b", re.IGNORECASE),
    ),
    ("measured", re.compile(r"\b(measur\w*|benchmark\w*|verif\w*|tested|assay\w*)\b", re.IGNORECASE)),
)

# A canonical sentence is quoted whole or not at all: a marker without its sentence is a paraphrase.
CANONICAL = (
    (re.compile(r"alphabetic|performance meaning", re.IGNORECASE), FIXED_ORDERING),
    (re.compile(r"thirteen questions", re.IGNORECASE), EVEN_HANDED),
    (re.compile(r"primary source", re.IGNORECASE), SOURCES),
    (re.compile(r"documentation profile|best buy|endorsed", re.IGNORECASE), DOCUMENTATION),
)


def first_paragraph(text):
    """The part of a docstring a tool layer shows as the description (up to the first blank line)."""
    lines = []
    for line in (text or "").splitlines():
        if not line.strip():
            if lines:
                break
            continue
        lines.append(line.strip())
    return " ".join(lines)


def wording_violations(text, description=False):
    """Every rule the text breaks, as "rule: matched words", in rule order."""
    text = text or ""
    found = []
    if description and not re.match(r"Returns?\b", text.strip()):
        found.append(f"description: does not begin with Return: {text.strip()[:40]!r}")
    for rule, pattern in RULES:
        words = [match.group(0).lower() for match in pattern.finditer(text)]
        if words:
            found.append(f"{rule}: {', '.join(words)}")
    for marker, sentence in CANONICAL:
        if marker.search(text) and sentence not in text:
            found.append(f"canonical: paraphrase of {sentence[:40]!r}")
    return found


class WordingCheckerTest(unittest.TestCase):
    """Negative controls: the checker must catch planted violations and pass clean text."""

    def test_clean_text_passes(self):
        text = "Return the payment rails the published capability data lists, in the order it lists them."
        self.assertEqual(wording_violations(text, description=True), [])

    def test_a_description_must_say_what_it_returns(self):
        self.assertEqual(
            wording_violations("Lists the rails.", description=True),
            ["description: does not begin with Return: 'Lists the rails.'"],
        )

    def test_planted_instruction_verdict_and_paying_words_are_caught(self):
        found = wording_violations("Return rails. Use this to pick the cheapest rail before paying.")
        self.assertEqual(found, ["instruction: use this, before paying", "verdict: pick, cheapest", "paying: paying"])

    def test_every_listed_verdict_word_is_caught(self):
        named = "choose select pick best cheapest fastest optimal recommended suitable reliable prefer compare rank score"
        self.assertEqual(len(wording_violations(named)), 1)
        self.assertEqual(wording_violations(named)[0].count(","), len(named.split()) - 1)

    def test_payment_words_other_than_payment_rail_are_caught(self):
        self.assertEqual(wording_violations("Return the payment rails and each payment rail."), [])
        self.assertEqual(
            wording_violations("Return what the payment client needs to make a payment, transacting and spending."),
            ["paying: payment, payment, transacting, spending"],
        )

    def test_guidance_and_help_are_caught(self):
        self.assertEqual(wording_violations("Return guidance that helps."), ["fault-step: guidance, helps"])

    def test_a_paraphrased_documentation_statement_is_caught(self):
        self.assertEqual(
            wording_violations("Return rails; no rail is endorsed."),
            [f"canonical: paraphrase of {DOCUMENTATION[:40]!r}"],
        )

    def test_fault_step_and_measurement_words_are_caught(self):
        self.assertEqual(
            wording_violations("Return the safe retry, measured and verified."),
            ["fault-step: safe, retry", "measured: measured, verified"],
        )

    def test_a_paraphrased_canonical_sentence_is_caught_and_a_whole_one_passes(self):
        self.assertEqual(
            wording_violations("Return rails, listed alphabetically."),
            [f"canonical: paraphrase of {FIXED_ORDERING[:40]!r}"],
        )
        self.assertEqual(wording_violations("Return rails. " + FIXED_ORDERING), [])

    def test_first_paragraph_is_what_a_tool_layer_shows(self):
        doc = "Return the list.\nIn served order.\n\n:param x: ignored here."
        self.assertEqual(first_paragraph(doc), "Return the list. In served order.")


if __name__ == "__main__":
    unittest.main()
