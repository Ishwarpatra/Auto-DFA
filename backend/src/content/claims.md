# Claims for a teacher to check

Every factual statement shown to students. Nothing here has been checked by a teacher yet; the
content is marked `reviewed: false` until it has been. The tests fail if lesson text and this
list differ.

## DFA lesson

- `dfa-01` An alphabet is a finite, non-empty set of symbols, for example {0, 1}.
- `dfa-02` A string over an alphabet is a finite sequence of its symbols.
- `dfa-03` The empty string, written ε, has no symbols, so its length is 0.
- `dfa-04` A language over an alphabet is a set of strings over that alphabet.
- `dfa-05` A deterministic finite automaton (DFA) has a finite set of states, an alphabet, a transition function, one start state and a set of accepting states.
- `dfa-06` The transition function gives exactly one next state for every state and symbol.
- `dfa-07` Some books let a DFA diagram leave arrows out and read a missing arrow as rejection, but the exercises here ask for every arrow.
- `dfa-08` A DFA starts in the start state and reads a string one symbol at a time, from left to right, following one arrow for each symbol.
- `dfa-09` It accepts the string if it is in an accepting state after the last symbol, and otherwise it rejects the string.
- `dfa-10` So a DFA accepts the empty string exactly when its start state is accepting.
- `dfa-11` The language of a DFA is the set of all strings it accepts.
- `dfa-12` A language is called regular if some DFA accepts exactly that language.
- `dfa-13` First write a few strings that are in the language and a few that are not.
- `dfa-14` Then ask what the machine must remember about the symbols it has already read.
- `dfa-15` Make one state for each thing worth remembering, and write down what each state means.
- `dfa-16` For each state and symbol, ask: I know this, I have just read that, so what do I know now?
- `dfa-17` Here the machine must remember whether 10 has appeared, and if it has not, whether the last symbol was 1.
- `dfa-18` A trap state, also called a dead state, is a non-accepting state whose arrows all lead back to itself.
- `dfa-19` Once a DFA has entered a trap state it cannot accept, whatever it reads next.
- `dfa-20` In the next example, a string whose first symbol is 0, or whose second symbol is 1, can never begin with 10 however it goes on, so the machine needs a trap state.
- `dfa-21` A DFA has only finitely many states, so it cannot keep an exact count that grows without limit.
- `dfa-22` It can still remember whether a count is even or odd, because that takes only two values.
- `dfa-23` Try the machine on strings inside the language and outside it, including the empty string.
- `dfa-24` Passing some tests does not prove a machine right, so the exercises here compare your machine with a correct one on strings of every length.
- `dfa-25` The machine above accepts the strings of 0s and 1s that end with 10.

## Minimisation lesson

- `min-01` Two different DFAs can accept exactly the same language.
- `min-02` A minimal DFA for a language has the fewest states of all DFAs that accept it.
- `min-03` A regular language has only one minimal DFA with every arrow, apart from the names of its states.
- `min-04` A state is unreachable if no string leads to it from the start state.
- `min-05` Removing unreachable states does not change the language.
- `min-06` Two states p and q are equivalent if, for every string w, reading w from p ends in an accepting state exactly when reading w from q does.
- `min-07` If some string is accepted from one of them and rejected from the other, they are distinguishable, and that string is called a distinguishing string.
- `min-08` The table-filling method marks every pair of distinguishable states.
- `min-09` First mark each pair in which one state is accepting and the other is not, because the empty string tells them apart.
- `min-10` Then mark a pair p, q if some symbol leads from p and from q to a pair that is already marked.
- `min-11` Repeat this round after round until a round marks nothing new.
- `min-12` The pairs that are still unmarked are equivalent.
- `min-13` Merge each group of equivalent states into one state, and point each arrow at the group that holds its old target.
- `min-14` The states in a group are either all accepting or all non-accepting, and the merged state is the same kind.
- `min-15` The new start state is the group that holds the old start state.
- `min-16` This machine reads a binary number and keeps its remainder after division by 4, counting the empty string as 0.
- `min-17` States r1 and r3 are both non-accepting and go to the same state on every symbol, so no string can tell them apart.
- `min-18` In this machine no string leads from the start state to q2, so q2 is removed before the table is filled.
- `min-19` Put two strings in the same class if, whatever string is added to the end of both, the results are both in the language or both outside it.
- `min-20` The Myhill-Nerode theorem says that a language is regular exactly when there are finitely many such classes.
- `min-21` For a regular language, the number of classes equals the number of states of its minimal DFA with every arrow.

## NFA lesson

- `nfa-01` A nondeterministic finite automaton (NFA) has states, an alphabet, transitions, one start state and a set of accepting states, like a DFA.
- `nfa-02` The difference is that a state may have no arrow, one arrow or several arrows for the same symbol.
- `nfa-03` An NFA accepts a string if at least one way of following the arrows reads the whole string and ends in an accepting state.
- `nfa-04` If there is no such way, the NFA rejects the string.
- `nfa-05` A path that reaches a state with no arrow for the next symbol and no ε move stops there and cannot accept.
- `nfa-06` On a 1, state q0 can stay where it is or move to q1, which amounts to guessing that the last two symbols have started.
- `nfa-07` A wrong guess does no harm, because one successful path is enough.
- `nfa-08` An ε move lets an NFA change state without reading a symbol.
- `nfa-09` The ε-closure of a set of states is that set together with every state that can be reached from it using ε moves alone.
- `nfa-10` ε moves make it easy to accept either of two languages: a new start state has an ε move to the start of a machine for each one.
- `nfa-11` This machine accepts the strings made only of 0s and the strings made only of 1s, including the empty string.
- `nfa-12` Its start state p has an ε move to q, which reads 0s, and another to r, which reads 1s.
- `nfa-13` A DFA can be read as an NFA that has exactly one choice everywhere.
- `nfa-14` For every NFA there is a DFA that accepts the same language, so NFAs accept exactly the regular languages.
- `nfa-15` Nondeterminism can make a machine much smaller and easier to design, but it does not let it accept any new language.
- `nfa-16` The subset construction builds a DFA each of whose states stands for a set of NFA states.
- `nfa-17` The DFA starts in the set that is the ε-closure of the NFA's start state.
- `nfa-18` To find where a set goes on a symbol, collect every state that an arrow with that symbol reaches from any state in the set, and then take the ε-closure of the result.
- `nfa-19` A set is accepting if it contains at least one accepting state of the NFA.
- `nfa-20` Only the sets that can be reached from the start set need to be built.
- `nfa-21` The empty set, when it appears, is a trap state.
- `nfa-22` An NFA with n states has at most 2 to the power n different sets, so the DFA never needs more states than that.
- `nfa-23` The DFA built this way is not always minimal.
- `nfa-24` Converting the first example gives three reachable sets: {q0}, {q0, q1} and {q0, q1, q2}.
- `nfa-25` In the second example the DFA starts in {p, q, r}, the ε-closure of p, and a string holding both 0 and 1 leads to the empty set.

## Questions and hints

- `ex-01` Adding a bit d on the right turns the number v into 2v + d.
- `ex-02` The empty string counts as the number 0.
- `ex-03` Think about a trap state.
- `ex-04` First think of the machine for strings that do contain 11.
- `ex-05` Start by listing the states that some string can reach.
- `ex-06` Fill the table.
- `ex-07` Compare the arrows leaving q0 and q3.

## Conventions the marking and explanations follow

- `con-01` A machine submitted as an answer must have exactly one arrow for each state and symbol.
- `con-02` A minimal DFA is counted with its trap state, if the language needs one.
- `con-03` The empty string read as a number is 0, so it is divisible by every number.
- `con-04` The product of no digits is 1, so the empty string has an odd product.
- `con-05` A state is described as hopeless when no string read from it leads to an accepting state.
- `con-06` The exam-level argument is induction on the length of the string: each state's description is true of every string that reaches it.
- `con-07` The "mistake" shown in an explanation is one moved arrow with a string it gets wrong. It is not claimed to be a common mistake.
- `con-08` An NFA answer may have at most 8 states.
- `con-09` A DFA given for an NFA is correct if it accepts the same strings; it need not be the one the subset construction builds.

## Syllabus lists

- `syl-01` Each university's topic list in `syllabi/` was transcribed from the table in RESEARCH.md, which was made from the linked documents. A topic left out is one the list read does not name; a teacher may still cover it.
- `syl-02` No university's unit order is confirmed.
- `syl-03` The broad order (finite automata, then grammars and pushdown automata, then Turing machines and undecidability) is common to all the lists read.
- `syl-04` The KIIT 2026 syllabus drops Moore and Mealy machines, Arden's theorem, Myhill-Nerode and decision properties, and adds state elimination and CYK.
- `syl-05` Which KIIT version applies to students admitted in 2024 and 2025 is not confirmed.
- `syl-06` Decision properties, state elimination and CYK were compared for KIIT only.
- `syl-07` The KIIT 2026 unit list does not name the Chomsky hierarchy.
- `syl-08` Some lists were read from one branch's syllabus; each university's file says which branch, or that it is not recorded.
