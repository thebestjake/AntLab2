"""Tests for ``model/heat_range.py`` -- the compiler behind the ``range(x)`` field.

The Colors panel lets a user type arithmetic and hands it to the ramp, so this file
answers the two questions that decision raises: what spells a working range, and what
gets refused with a sentence rather than a crash. Half of that is legibility -- people
write ``x^2`` and ``SQRT(x)``, and the error for ``sqrtx)`` has to say something a human
can act on. The other half is the sandbox, which is pinned here because nothing
downstream ever sees an unvetted expression: the palette is handed a callable and the
model has already vouched for it, so if a way to reach an attribute or a builtin
existed, this is the only place it could be caught.

Qt-free, and no world involved: these are the compiler's own boundaries.
"""

from __future__ import annotations

import math
import os

import pytest

from model.heat_range import (
    DEFAULT_HEAT_RANGE,
    HEAT_RANGE_FUNCTIONS,
    HeatRangeError,
    compile_heat_range,
)


class TestAllowedArithmetic:
    """What a range may say, including the spellings people actually type."""

    def test_the_default_is_the_visit_count_itself(self) -> None:
        """``x`` -- the linear ramp -- is both the default text and its meaning."""
        assert DEFAULT_HEAT_RANGE == "x"
        assert compile_heat_range("").expression == "x"
        assert compile_heat_range("").value(7) == 7.0

    def test_a_field_wiped_to_spaces_is_the_same_default(self) -> None:
        assert compile_heat_range("   ").expression == "x"

    def test_sqrt_pow_and_log_are_the_python_functions_they_look_like(self) -> None:
        assert compile_heat_range("sqrt(x)").value(9) == 3.0
        assert compile_heat_range("pow(x, 0.25)").value(16) == 2.0
        assert compile_heat_range("log(x)").value(math.e) == pytest.approx(1.0)

    def test_the_caret_means_exponentiation_because_everyone_reaches_for_it(self) -> None:
        compiled = compile_heat_range("x^2")
        assert compiled.expression == "x**2"
        assert compiled.value(3) == 9.0

    def test_surrounding_whitespace_goes_and_the_rest_stays(self) -> None:
        """The spelling shown in the panel is the one the ramp runs.

        Padding carries no meaning, so it must not become a different range; spacing
        inside an expression is left as written, because it is the user's readability
        and it means nothing to Python either.
        """
        assert compile_heat_range("  sqrt (x + 1)  ").expression == "sqrt (x + 1)"

    def test_function_names_are_case_insensitive(self) -> None:
        """As rule symbols are: ``SQRT(x)`` is the range ``sqrt(x)``."""
        assert compile_heat_range("SQRT(x)").value(4) == 2.0
        assert compile_heat_range("Log(x)").value(1) == 0.0
        assert compile_heat_range("SQRT(X + 1)").expression == "SQRT(X + 1)"

    def test_expressions_compose(self) -> None:
        compiled = compile_heat_range("sqrt(x) + log(x) * 2 - 1")
        assert compiled.value(10) == pytest.approx(math.sqrt(10) + math.log(10) * 2 - 1)

    def test_calls_nest(self) -> None:
        compiled = compile_heat_range("log(pow(x, 2))")
        assert compiled.value(5) == pytest.approx(math.log(25))

    def test_a_piecewise_range_is_writable(self) -> None:
        """A ternary and a comparison are how "flat above forty" gets said."""
        compiled = compile_heat_range("x if x < 40 else 40")
        assert compiled.value(12) == 12.0
        assert compiled.value(400) == 40.0

    def test_the_helpers_for_reading_a_scale_are_there(self) -> None:
        for expression, expected in (
            ("min(x, 8)", 8.0),
            ("max(x, 8)", 10.0),
            ("abs(1 - x)", 9.0),
            ("floor(x / 3)", 3.0),
            ("ceil(x / 3)", 4.0),
        ):
            assert compile_heat_range(expression).value(10) == expected

    def test_every_named_function_compiles(self) -> None:
        """The table the error message promises is the table that works."""
        for name in HEAT_RANGE_FUNCTIONS:
            assert compile_heat_range(f"{name}(x)").expression == f"{name}(x)"

    def test_a_name_may_be_used_twice(self) -> None:
        compiled = compile_heat_range("x / log(x)")
        assert compiled.value(math.e**2) == pytest.approx(math.e**2 / 2)


class TestRefusedExpressions:
    """Everything that is not arithmetic, told to the user in their own terms."""

    @pytest.mark.parametrize(
        "expression",
        [
            "sqrtx)",  # the typo the field will actually see
            "(x + 1",
            "x +",
            "2x",  # implicit multiplication, which Python does not read either
            "x; x",
            "x = 2",
            "return x",
        ],
    )
    def test_text_that_is_not_one_expression_is_refused(self, expression: str) -> None:
        with pytest.raises(HeatRangeError) as excinfo:
            compile_heat_range(expression)
        assert expression in str(excinfo.value), "the message has to quote their text"

    def test_an_unknown_function_names_itself_and_the_ones_that_work(self) -> None:
        with pytest.raises(HeatRangeError) as excinfo:
            compile_heat_range("sigmoid(x)")
        message = str(excinfo.value)
        assert "sigmoid" in message
        for name in ("sqrt", "log", "pow"):
            assert name in message

    def test_x_is_the_only_name(self) -> None:
        for expression in ("y", "max_visit / x", "x ** n"):
            with pytest.raises(HeatRangeError, match="only 'x' names the visit count"):
                compile_heat_range(expression)

    @pytest.mark.parametrize(
        "expression",
        [
            "x.real",
            "x.__class__",
            "().__class__.__bases__",
            "(lambda: x)()",
            "[x for x in (1, 2)]",
            "{x: 1}",
            "x[0]",
            "x if x else lambda: 1",
        ],
    )
    def test_the_sandbox_refuses_everything_that_is_not_arithmetic(
        self, expression: str
    ) -> None:
        with pytest.raises(HeatRangeError):
            compile_heat_range(expression)

    def test_no_builtin_can_be_called(self) -> None:
        """The function table is the whole callable surface, by design."""
        for name in ("open", "eval", "exec", "print", "globals", "getattr", "input"):
            with pytest.raises(HeatRangeError):
                compile_heat_range(f"{name}(x)")

    def test_refusing_means_nothing_ran(self) -> None:
        """A rejected expression cannot have side effects.

        The point of compiling to a whitelist-checked tree rather than evaluating text
        is that refusal happens before anything runs, so this is not merely an error
        message: the file is not there afterwards.
        """
        target = "/tmp/ant_lab_heat_range_should_not_exist"
        assert not os.path.exists(target)
        with pytest.raises(HeatRangeError):
            compile_heat_range(f"open('{target}', 'w')")
        assert not os.path.exists(target)

    def test_a_named_argument_is_refused(self) -> None:
        with pytest.raises(HeatRangeError, match="named arguments"):
            compile_heat_range("pow(x=x, y=2)")

    def test_strings_and_booleans_are_not_numbers(self) -> None:
        for expression in ("'a' + x", "True", "None"):
            with pytest.raises(HeatRangeError):
                compile_heat_range(expression)


class TestValuesAFunctionCannotProduce:
    """The arithmetic that compiles and still has nothing to say about a count.

    A raise inside a repaint would take the window down over a slip of the pen, so the
    function reports a missing value instead and the palette puts it at the cold end of
    the ramp. :meth:`HeatRange.evaluates_over` is what lets the model refuse the same
    expression at the field, where the user is looking.
    """

    def test_division_by_zero_is_a_missing_value_not_a_crash(self) -> None:
        assert math.isnan(compile_heat_range("1 / (x - 5)").value(5))

    def test_a_log_of_the_wrong_sign_is_a_missing_value(self) -> None:
        assert math.isnan(compile_heat_range("log(x - 8)").value(3))

    def test_an_overflow_is_a_missing_value(self) -> None:
        assert math.isnan(compile_heat_range("exp(x)").value(10_000))

    def test_evaluation_never_raises_whatever_the_formula(self) -> None:
        for expression in ("1 / (x - 5)", "log(x)", "sqrt(x)", "x ** x", "x % 0"):
            compiled = compile_heat_range(expression)
            for count in (1, 5, 7, 500):
                compiled.value(count)  # must not raise

    def test_evaluates_over_reports_the_range_the_run_can_actually_use(self) -> None:
        broken = compile_heat_range("1 / (x - 5)")
        assert broken.evaluates_over((1, 2, 3)) is True
        assert broken.evaluates_over((1, 2, 5, 9)) is False
        assert compile_heat_range("log(x)").evaluates_over(range(1, 500)) is True

    def test_a_function_flat_over_the_run_is_not_rejected(self) -> None:
        """Flat is not broken.

        ``min(x, 8)`` on a run whose busiest cell is far past 8 gives the scale no span
        to divide by, and the palette paints every cell cold -- a legitimate, if
        unhelpful, picture the user can see and correct. Only a missing value is an
        error, because only a missing value is invisible: it looks like a quiet pattern.
        """
        flat = compile_heat_range("min(x, 8)")
        assert flat.evaluates_over((1, 8, 900)) is True
        assert flat.value(900) == 8.0
