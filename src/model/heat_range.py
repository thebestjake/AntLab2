"""The heat map's range function -- the ``range(x) = ...`` the Colors panel edits.

A visit count is only a count, so a heat ramp that plots it directly is a linear
scale: a cell visited twice sits twice as far up it as a cell visited once. That is
the wrong shape for most runs. A spiral's traffic falls off by roughly a power of two
per ring, so on a linear ramp the outer rings all land in the same cold wash and the
pattern reads as a blob; under ``log(x)`` the same rings separate. So the ramp's first
step is whatever arithmetic the user types, applied to each visit count *before* the
result is placed on the ramp: ``x`` is linear, ``log(x)`` is multiplicative,
``sqrt(x)`` favours the low counts.

The text is compiled rather than scanned, which is what lets it carry
``sqrt(x) + pow(x, 0.25)`` as easily as ``x``. Compiling user text is also the reason
for the whitelist: the expression is parsed to an AST and only arithmetic,
comparisons, boolean combinators, the name ``x``, number literals, and calls to the
named functions below survive. Attribute access, subscripts, assignments, lambdas,
comprehensions and any other name are refused -- which is what keeps ``__``-dunder
reaching and ``eval``-style tricks out -- and the tree runs with no builtins in scope,
so the function table below is the only thing callable.

Validation is eager and the messages are friendly, both of which are
``model.rule_parser``'s habits, for the same reason: the panel's field holds whatever
was typed while the map keeps running the last good function, so the user is told
what is wrong with the text without the heat map being taken away mid-edit.
:func:`compile_heat_range` is the single source of both -- it raises
:class:`HeatRangeError` or returns something the palette can call.

This module is Qt-free and imports nothing from ``view`` or ``controller``.
"""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable, Iterable

__all__ = [
    "ARITHMETIC_HINT",
    "DEFAULT_HEAT_RANGE",
    "HEAT_RANGE_FUNCTIONS",
    "HeatRange",
    "HeatRangeError",
    "compile_heat_range",
]

#: The default range, and what the Colors panel's field starts out holding: the visit
#: count itself, which is the linear ramp.
DEFAULT_HEAT_RANGE = "x"

#: The names a ``range(x)`` expression may call. Every one is a maths function of real
#: numbers -- no builtins, no attributes -- so this table is at once the feature list
#: and the whole of what the sandbox can reach. Names match case-insensitively, as
#: rule symbols do, so ``SQRT(x)`` reads the same as ``sqrt(x)``.
HEAT_RANGE_FUNCTIONS: dict[str, Callable[..., float]] = {
    "sqrt": math.sqrt,
    "pow": math.pow,
    "exp": math.exp,
    "log": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "abs": abs,
    "min": min,
    "max": max,
    "floor": math.floor,
    "ceil": math.ceil,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
}

_ALLOWED_NAMES = frozenset(HEAT_RANGE_FUNCTIONS)

#: The arithmetic a range expression may be built from, in the words the panel's
#: error messages use when it cannot.
ARITHMETIC_HINT = "x, numbers, + - * / ** and functions such as sqrt(x), pow(x, 2), log(x)"

_BINARY_OPERATORS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_COMPARE_OPERATORS: dict[type[ast.cmpop], Callable[[float, float], bool]] = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


class HeatRangeError(ValueError):
    """Raised when a typed ``range(x)`` expression cannot be used.

    The message is the sentence shown in the status bar, so it names the problem in
    the user's terms -- an unknown function, an unclosed parenthesis -- rather than
    an ``ast`` node's class.
    """


class HeatRange:
    """A compiled range function, remembering the text it was typed as.

    ``expression`` is the canonical spelling -- surrounding whitespace dropped, ``^``
    read as ``**``, otherwise exactly what was typed -- so the panel and the legend
    can show the same characters the ramp is running.
    """

    __slots__ = ("expression", "_function")

    def __init__(self, expression: str, function: Callable[[float], float]) -> None:
        self.expression = expression
        self._function = function

    def value(self, visit_count: float) -> float:
        """The transformed count, or NaN when this function cannot produce one.

        ``x`` is a visit count and so never 0 on the map, but the user's own
        arithmetic can still fail -- ``1 / (x - 10)`` on a run whose busiest cell has
        10 visits, ``log(x - 5)`` at 5, an overflow at a million visits -- and a raise
        in the middle of a repaint would take the window down for an arithmetic slip.
        A value the ramp cannot use is reported as one instead, and the palette puts
        NaN at the bottom of the ramp, where it reads as "no data".
        """
        try:
            return float(self._function(visit_count))
        except (ArithmeticError, TypeError, ValueError):
            return math.nan

    def evaluates_over(self, visit_counts: Iterable[float]) -> bool:
        """Whether every count asked for produces a real value.

        What the model checks before accepting a typed range: a function that is NaN
        anywhere the map is drawn is rejected where the user is looking, rather than
        painted as a cold canvas they then have to diagnose.
        """
        return all(math.isfinite(self.value(count)) for count in visit_counts)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"HeatRange({self.expression!r})"


def compile_heat_range(expression: str) -> HeatRange:
    """Compile ``range(x) = <expression>`` text into a callable range.

    Args:
        expression: the arithmetic to apply to a visit count. Function names are
            case-insensitive; an empty field means the default, ``x``; a caret is
            read as exponentiation, because everyone reaches for it.

    Returns:
        The :class:`HeatRange` the ramp should run.

    Raises:
        HeatRangeError: the text does not parse, or uses anything outside the
            allowed arithmetic, names and functions.
    """
    source = (expression or "").strip()
    if not source:
        source = DEFAULT_HEAT_RANGE
    canonical = source.replace("^", "**")
    try:
        tree = ast.parse(canonical, mode="eval")
    except SyntaxError as exc:
        raise HeatRangeError(_syntax_message(source, exc)) from exc
    return HeatRange(canonical, _compile_node(tree.body))


def _syntax_message(source: str, exc: SyntaxError) -> str:
    """The syntax failure in the user's terms rather than CPython's."""
    if "unexpected EOF" in exc.msg or "parentheses" in exc.msg:
        return f"heat range '{source}' has an unclosed parenthesis"
    if "invalid syntax" in exc.msg:
        return f"heat range '{source}' is not arithmetic -- use {ARITHMETIC_HINT}"
    return f"heat range '{source}': {exc.msg}"


def _compile_node(node: ast.expr) -> Callable[[float], float]:
    """Turn one allowed expression node into a callable of ``x``.

    Anything this function does not recognise raises, so the branches below *are* the
    sandbox: a new kind of expression is refused until someone adds a branch and says
    what it means.
    """
    if isinstance(node, ast.Name):
        # Case-insensitive like a rule symbol: ``X`` is the same visit count as ``x``,
        # and refusing it would only teach the user that the field is fussy.
        if node.id.lower() != "x":
            raise HeatRangeError(
                f"heat range uses '{node.id}' -- only 'x' names the visit count"
            )
        return lambda x: x

    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HeatRangeError(
                f"heat range cannot use {value!r} -- only numbers are allowed"
            )
        constant = float(value)
        return lambda x: constant

    if isinstance(node, ast.BinOp):
        handler = _BINARY_OPERATORS.get(type(node.op))
        if handler is None:
            raise HeatRangeError(
                f"heat range cannot use that operator -- try {ARITHMETIC_HINT}"
            )
        left = _compile_node(node.left)
        right = _compile_node(node.right)
        return lambda x: handler(left(x), right(x))

    if isinstance(node, ast.UnaryOp):
        handler = _UNARY_OPERATORS.get(type(node.op))
        if handler is None:
            raise HeatRangeError(
                f"heat range cannot use that operator: {type(node.op).__name__}"
            )
        operand = _compile_node(node.operand)
        return lambda x: handler(operand(x))

    if isinstance(node, ast.Call):
        return _compile_call(node)

    if isinstance(node, ast.Compare):
        return _compile_compare(node)

    if isinstance(node, ast.IfExp):
        # A ternary is how a piecewise range gets written without a piecewise
        # grammar: "x < 10 and x or x ** 0.5" reads worse, and this is legible.
        test = _compile_node(node.test)
        body = _compile_node(node.body)
        otherwise = _compile_node(node.orelse)
        return lambda x: body(x) if test(x) else otherwise(x)

    if isinstance(node, ast.BoolOp):
        parts = [_compile_node(value) for value in node.values]
        if isinstance(node.op, ast.And):
            return lambda x: all(part(x) for part in parts)
        if isinstance(node.op, ast.Or):
            return lambda x: any(part(x) for part in parts)
        raise HeatRangeError("heat range cannot combine conditions that way")

    raise HeatRangeError(f"heat range cannot use that -- try {ARITHMETIC_HINT}")


def _compile_call(node: ast.Call) -> Callable[[float], float]:
    """A call to one of the named functions, its arguments compiled the same way."""
    if not isinstance(node.func, ast.Name):
        raise HeatRangeError(
            "heat range can only call a named function such as sqrt(x) or log(x)"
        )
    name = node.func.id.lower()
    if name not in _ALLOWED_NAMES:
        raise HeatRangeError(
            f"heat range does not know '{node.func.id}' -- the functions are "
            f"{', '.join(sorted(_ALLOWED_NAMES))}"
        )
    if node.keywords:
        raise HeatRangeError(f"heat range calls '{name}(...)' with named arguments")
    function = HEAT_RANGE_FUNCTIONS[name]
    arguments = [_compile_node(argument) for argument in node.args]
    return lambda x: function(*[argument(x) for argument in arguments])


def _compile_compare(node: ast.Compare) -> Callable[[float], bool]:
    """A chain of comparisons -- what a piecewise range has to be written with."""
    left = _compile_node(node.left)
    handlers = [_COMPARE_OPERATORS[type(op)] for op in node.ops]
    rights = [_compile_node(right) for right in node.comparators]

    def evaluate(x: float) -> bool:
        previous = left(x)
        for handler, right in zip(handlers, rights, strict=True):
            current = right(x)
            if not handler(previous, current):
                return False
            previous = current
        return True

    return evaluate

