"""
Size limits, checked before any state is built.

A request over a limit raises PromptError (a ValueError) with a message that can
be shown to the user as it is.
"""

MAX_PROMPT_LENGTH = 500
MAX_NUMBER = 100          # lengths, counts, divisors and moduli
MAX_PATTERN_LENGTH = 50
MAX_ALPHABET = 36
MAX_CONDITIONS = 8
# Combined conditions: estimated states times alphabet size. Minimizing and
# verifying cost grows with this product; the limit keeps a request to about a second.
MAX_PRODUCT_CELLS = 20_000


class PromptError(ValueError):
    """The request cannot be turned into a DFA. The message is safe to show."""


def _number(text, lowest: int = 0) -> int:
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise PromptError("A number was expected in this condition.") from None
    if value > MAX_NUMBER:
        raise PromptError(f"Numbers above {MAX_NUMBER} are not supported.")
    if value < lowest:
        raise PromptError(f"This condition needs a number of at least {lowest}.")
    return value


def check_spec(spec) -> None:
    """Reject a LogicSpec tree that is too large, or has unusable numbers."""
    conditions = 0
    stack = [spec]
    while stack:
        node = stack.pop()
        if len(node.alphabet) > MAX_ALPHABET:
            raise PromptError(f"Alphabets with more than {MAX_ALPHABET} symbols are not supported.")
        if node.logic_type in ("AND", "OR", "NOT") or node.children:
            if not node.children:
                raise PromptError(f"'{node.logic_type}' node has no conditions.")
            stack.extend(node.children)
        else:
            conditions += 1
            _check_atom(node.logic_type, node.target or "")
        if conditions + len(stack) > 2 * MAX_CONDITIONS:
            break
    if conditions > MAX_CONDITIONS or stack:
        raise PromptError(f"At most {MAX_CONDITIONS} conditions can be combined.")


def _check_atom(logic_type: str, target: str) -> None:
    if len(target) > MAX_PATTERN_LENGTH:
        raise PromptError(f"Patterns longer than {MAX_PATTERN_LENGTH} symbols are not supported.")
    if logic_type in ("EXACT_LENGTH", "MIN_LENGTH", "MAX_LENGTH"):
        _number(target)
    elif logic_type in ("DIVISIBLE_BY", "NOT_DIVISIBLE_BY"):
        _number(target, lowest=1)
    elif logic_type in ("LENGTH_MOD", "COUNT_MOD"):
        parts = target.split(":")
        if len(parts) != (2 if logic_type == "LENGTH_MOD" else 3):
            raise PromptError("This remainder condition is incomplete.")
        _number(parts[-2])
        _number(parts[-1], lowest=1)
    elif logic_type in ("MIN_COUNT", "MAX_COUNT"):
        symbol, _, count = target.partition(":")
        _number(count)
