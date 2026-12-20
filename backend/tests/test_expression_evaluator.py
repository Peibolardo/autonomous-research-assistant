import math

import pytest

from app.tools.implementations.calculator.ExpressionEvaluator import ExpressionEvaluator


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("  2 + 3 * 4  ", 14.0),
        ("(2 + 3) * 4", 20.0),
        ("-(+2) - -3", 1.0),
        ("-2 ** 2", -4.0),
        ("2 ** 3 ** 2", 512.0),
        ("(-2) ** 3", -8.0),
        ("4 ** 0.5", 2.0),
        ("1 / 4", 0.25),
        ("-7 // 3", -3.0),
        ("-7 % 3", 2.0),
        ("sqrt(abs(-9))", 3.0),
        ("log(e)", 1.0),
        ("log10(100)", 2.0),
        ("exp(1)", math.e),
        ("sin(pi / 2)", 1.0),
        ("cos(pi)", -1.0),
        ("tan(pi / 4)", 1.0),
        ("1e100", 1e100),
        ("2 ** (+100)", 2.0**100),
        ("2 ** (-100)", 2.0**-100),
    ],
)
def test_evaluate_supported_expressions(expression: str, expected: float) -> None:
    result = ExpressionEvaluator().evaluate(expression)

    assert isinstance(result, float)
    assert result == pytest.approx(expected, rel=1e-12, abs=0)


@pytest.mark.parametrize("expression", ["2 +", "1\x00", "1\n2"])
def test_syntax_error_has_safe_message(expression: str) -> None:
    with pytest.raises(ValueError, match="^Invalid mathematical expression$") as error:
        ExpressionEvaluator().evaluate(expression)

    assert error.value.__suppress_context__


@pytest.mark.parametrize("expression", ["1 / 0", "1 // 0", "1 % 0"])
def test_division_by_zero(expression: str) -> None:
    with pytest.raises(ZeroDivisionError):
        ExpressionEvaluator().evaluate(expression)


@pytest.mark.parametrize("expression", ["sqrt(-1)", "log(0)", "log10(-1)", "(-1) ** 0.5"])
def test_real_domain_errors(expression: str) -> None:
    with pytest.raises(ValueError):
        ExpressionEvaluator().evaluate(expression)


@pytest.mark.parametrize("expression", ["exp(1000)", "1e100 ** 100", "9" * 309])
def test_overflow(expression: str) -> None:
    with pytest.raises(OverflowError):
        ExpressionEvaluator().evaluate(expression)


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        (" \t\n ", "cannot be empty"),
        ("1" + " " * 498 + "+1", "too long"),
        ("+" * 19 + "1", "too deeply nested"),
        ("2 ** 101", "Exponent exceeds limit"),
        ("2 ** (-50 - 51)", "Exponent exceeds limit"),
        ("1e101", "Numerical value exceeds limit"),
        ("(1e100 * 2) / 2", "Numerical value exceeds limit"),
        ("exp(300)", "Numerical value exceeds limit"),
        ("1e309", "must be finite"),
        ("1 / 1e-320", "must be finite"),
    ],
)
def test_evaluation_limits(expression: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ExpressionEvaluator().evaluate(expression)


def test_length_and_depth_at_limit() -> None:
    evaluator = ExpressionEvaluator()

    assert evaluator.evaluate("  1" + " " * 497 + "+1  ") == 2.0
    assert evaluator.evaluate("+" * 18 + "1") == 1.0


def test_node_limit_counts_operator_nodes() -> None:
    # Grouping keeps both expressions at or below the depth limit.
    group_16 = "(" + "+".join(["1"] * 16) + ")"
    group_17 = "(" + "+".join(["1"] * 17) + ")"
    evaluator = ExpressionEvaluator()

    assert evaluator.evaluate(f"+{group_17}+{group_16}") == 33.0
    with pytest.raises(ValueError, match="too many AST nodes"):
        evaluator.evaluate(f"{group_17}+{group_17}")


@pytest.mark.parametrize(
    "expression",
    [
        "True",
        "None",
        "1j",
        "'2'",
        "1 << 2",
        "2 ^ 3",
        "~1",
        "not 1",
        "True and False",
        "1 < 2",
        "1 if 2 else 3",
        "(x := 1)",
        "[1]",
        "(1,)",
        "{1}",
        "{'x': 1}",
        "[x for x in (1,)]",
        "(1,)[0]",
        "f'{1}'",
        "pi.real",
        "math.sqrt(4)",
        "(lambda: 1)()",
        "sqrt(4)(1)",
        "__import__('math')",
        "unknown",
        "sqrt",
        "pi(1)",
        "sqrt()",
        "sqrt(x=4)",
        "sqrt(4, **{})",
        "log(8, 2)",
        "sqrt(*(4,))",
    ],
)
def test_rejects_forbidden_expressions(expression: str) -> None:
    with pytest.raises(ValueError):
        ExpressionEvaluator().evaluate(expression)
