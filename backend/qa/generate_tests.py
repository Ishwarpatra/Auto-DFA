#!/usr/bin/env python3
"""
Test Generator for Auto-DFA QA Pipeline - Large Scale Suite with Oracle Logic

Generates a wide variety of unique test cases covering:
- Atomic patterns (starts_with, ends_with, contains, length, divisibility, parity)
- Composite logic (AND, OR combinations)
- Alphabet clashes (mixing {a,b} with {0,1})
- Negations (not_contains, not_starts_with, not_ends_with)
- Edge cases (single char, long patterns, overlapping patterns)

ENHANCED: Now includes "Oracle Strings" (must_accept, must_reject) for Black Box testing.
These truth strings are generated independently of the system's internal logic,
solving the "Circular Validation" problem.

All telemetry emitted as structured JSON via structlog.

Usage:
    python generate_tests.py [--output tests.csv] [--count 6000]
"""

import sys
import os
import csv
import argparse
import itertools
import random
import string
from datetime import datetime
from typing import List, Dict, Any, Tuple
from pathlib import Path

import structlog
import json

# ---------------------------------------------------------------------------
# Path setup
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).parent.resolve()
BACKEND_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

# Import Oracle from the canonical core module — single source of truth
from src.core.oracle import (
    check_condition,
    get_oracle_strings,
    detect_contradiction,
    CompositeOracleSolver,
)
from src.core.pattern_parser import (
    get_parser,
    parse_range_query,
    extract_quoted_pattern,
)

# ---------------------------------------------------------------------------
# Structured logging configuration
# ---------------------------------------------------------------------------
LOG_DIR = SCRIPT_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

log = structlog.get_logger()

# Seed for reproducibility
random.seed(42)

# ---------------------------------------------------------------------------
# Load configuration from patterns.json — single source of truth
# ---------------------------------------------------------------------------
CONFIG_DIR = SCRIPT_DIR.parent / "config"
CONFIG_PATH = CONFIG_DIR / "patterns.json"

if not CONFIG_PATH.exists():
    # Fallback to parent directory
    CONFIG_DIR = SCRIPT_DIR.parent.parent / "config"
    CONFIG_PATH = CONFIG_DIR / "patterns.json"

CONFIG_DIR.mkdir(exist_ok=True)

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    CONFIG = json.load(f)

SYNONYMS = CONFIG.get("synonyms", {})
CONTEXT_HEADERS = CONFIG.get("context_headers", {})
ALPHABETS = CONFIG.get("alphabets", {})
SAFE_AND_COMBINATIONS = CONFIG.get("safe_combinations", {}).get("and", [])
SAFE_OR_COMBINATIONS = CONFIG.get("safe_combinations", {}).get("or", [])

# Alphabet pools derived from config — no magic strings
BINARY_CHARS = ALPHABETS["binary"]
TERNARY_CHARS = ALPHABETS["ternary"]
DECIMAL_CHARS = ALPHABETS["decimal"]
HEX_CHARS = ALPHABETS["hex"]
LETTER_BINARY_CHARS = ALPHABETS["letter_binary"]
LETTER_TERNARY_CHARS = ALPHABETS["letter_ternary"]
LETTER_CHARS = list(string.ascii_lowercase[:6])
MIXED_CHARS = BINARY_CHARS + LETTER_CHARS


# =============================================================================
# HELPERS
# =============================================================================

def get_random_pattern(chars: List[str], length: int) -> str:
    return "".join(random.choice(chars) for _ in range(length))


def get_random_phrasing(op_type: str, pattern: str) -> str:
    """Get a random phrasing for the given operation type using synonyms from config."""
    # The pattern always follows the phrase. An apostrophe in the phrase itself
    # ("doesn't contain") must not stop the pattern from being added.
    phrase = random.choice(SYNONYMS[op_type]) if op_type in SYNONYMS else op_type
    return f"{phrase} '{pattern}'"


def get_context_header(alphabet_type: str = None) -> Tuple[str, List[str]]:
    """Generate a context header that specifies the alphabet for the problem."""
    if alphabet_type is None:
        alphabet_type = random.choice(["binary", "ternary", "decimal", "letter_binary"])

    if alphabet_type == "binary":
        header = random.choice(CONTEXT_HEADERS["binary"]).removeprefix("in ")
        return f"In the {header}, ", BINARY_CHARS
    elif alphabet_type == "ternary":
        header = random.choice(CONTEXT_HEADERS["ternary"]).removeprefix("in ")
        return f"In the {header}, ", TERNARY_CHARS
    elif alphabet_type == "decimal":
        header = random.choice(CONTEXT_HEADERS["decimal"]).removeprefix("in ")
        return f"For {header}, ", DECIMAL_CHARS
    elif alphabet_type == "letter_binary":
        return "For strings over alphabet {a, b}, ", LETTER_BINARY_CHARS
    else:
        return "", BINARY_CHARS


def alphabet_header(alphabet: List[str]) -> str:
    """State the alphabet, so that the expected strings and the DFA agree on it."""
    return f"For strings over alphabet {{{', '.join(alphabet)}}}, "


def generate_range_query() -> Tuple[str, str, int, int]:
    """
    Generate a range query that looks atomic but is actually composite.
    Returns: (prompt, counted symbol or "" for a length range, low, high)
    """
    range_type = random.choice(["length", "count"])

    if range_type == "length":
        low = random.randint(3, 8)
        high = random.randint(low + 1, low + 5)

        range_exprs = [
            f"length between {low} and {high}",
            f"strings of length from {low} to {high}",
            f"length in range [{low}, {high}]",
            f"length at least {low} and at most {high}",
            f"length no less than {low} and no more than {high}",
            f"length greater than or equal to {low} and less than or equal to {high}",
        ]

        prompt = random.choice(range_exprs)
        return prompt, "", low, high

    else:
        char = random.choice(BINARY_CHARS)
        low = random.randint(1, 4)
        high = random.randint(low + 1, low + 3)

        count_exprs = [
            f"strings with number of {char}s between {low} and {high}",
            f"strings having from {low} to {high} {char}s",
            f"count of {char} between {low} and {high}",
            f"number of {char}s in range [{low}, {high}]",
        ]

        prompt = random.choice(count_exprs)
        return prompt, char, low, high


# =============================================================================
# TEST CASE GENERATORS
# =============================================================================

def generate_atomic_pattern_tests(count: int) -> List[Dict[str, Any]]:
    tests = []
    ops = ["STARTS_WITH", "ENDS_WITH", "CONTAINS", "NOT_CONTAINS", "NOT_STARTS_WITH", "NOT_ENDS_WITH"]
    _log = structlog.get_logger()

    for _ in range(count):
        op = random.choice(ops)
        char_set_choice = random.random()
        
        if char_set_choice < 0.2:
            context_header, char_set = get_context_header()
            length = random.randint(1, 8)
            pattern = get_random_pattern(char_set, length)
            prompt = context_header + get_random_phrasing(op, pattern)
        else:
            char_set = random.choice([BINARY_CHARS, LETTER_CHARS[:2], MIXED_CHARS[:4], MIXED_CHARS])
            length = random.randint(1, 8)
            pattern = get_random_pattern(char_set, length)
            prompt = get_random_phrasing(op, pattern)
            if char_set != BINARY_CHARS:
                prompt = alphabet_header(char_set) + prompt

        category = "Atomic" if "NOT" not in op else "Negation"
        accept_strs, reject_strs = get_oracle_strings(op, pattern, char_set)

        _log.debug("test_generated", prompt=prompt[:50], category=category, op=op)

        tests.append({
            "prompt": prompt,
            "category": f"{category}_{op}",
            "expected_type": op,
            "difficulty": "easy" if length <= 2 else ("medium" if length <= 4 else "hard"),
            "must_accept": ";".join(accept_strs),
            "must_reject": ";".join(reject_strs),
            "is_contradiction": "false",
        })
    
    _log.info("atomic_pattern_tests_generated", count=len(tests))
    return tests


def generate_numeric_tests(count: int) -> List[Dict[str, Any]]:
    tests = []
    _log = structlog.get_logger()

    for _ in range(count):
        if random.random() < 0.1:
            prompt, symbol, low, high = generate_range_query()

            if not symbol:
                accept_strs = ["0" * n for n in range(low, min(high + 1, low + 3))] + ["0" * high]
                reject_strs = ["0" * (low - 1), "0" * (high + 1)]
            else:
                other = "1" if symbol == "0" else "0"
                accept_strs = [symbol * n + other * 2 for n in range(low, high + 1)]
                reject_strs = [symbol * (low - 1) + other * 2, symbol * (high + 1) + other * 2]

            tests.append({
                "prompt": prompt,
                "category": "Composite_Range",
                "expected_type": "COMPOSITE_RANGE",
                "difficulty": "hard",
                "must_accept": ";".join(accept_strs),
                "must_reject": ";".join(reject_strs),
                "is_contradiction": "false",
            })
            
        elif random.random() < 0.3:
            n = random.randint(1, 40)

            if random.random() < 0.2:
                context_header, alphabet = get_context_header()
                prompt = context_header + random.choice([f"length is {n}", f"length = {n}", f"exactly {n} characters", f"has length {n}"])
            else:
                prompt = random.choice([f"length is {n}", f"length = {n}", f"exactly {n} characters", f"has length {n}"])
                alphabet = BINARY_CHARS

            accept_strs, reject_strs = get_oracle_strings("EXACT_LENGTH", str(n), alphabet)

            tests.append({
                "prompt": prompt,
                "category": "Atomic_Length",
                "expected_type": "EXACT_LENGTH",
                "difficulty": "medium" if n > 10 else "easy",
                "must_accept": ";".join(accept_strs),
                "must_reject": ";".join(reject_strs),
                "is_contradiction": "false",
            })
        else:
            n = random.randint(2, 50)

            if random.random() < 0.2:
                context_header, alphabet = get_context_header(random.choice(["binary", "ternary", "decimal"]))
                prompt = context_header + random.choice([f"divisible by {n}", f"multiple of {n}", f"value is divisible by {n}"])
            else:
                prompt = random.choice([f"divisible by {n}", f"multiple of {n}", f"value is divisible by {n}"])
                alphabet = BINARY_CHARS

            accept_strs, reject_strs = get_oracle_strings("DIVISIBLE_BY", str(n), alphabet)

            tests.append({
                "prompt": prompt,
                "category": "Atomic_Numeric",
                "expected_type": "DIVISIBLE_BY",
                "difficulty": "hard" if n > 10 else "medium",
                "must_accept": ";".join(accept_strs),
                "must_reject": ";".join(reject_strs),
                "is_contradiction": "false",
            })
    
    _log.info("numeric_tests_generated", count=len(tests))
    return tests


def generate_parity_tests(count: int) -> List[Dict[str, Any]]:
    tests = []
    _log = structlog.get_logger()

    for _ in range(count):
        header = ""
        if random.random() < 0.3:
            header, alphabet = get_context_header()
            char = random.choice(alphabet)
            other = next(c for c in alphabet if c != char)
        else:
            char = random.choice(MIXED_CHARS)
            if char.isdigit():
                other = "1" if char == "0" else "0"
            else:
                other = "b" if char == "a" else "a"
                header = alphabet_header([char, other])

        is_even = random.choice([True, False])
        parity = "even" if is_even else "odd"
        op_type = "EVEN_COUNT" if is_even else "ODD_COUNT"

        prompt = random.choice([
            f"{parity} number of {char}s",
            f"{parity} count of {char}",
            f"{parity} number of '{char}'",
            f"count of {char} is {parity}",
        ])

        prompt = header + prompt
        alphabet = [char, other]
        accept_strs, reject_strs = get_oracle_strings(op_type, char, alphabet)

        _log.debug("parity_test_generated", prompt=prompt[:50], op_type=op_type)

        tests.append({
            "prompt": prompt,
            "category": "Atomic_Count",
            "expected_type": op_type,
            "difficulty": "easy",
            "must_accept": ";".join(accept_strs),
            "must_reject": ";".join(reject_strs),
            "is_contradiction": "false",
        })
    
    _log.info("parity_tests_generated", count=len(tests))
    return tests


def generate_composite_tests(count: int) -> List[Dict[str, Any]]:
    tests = []
    _log = structlog.get_logger()

    def get_random_atomic_for_composite(char_set: List[str], is_number_base: bool,
                                        prefer_safe: bool) -> Tuple[str, str, str]:
        ops = ["STARTS_WITH", "ENDS_WITH", "CONTAINS", "EXACT_LENGTH"]
        if is_number_base and not prefer_safe:
            ops.append("DIVISIBLE_BY")
        op = random.choice(ops)

        if op == "EXACT_LENGTH":
            n = random.randint(2, 6)
            return f"length is {n}", op, str(n)
        if op == "DIVISIBLE_BY":
            n = random.randint(2, 5)
            return f"divisible by {n}", op, str(n)
        pattern = get_random_pattern(char_set, random.randint(1, 3))
        phrase = get_random_phrasing(op, pattern)
        # "... or with the substring x" does not say which verb "with" continues
        while phrase.startswith("with "):
            phrase = get_random_phrasing(op, pattern)
        return phrase, op, pattern

    for _ in range(count):
        logic = random.choice(["and", "or"])
        prefer_safe = logic == "and" and random.random() < 0.7

        if random.random() < 0.2:
            header, char_set = get_context_header()
        else:
            char_set = random.choice([BINARY_CHARS, LETTER_CHARS[:2]])
            header = "" if char_set == BINARY_CHARS else alphabet_header(char_set)
        is_number_base = all(c.isdigit() for c in char_set)

        part1_phrase, op1, pat1 = get_random_atomic_for_composite(char_set, is_number_base, prefer_safe)
        part2_phrase, op2, pat2 = get_random_atomic_for_composite(char_set, is_number_base, prefer_safe)
        alpha1 = alpha2 = char_set

        # "and" between two beginnings, two endings or two lengths is refused as
        # ambiguous, so it is not supported wording
        if logic == "and" and op1 == op2 and op1 != "CONTAINS":
            continue

        # after a length, a bare "divisible by 3" could be about the length
        if op1 == "EXACT_LENGTH" and op2 == "DIVISIBLE_BY":
            part2_phrase = f"the value is {part2_phrase}"

        prompt = f"{header}{part1_phrase} {logic} {part2_phrase}"
        is_contradiction = detect_contradiction(prompt)

        must_accept, must_reject = CompositeOracleSolver.solve_composite(
            logic=logic,
            op1=op1, pat1=pat1, alpha1=alpha1,
            op2=op2, pat2=pat2, alpha2=alpha2,
            is_contradiction=is_contradiction,
        )

        category = f"Composite_{logic.upper()}"

        # an "and" that nothing satisfies is refused too
        if is_contradiction or (logic == "and" and not must_accept) or (not must_accept and not must_reject):
            _log.debug("test_skipped_phantom", prompt=prompt[:50])
            continue

        _log.debug("composite_test_generated", prompt=prompt[:50], category=category, logic=logic)

        tests.append({
            "prompt": prompt,
            "category": category,
            "expected_type": logic.upper(),
            "difficulty": "hard",
            "must_accept": ";".join(must_accept),
            "must_reject": ";".join(must_reject),
            "is_contradiction": "false",
        })
    
    _log.info("composite_tests_generated", count=len(tests))
    return tests


# =============================================================================
# MAIN GENERATOR
# =============================================================================

def generate_test_suite(target_count: int) -> List[Dict[str, Any]]:
    _log = structlog.get_logger()
    _log.info("test_generation_started", target_count=target_count)

    atomic_count = int(target_count * 0.4)
    numeric_count = int(target_count * 0.15)
    parity_count = int(target_count * 0.15)
    composite_count = target_count - atomic_count - numeric_count - parity_count

    all_tests = []
    all_tests.extend(generate_atomic_pattern_tests(atomic_count))
    all_tests.extend(generate_numeric_tests(numeric_count))
    all_tests.extend(generate_parity_tests(parity_count))
    all_tests.extend(generate_composite_tests(composite_count))

    seen = set()
    unique = []
    for test in all_tests:
        key = test["prompt"].lower().strip()
        if key not in seen:
            seen.add(key)
            unique.append(test)

    collision_count = len(all_tests) - len(unique)
    _log.info("tests_deduplicated", total=all_tests.count, unique=len(unique), collisions=collision_count)

    if len(unique) < target_count:
        remaining = target_count - len(unique)
        _log.info("collision_detected", generating_more=remaining)
        more = generate_test_suite(remaining)
        unique.extend(more)

    return unique[:target_count]


def export_to_csv(tests: List[Dict[str, Any]], filepath: str) -> None:
    _log = structlog.get_logger()
    fieldnames = ["prompt", "category", "expected_type", "difficulty", "must_accept", "must_reject", "is_contradiction"]
    
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(tests)
    
    _log.info("tests_exported", path=filepath, count=len(tests))


def main():
    parser = argparse.ArgumentParser(description="Generate large-scale DFA test suite with Oracle Logic")
    parser.add_argument("--output", "-o", type=str, default="generated_tests.csv", help="Output CSV file")
    parser.add_argument("--count", "-n", type=int, default=6000, help="Number of tests to generate")
    parser.add_argument("--log-file", type=str, default=None, help="Log file path (optional)")
    args = parser.parse_args()

    _log = structlog.get_logger()
    
    _log.info(
        "test_generator_started",
        timestamp=datetime.now().isoformat(),
        target_count=args.count,
        output_file=args.output,
    )

    tests = generate_test_suite(args.count)
    random.shuffle(tests)
    export_to_csv(tests, args.output)

    with_accept = sum(1 for t in tests if t.get("must_accept"))
    with_reject = sum(1 for t in tests if t.get("must_reject"))
    contradictions = sum(1 for t in tests if t.get("is_contradiction") == "true")

    _log.info(
        "test_generation_complete",
        total=len(tests),
        with_oracle_accept=with_accept,
        with_oracle_reject=with_reject,
        contradictions=contradictions,
        oracle_accept_coverage=round(with_accept / len(tests) * 100, 2) if tests else 0,
        oracle_reject_coverage=round(with_reject / len(tests) * 100, 2) if tests else 0,
    )


if __name__ == "__main__":
    main()
