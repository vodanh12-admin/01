"""Pure calculator expression evaluation (no UI, no eval()).

Uses Python's ``ast`` module to parse the expression into a syntax tree
and walks that tree by hand, only permitting numeric literals, the four
basic arithmetic operators, parentheses (implicit in the tree), and unary
+/-. No name lookups, function calls, attribute access, subscripts,
comprehensions, or any other node type are allowed - so there is no path
to arbitrary code execution the way there is with ``eval()``.
"""

from __future__ import annotations

import ast
import operator

# Only these binary/unary operators are permitted.
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

# Cap expression length to avoid pathological/oversized input.
_MAX_EXPRESSION_LENGTH = 200


class CalculatorError(ValueError):
    """Invalid expression or evaluation error."""


def normalize_expression(expression: str) -> str:
    """Map UI operators (x, :) and decimal commas to Python syntax."""
    return (expression or "").replace("x", "*").replace(":", "/").replace(",", ".").strip()


def _safe_eval_node(node: ast.AST) -> float | int:
    """Recursively evaluate an AST node, rejecting anything not in the
    explicit arithmetic whitelist above."""
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise CalculatorError("Biểu thức chứa giá trị không hợp lệ")
        return node.value

    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _BIN_OPS:
            raise CalculatorError("Toán tử không được hỗ trợ")
        left = _safe_eval_node(node.left)
        right = _safe_eval_node(node.right)
        try:
            return _BIN_OPS[op_type](left, right)
        except ZeroDivisionError:
            raise
        except OverflowError as exc:
            raise CalculatorError("Kết quả quá lớn") from exc

    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _UNARY_OPS:
            raise CalculatorError("Toán tử không được hỗ trợ")
        return _UNARY_OPS[op_type](_safe_eval_node(node.operand))

    # Anything else (Name, Call, Attribute, Subscript, comprehensions,
    # lambdas, etc.) is rejected outright - this is what makes the
    # evaluator safe where a bare eval() would not be.
    raise CalculatorError("Biểu thức không hợp lệ")


def evaluate_expression(expression: str) -> str:
    """
    Evaluate a calculator expression safely, without using eval().

    Only digits, the four basic operators, parentheses, and decimal
    points are accepted after normalization. Raises CalculatorError on
    invalid input or zero division.
    """
    normalized = normalize_expression(expression)
    if not normalized:
        raise CalculatorError("Biểu thức rỗng")

    if len(normalized) > _MAX_EXPRESSION_LENGTH:
        raise CalculatorError("Biểu thức quá dài")

    allowed = set("0123456789+-*/(). ")
    if any(ch not in allowed for ch in normalized):
        raise CalculatorError("Biểu thức chứa ký tự không hợp lệ")

    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise CalculatorError("Biểu thức không hợp lệ") from exc

    try:
        result = _safe_eval_node(tree)
    except ZeroDivisionError as exc:
        raise CalculatorError("Không thể chia cho 0") from exc
    except CalculatorError:
        raise
    except (TypeError, ValueError) as exc:
        raise CalculatorError(f"Biểu thức không hợp lệ: {exc}") from exc

    if isinstance(result, float) and result.is_integer():
        return str(int(result))
    return str(result)
