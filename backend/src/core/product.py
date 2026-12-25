from typing import List, Dict
from .models import DFA

def _unused_name(base: str, taken) -> str:
    """base, or base with a suffix, so that it does not collide with an existing state."""
    name, i = base, 1
    while name in taken:
        name, i = f"{base}{i}", i + 1
    return name


class ProductConstructionEngine:
    def minimize(self, dfa: DFA) -> DFA:
        """
        Minimal complete DFA for the same language (partition refinement).

        Missing transitions are first made explicit, so that "no transition" and
        "a state that can never accept" are recognised as the same thing.
        """
        if not dfa.states: return dfa
        dfa = self.complete_dfa(dfa)

        # 1. Remove unreachable states
        reachable = {dfa.start_state}
        queue = [dfa.start_state]
        while queue:
            s = queue.pop()
            for char in dfa.alphabet:
                nxt = dfa.transitions[s][char]
                if nxt not in reachable:
                    reachable.add(nxt)
                    queue.append(nxt)

        relevant_states = sorted(reachable)
        accept_set = set(dfa.accept_states) & reachable

        # 2. Start from accept / reject and split until nothing changes.
        # Accepting states are numbered first.
        block = {s: 0 if s in accept_set else 1 for s in relevant_states}
        count = len(set(block.values()))
        while True:
            ids: Dict[tuple, int] = {}
            refined = {}
            for s in sorted(relevant_states, key=lambda s: block[s]):
                signature = (block[s], tuple(block[dfa.transitions[s][c]] for c in dfa.alphabet))
                refined[s] = ids.setdefault(signature, len(ids))
            block = refined
            if len(ids) == count:
                break
            count = len(ids)

        partitions: List[List[str]] = [[] for _ in range(count)]
        for s in relevant_states:
            partitions[block[s]].append(s)

        # 3. Reconstruct minimized DFA
        names = []
        for i, p in enumerate(partitions):
            rep = p[0]
            # A reject state that only leads to itself is the "dead" sink
            is_dead = rep not in accept_set and all(block[dfa.transitions[rep][c]] == i for c in dfa.alphabet)
            name = "dead" if is_dead and count > 1 else f"s{i}"
            # Preserve the original start state name if it looks like q0. A combined
            # machine starts in a pair such as "q0|q0", which is called q0 as well.
            if dfa.start_state in p and dfa.start_state.startswith("q"):
                name = "q0" if "|" in dfa.start_state else dfa.start_state
            names.append(name)

        new_transitions = {
            names[i]: {c: names[block[dfa.transitions[p[0]][c]]] for c in dfa.alphabet}
            for i, p in enumerate(partitions)
        }

        return DFA(
            reasoning=(dfa.reasoning or "") + " (minimized)",
            states=sorted(names),
            alphabet=dfa.alphabet,
            transitions=new_transitions,
            start_state=names[block[dfa.start_state]],
            accept_states=sorted(names[i] for i, p in enumerate(partitions) if p[0] in accept_set)
        )

    def combine(self, dfa1: DFA, dfa2: DFA, operation: str) -> DFA:
        print(f"\n[Product Engine] Combining DFAs via {operation}...")
        
        # 1. Normalize Alphabets
        if set(dfa1.alphabet) != set(dfa2.alphabet):
            raise ValueError(f"Alphabet Mismatch: {dfa1.alphabet} vs {dfa2.alphabet}")
        alphabet = sorted(dfa1.alphabet)
        dfa1, dfa2 = self.complete_dfa(dfa1), self.complete_dfa(dfa2)

        # 2. Generate Product States
        start_node = (dfa1.start_state, dfa2.start_state)
        names = {start_node: f"{start_node[0]}|{start_node[1]}"}
        taken = set(names.values())
        queue = [start_node]
        new_transitions: Dict[str, Dict[str, str]] = {}
        new_accept_states = []

        while queue:
            node = queue.pop()
            curr1, curr2 = node
            curr_name = names[node]

            # Determine Acceptance
            accept1 = curr1 in dfa1.accept_states
            accept2 = curr2 in dfa2.accept_states
            if (operation == "AND" and accept1 and accept2) or (operation == "OR" and (accept1 or accept2)):
                new_accept_states.append(curr_name)

            # Calculate Transitions
            new_transitions[curr_name] = {}
            for char in alphabet:
                next_node = (dfa1.transitions[curr1][char], dfa2.transitions[curr2][char])
                if next_node not in names:
                    names[next_node] = _unused_name(f"{next_node[0]}|{next_node[1]}", taken)
                    taken.add(names[next_node])
                    queue.append(next_node)
                new_transitions[curr_name][char] = names[next_node]

        raw_product = DFA(
            reasoning=f"Combined ({dfa1.reasoning}) {operation} ({dfa2.reasoning})",
            states=sorted(names.values()),
            alphabet=alphabet,
            transitions=new_transitions,
            start_state=names[start_node],
            accept_states=sorted(new_accept_states)
        )

        # 🟢 MINIMIZE: Clean up "useless" redundant states immediately
        return self.minimize(raw_product)

    def complete_dfa(self, dfa: DFA) -> DFA:
        """
        Make DFA fully-defined by adding a trap state for missing transitions.
        
        This is CRITICAL for inversion: if a DFA has incomplete transitions,
        inverting it (swapping accept/reject) will produce incorrect results
        because strings that would have "fallen off" the DFA are now incorrectly
        handled.
        
        Example: A DFA for "contains 'ab'" might not have transitions from
        all states for all symbols. Without completion, NOT("contains 'ab'")
        would fail to reject strings correctly.
        """
        # Check if already complete
        missing = False
        for state in dfa.states:
            for sym in dfa.alphabet:
                if sym not in dfa.transitions.get(state, {}):
                    missing = True
                    break
            if missing:
                break
        
        if not missing:
            return dfa  # Already complete
        
        # Add trap state
        trap_state = _unused_name("q_trap", set(dfa.states))
        new_states = dfa.states + [trap_state]
        
        # Copy transitions and fill gaps
        new_transitions = {s: dict(dfa.transitions.get(s, {})) for s in dfa.states}
        new_transitions[trap_state] = {}
        
        for state in new_states:
            for sym in dfa.alphabet:
                if sym not in new_transitions.get(state, {}):
                    if state not in new_transitions:
                        new_transitions[state] = {}
                    new_transitions[state][sym] = trap_state
        
        print(f"   -> [Complete] Added trap state for {sum(1 for s in new_states for sym in dfa.alphabet if new_transitions[s][sym] == trap_state)} missing transitions")
        
        return DFA(
            reasoning=dfa.reasoning + " (completed)",  # type: ignore[operator]  # reasoning is "" unless given
            states=sorted(new_states),
            alphabet=dfa.alphabet,
            transitions=new_transitions,
            start_state=dfa.start_state,
            accept_states=dfa.accept_states  # Trap state is NOT accepting
        )

    def invert(self, dfa: DFA) -> DFA:
        """
        Invert a DFA (NOT logic) - swap accepting and non-accepting states.
        
        The DFA must be completed first with all transitions defined across
        the alphabet; otherwise, implicit rejects would fail to invert into accepts.
        """
        print(f"\n[Product Engine] Inverting DFA (NOT logic)...")
        
        # Complete transition table before state inversion
        completed_dfa = self.complete_dfa(dfa)
        
        new_accept_states = [s for s in completed_dfa.states if s not in completed_dfa.accept_states]
        return DFA(
            reasoning=f"NOT ({completed_dfa.reasoning})",
            states=completed_dfa.states,
            alphabet=completed_dfa.alphabet,
            transitions=completed_dfa.transitions,
            start_state=completed_dfa.start_state,
            accept_states=sorted(new_accept_states)
        )