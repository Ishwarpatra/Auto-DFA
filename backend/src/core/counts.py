"""
Comparisons of remainders of symbol counts, such as (#a + 2 #b) mod 3 < 2.

A comparison is written into a LogicSpec target as "left|op|right". A side is
"symbol*weight,...%modulus"; the right side may also be a plain number:
"a*1,b*2%3|<|2" or "a*1%3|!=|b*1%2".
"""
import operator
from typing import Dict, NamedTuple, Optional, Tuple

OPERATORS = {"=": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le,
             ">": operator.gt, ">=": operator.ge}
OPPOSITE = {"=": "!=", "!=": "=", "<": ">=", ">=": "<", ">": "<=", "<=": ">"}
_SHOWN = {"=": "=", "!=": "\u2260", "<": "<", "<=": "\u2264", ">": ">", ">=": "\u2265"}


class Side(NamedTuple):
    weights: Tuple[Tuple[str, int], ...]
    modulus: int

    def value(self, counts: Dict[str, int]) -> int:
        return sum(weight * counts.get(symbol, 0) for symbol, weight in self.weights) % self.modulus


class Comparison(NamedTuple):
    left: Side
    op: str
    right: Optional[Side]        # None: compare with the number
    number: int = 0


def _side_text(side: Side) -> str:
    return ",".join(f"{symbol}*{weight}" for symbol, weight in side.weights) + f"%{side.modulus}"


def encode(comparison: Comparison) -> str:
    right = _side_text(comparison.right) if comparison.right else str(comparison.number)
    return f"{_side_text(comparison.left)}|{comparison.op}|{right}"


def _side(text: str) -> Side:
    terms, modulus = text.split("%")
    weights = tuple((term.split("*")[0], int(term.split("*")[1])) for term in terms.split(","))
    if int(modulus) < 1 or any(len(symbol) != 1 for symbol, _ in weights):
        raise ValueError("invalid side of a comparison")
    return Side(weights, int(modulus))


def decode(text: str) -> Comparison:
    """Raises ValueError (or IndexError) if the text is not a comparison."""
    left, op, right = text.split("|")
    if op not in OPERATORS:
        raise ValueError("unknown comparison")
    if "%" in right:
        return Comparison(_side(left), op, _side(right))
    return Comparison(_side(left), op, None, int(right))


def holds(comparison: Comparison, left: int, right: int) -> bool:
    return OPERATORS[comparison.op](left, right)


def quantity(symbol: str, weight: int) -> str:
    named = f'number of "{symbol}"s'
    return named if abs(weight) == 1 else f"{abs(weight)} \u00d7 {named}"


def expression(side: Side) -> str:
    """The weighted sum in words and signs, without its modulus."""
    first, weight = side.weights[0]
    text = ("-" if weight < 0 else "") + quantity(first, weight)
    for symbol, weight in side.weights[1:]:
        text += (" - " if weight < 0 else " + ") + quantity(symbol, weight)
    return text


def _with_modulus(side: Side) -> str:
    plain = len(side.weights) == 1 and side.weights[0][1] == 1
    text = expression(side)
    return f"({text} mod {side.modulus})" if plain else f"({text}) mod {side.modulus}"


def phrase(comparison: Comparison) -> str:
    right = _with_modulus(comparison.right) if comparison.right else str(comparison.number)
    return f"{_with_modulus(comparison.left)} {_SHOWN[comparison.op]} {right}"
