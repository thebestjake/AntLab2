"""The macro layer: groups and repeat counts -> a flat rule string.

The engine reads one flat symbol per cell state (``model/rule_parser.py``), and
that form is what ``World.rules`` indexes, so it stays the internal
representation. It is simply tedious to type and to read: ``LRRRRRLLR`` hides
that the middle five states are all right turns. This module is the small second
grammar that sits in front of the existing parser and rewrites the shorthand
into the flat form before any grammar is consulted:

    (RL)         -> RL          a group is just a way to end a count early
    (RL)3        -> RLRLRL      a count copies the whole preceding group
    R5L          -> RRRRRL      a count copies the preceding symbol
    ((RR)2L)2    -> RRRRLRRRRL  groups nest; counts apply outside-in

Three decisions are worth stating because they decide what this module is *not*:

* It never rejects a rule symbol. Any character that is not ``(``, ``)``, or a
  digit is an opaque symbol passed straight through, so ``X`` is still reported
  by the grammar layer as ``'X' not valid for ColorAntHeadVisitor`` rather than
  by a second, competing error message here. One layer expands, one validates.
* A count is the *total* number of copies, not extra copies: ``R5`` is five R,
  which is how ``5`` reads in ``(RL)5``.
* Expansion is capped while it happens, never after. ``((R100)10)10`` is 10^5
  states and ``((((R9)9)9)9)`` is 9^9; building the string first and measuring
  it afterwards is an out-of-memory bug, so every append checks the running
  length before it allocates.
"""

from __future__ import annotations

from model.rules import IGNORED_WHITESPACE, RuleError

#: The largest ruleset this expander will build. The longest shipped preset is 9
#: states, and every state costs a colour row in the legend, so a thousand is
#: already far past what is usable -- its job is to turn a mistyped nest of
#: counts into an error message instead of an allocation stall.
MAX_EXPANDED_RULE_LENGTH = 1000

_DIGITS = "0123456789"


def expand(text: str) -> str:
    """Rewrite macro syntax in *text* as a flat run of rule symbols.

    Whitespace is insignificant here as well -- including between a term and its
    count, since a wrapped rule box can strand a ``5`` on the next line -- so the
    order of ``normalize`` and ``expand`` does not matter. Case is deliberately
    preserved: folding to upper case is the parser's job, because that is what
    keeps the five shared ``Rule`` singletons unique.

    Raises:
        RuleError: unbalanced parentheses, an empty group, a count with nothing
            to repeat, a count of 0, or an expansion over
            ``MAX_EXPANDED_RULE_LENGTH``.
    """
    return _Expander(text).run()


class _Expander:
    """Recursive-descent scanner for ``sequence := (term count?)*``.

    An object rather than a nested function because the position of the ``(``
    that opened the group currently being parsed has to survive the recursive
    call in order to appear in the "unclosed group" message.
    """

    def __init__(self, text: str) -> None:
        self._text = text
        self._index = 0
        #: States emitted so far, for the cap. Counted incrementally rather than
        #: measured off the result, so the cap fires before the oversized string
        #: exists.
        self._size = 0

    # ---- top level --------------------------------------------------------
    def run(self) -> str:
        body = self._sequence(open_at=None)
        if self._peek() == ")":
            raise RuleError(
                f"Unexpected ')' at position {self._index}; no group is open."
            )
        return body

    # ---- one nesting level ------------------------------------------------
    def _sequence(self, open_at: int | None) -> str:
        """Parse terms until ``)`` or the end of input.

        ``open_at`` is the position of the ``(`` this level belongs to, or
        ``None`` at the top level. That is how a missing ``)`` and a stray ``)``
        are told apart, and both messages quote the position so a long wrapped
        rule string can be debugged at all.
        """
        parts: list[str] = []
        while True:
            ch = self._peek()
            if ch is None:
                if open_at is not None:
                    raise RuleError(
                        f"Unclosed group: '(' at position {open_at} has no "
                        f"matching ')'."
                    )
                return "".join(parts)
            if ch == ")":
                if open_at is None:
                    raise RuleError(
                        f"Unexpected ')' at position {self._index}; no group is open."
                    )
                self._index += 1
                return "".join(parts)
            if ch in IGNORED_WHITESPACE:
                self._index += 1
                continue

            term_at = self._index
            if ch == "(":
                self._index += 1
                term = self._sequence(open_at=term_at)
                if not term:
                    raise RuleError(
                        f"Empty group at position {term_at} has no rules to repeat."
                    )
            elif ch in _DIGITS:
                digits = self._digits()
                raise RuleError(f"'{digits}' at position {term_at} has nothing to repeat.")
            else:
                # Any other character is somebody's rule symbol; whether this
                # ant type accepts it is the grammar's question, not ours.
                term = ch
                self._index += 1

            count = self._count(term_at)
            # Big-int arithmetic, so an absurd count is rejected here rather
            # than inside a ``term * count`` that never finishes allocating.
            self._size += len(term) * count
            if self._size > MAX_EXPANDED_RULE_LENGTH:
                raise RuleError(
                    f"Rule string expands past the {MAX_EXPANDED_RULE_LENGTH}"
                    f"-state limit at position {term_at}; check the repeat counts."
                )
            parts.append(term * count)

    # ---- tokens -----------------------------------------------------------
    def _peek(self) -> str | None:
        return self._text[self._index] if self._index < len(self._text) else None

    def _digits(self) -> str:
        start = self._index
        while True:
            ch = self._peek()
            if ch is None or ch not in _DIGITS:
                break
            self._index += 1
        return self._text[start:self._index]

    def _count(self, term_at: int) -> int:
        """The repeat count following a term, defaulting to 1 when absent.

        Whitespace between a term and its count is skipped, because the box
        wraps: a ``5`` stranded on the next line by a wrap still has to attach to
        what it repeats, or "whitespace is insignificant" would be true outside
        groups and false inside them. When no digits follow, the index is put
        back, so any later error message quotes the position the user is looking
        at rather than one past a run of blanks.
        """
        saved = self._index
        while True:
            ch = self._peek()
            if ch is None or ch not in IGNORED_WHITESPACE:
                break
            self._index += 1
        start = self._index
        digits = self._digits()
        if not digits:
            self._index = saved
            return 1
        if int(digits) == 0:
            raise RuleError(
                f"A repeat count of 0 at position {start} deletes the rules it "
                f"repeats ('{self._text[term_at:self._index]}'); use 1 or more."
            )
        return int(digits)
