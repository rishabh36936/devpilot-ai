"""Safe arithmetic calculator. Parses with ast and allows only numbers and + - * / // % ** and parentheses.

No names, calls, attributes, or strings are evaluated. Exponents are capped so a prompt cannot hang the server.
"""

from __future__ import annotations

import ast
import operator
from typing import Any

_BIN: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY: dict[type, Any] = {ast.UAdd: operator.pos, ast.USub: operator.neg}
MAX_EXPONENT = 1000
MAX_LENGTH = 200


def calculate(expression: str) -> dict[str, Any]:
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("expression must be a non-empty string")
    if len(expression) > MAX_LENGTH:
        raise ValueError("expression is too long")
    tree = ast.parse(expression.strip(), mode="eval")
    value = _eval(tree.body)
    return {"expression": expression.strip(), "result": value}


def _eval(node: ast.AST) -> float | int:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise ValueError("exponent is too large")
        if isinstance(node.op, ast.Div | ast.FloorDiv | ast.Mod) and right == 0:
            raise ValueError("division by zero")
        return _BIN[type(node.op)](left, right)
    raise ValueError("unsupported expression element: " + type(node).__name__)
