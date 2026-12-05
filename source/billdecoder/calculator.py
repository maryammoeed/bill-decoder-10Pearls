"""A safe arithmetic evaluator exposed to the model as the `calculate` tool."""
from __future__ import annotations

import ast
import operator as op

_BIN = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
        ast.Pow: op.pow, ast.Mod: op.mod, ast.FloorDiv: op.floordiv}
_UN = {ast.USub: op.neg, ast.UAdd: op.pos}


def _avg(xs):
    xs = list(xs)
    if not xs:
        raise ValueError("avg of an empty list")
    return sum(xs) / len(xs)


_FUNCS = {"sum": lambda xs: sum(xs), "avg": _avg, "mean": _avg, "min": min, "max": max,
          "round": round, "abs": abs, "len": len}


def evaluate(expr: str) -> float:
    if len(expr) > 2000:
        raise ValueError("expression too long")
    tree = ast.parse(expr.replace(",", ", ").replace("^", "**"), mode="eval")
    return _eval(tree.body)


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 10:
            raise ValueError("exponent too large")
        return _BIN[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
        return _UN[type(node.op)](_eval(node.operand))
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e) for e in node.elts]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
        args = [_eval(a) for a in node.args]
        fn = _FUNCS[node.func.id]
        if node.func.id in {"min", "max"} and len(args) > 1:
            return fn(args)
        return fn(*args)
    raise ValueError(f"unsupported expression: {ast.dump(node)[:80]}")


def calculate_tool(args: dict) -> str:
    expr = str(args.get("expression", ""))
    value = evaluate(expr)
    if isinstance(value, float):
        value = round(value, 4)
    return f"{expr} = {value}"
