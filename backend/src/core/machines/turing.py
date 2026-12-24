"""
The deterministic Turing machine, run with a step limit.

The tape is endless both ways, the head moves left or right on every step, the
machine stops on entering an accept state, and it rejects when no move applies.
"""
from typing import Dict, Iterator, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, model_validator

from .limits import (
    MAX_STATES, MAX_STEPS, MAX_TAPE_SYMBOLS, MachineError, check_names, check_symbols, check_word,
)

Config = Tuple[str, int, frozenset]  # state, head, {(position, symbol)} of the non-blank cells
Move = Tuple[str, str, Literal["L", "R"]]  # next state, symbol to write, direction


def _cell_hash(position: int, symbol: str) -> int:
    # Positions are numbered from 0 first: hash(-1) == hash(-2) in Python.
    return hash((2 * position if position >= 0 else -2 * position - 1, symbol))


class TuringMachine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    machine: Literal["tm"] = "tm"
    states: List[str]
    alphabet: List[str]
    tape_alphabet: List[str]
    blank: str
    start_state: str
    accept_states: List[str]
    transitions: Dict[str, Dict[str, Move]]  # state -> symbol read -> move

    @model_validator(mode="after")
    def validate_integrity(self):
        check_names(self.states, "state", MAX_STATES)
        check_symbols(self.alphabet)
        check_symbols(self.tape_alphabet, "tape symbol", MAX_TAPE_SYMBOLS)
        states, tape = set(self.states), set(self.tape_alphabet)
        if not tape.issuperset(self.alphabet):
            raise MachineError("Every input symbol must also be in the tape alphabet.")
        if self.blank not in tape or self.blank in self.alphabet:
            raise MachineError("The blank must be in the tape alphabet and not in the input alphabet.")
        if self.start_state not in states:
            raise MachineError("The start state is not one of the states.")
        if not states.issuperset(self.accept_states):
            raise MachineError("An accept state is not one of the states.")
        for state, row in self.transitions.items():
            if state not in states:
                raise MachineError("A transition leaves a state that does not exist.")
            if row and state in self.accept_states:
                raise MachineError("An accept state stops the machine, so it can have no transitions.")
            for read, (target, write, _) in row.items():
                if read not in tape or write not in tape:
                    raise MachineError("A transition uses a symbol that is not in the tape alphabet.")
                if target not in states:
                    raise MachineError("A transition goes to a state that does not exist.")
        return self

    # --- the Machine interface (machines/base.py) ---

    def start(self, word: str) -> Config:
        return self.start_state, 0, frozenset(enumerate(word))

    def moves(self, config: Config, word: str) -> Iterator[Config]:
        state, head, cells = config
        tape = dict(cells)
        move = self.transitions.get(state, {}).get(tape.get(head, self.blank))
        if move is None:
            return
        target, write, direction = move
        tape.pop(head, None)
        if write != self.blank:
            tape[head] = write
        yield target, head + (1 if direction == "R" else -1), frozenset(tape.items())

    def is_accepting(self, config: Config, word: str) -> bool:
        return config[0] in self.accept_states

    # --- running a word ---

    def _write(self, tape: Dict[int, str], head: int, symbol: str) -> None:
        if symbol == self.blank:
            tape.pop(head, None)
        else:
            tape[head] = symbol

    def _tape_after(self, word: str, path: List[dict]) -> Dict[int, str]:
        tape, head = dict(enumerate(word)), 0
        for step in path:
            self._write(tape, head, step["wrote"])
            head = step["head"]
        return tape

    def run(self, word: str, max_steps: int = MAX_STEPS) -> dict:
        """
        One of four outcomes. "loops" means a whole configuration came back, so
        the machine never halts. "undecided" means it was still running at the
        limit. Neither is a rejection.
        """
        check_word(word, self.alphabet)
        tape = dict(enumerate(word))
        state, head = self.start_state, 0
        path: List[dict] = []
        repeats: Optional[int] = None
        # A running hash of the tape, so that configurations can be remembered cheaply.
        mark = 0
        for position, symbol in tape.items():
            mark ^= _cell_hash(position, symbol)
        seen: Dict[tuple, List[int]] = {(state, head, mark): [0]}  # every step with that key

        while True:
            if state in self.accept_states:
                outcome = "accepted"
                break
            read = tape.get(head, self.blank)
            move = self.transitions.get(state, {}).get(read)
            if move is None:
                outcome = "rejected"
                break
            if len(path) >= max_steps:
                outcome = "undecided"
                break
            state, write, direction = move
            if read != self.blank:
                mark ^= _cell_hash(head, read)
            if write != self.blank:
                mark ^= _cell_hash(head, write)
            self._write(tape, head, write)
            head += 1 if direction == "R" else -1
            path.append({"state": state, "head": head, "wrote": write, "move": direction})

            alike = seen.setdefault((state, head, mark), [])
            # Equal hashes are not proof: rebuild each earlier tape and compare.
            repeats = next((step for step in alike if self._tape_after(word, path[:step]) == tape), None)
            if repeats is not None:
                outcome = "loops"
                break
            alike.append(len(path))

        first, last = (min(tape), max(tape)) if tape else (0, -1)
        result = {
            "machine": "tm",
            "word": word,
            "outcome": outcome,
            "limit": max_steps,
            "tape": list(word),
            "path": path,
            "final_tape": {"first": first, "cells": [tape.get(i, self.blank) for i in range(first, last + 1)]},
        }
        if repeats is not None:
            result["repeats_step"] = repeats
        return result
