import pytest

from agent.calculator import calculate


@pytest.mark.parametrize(
    ("expression", "result"),
    [
        ("3 * 37", "3 * 37 = 111"),
        ("93,320 * 2", "93320 * 2 = 186640"),
        ("(131 × 3) + 20 ÷ 8", "(131 * 3) + 20 / 8 = 395.5"),
        ("0.1 + 0.2", "0.1 + 0.2 = 0.3"),
        ("-5 + 2", "-5 + 2 = -3"),
        ("12345678 * 1000", "12345678 * 1000 = 12345678000"),
    ],
)
def test_works_out_sums(expression: str, result: str) -> None:
    assert calculate.invoke({"expression": expression}) == result


@pytest.mark.parametrize(
    "expression",
    ["9 ** 9 ** 9", "__import__('os')", "price * 2", "True + 1", "'a' * 9", "3 +", "", "1+" * 200],
)
def test_rejects_anything_else(expression: str) -> None:
    with pytest.raises(ValueError):
        calculate.invoke({"expression": expression})


def test_explains_division_by_zero() -> None:
    with pytest.raises(ValueError, match="zero"):
        calculate.invoke({"expression": "5 / 0"})
