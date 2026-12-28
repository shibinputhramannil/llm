"""Exact arithmetic for the agent, because language models make mistakes with sums."""

import ast
import operator
from collections.abc import Callable
from typing import Annotated

from langchain_core.tools import tool

MAX_LENGTH = 200
OPERATORS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def evaluate(node: ast.expr) -> float:
    match node:
        case ast.Constant(value=int() | float() as value) if not isinstance(value, bool):
            return value
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return -evaluate(operand)
        case ast.BinOp(left=left, op=op, right=right) if type(op) in OPERATORS:
            return OPERATORS[type(op)](evaluate(left), evaluate(right))
    raise ValueError("Use only numbers, brackets and + - * /")


@tool
def calculate(
    expression: Annotated[str, "Numbers with + - * / and brackets, such as (131 * 3) + 20"],
) -> str:
    """Work out a sum exactly. Use only figures from the user or from tool results."""
    cleaned = expression.replace(",", "").replace("×", "*").replace("÷", "/").strip()
    if len(cleaned) > MAX_LENGTH:
        raise ValueError("The sum is too long")
    try:
        result = evaluate(ast.parse(cleaned, mode="eval").body)
    except SyntaxError as error:
        raise ValueError("Use only numbers, brackets and + - * /") from error
    except ZeroDivisionError as error:
        raise ValueError("Cannot divide by zero") from error
    return f"{cleaned} = {round(result, 2):.12g}"
