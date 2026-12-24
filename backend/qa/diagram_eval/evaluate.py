"""
How often does a model read a diagram correctly?

Run by hand, never by CI: it asks the model named in the environment, exactly as
the server would (.env.example lists the settings). A cloud model receives every
picture in cases/ and may cost money.

    python backend/qa/diagram_eval/evaluate.py --set score

Each picture in cases/ has an answer file of the same name. Change the prompt
with the "tune" pictures and quote the figures for the "score" ones.
"""
import argparse
import base64
import json
import sys
import time
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from core.diagram_reading import DiagramRefused, image_type, missing_arrows  # noqa: E402
from core.models import DFA  # noqa: E402
from core.teaching.compare import find_difference  # noqa: E402
from core.vision import ReaderUnavailable, VisionAgent  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases"
OUTCOMES = ["exact", "refused", "unreadable reply", "silently wrong", "wrong, gaps listed", "no answer"]


def load_cases(folder: Path) -> list:
    cases = []
    for answer in sorted(folder.glob("*.json")):
        picture = next(p for p in sorted(folder.glob(f"{answer.stem}.*")) if p.suffix != ".json")
        cases.append({"name": answer.stem, "image": picture, **json.loads(answer.read_text(encoding="utf-8"))})
    return cases


def is_exact(read, truth: dict) -> bool:
    """The same state names, start, accepting states, alphabet and arrows."""
    def arrows(transitions):
        return {(state, symbol, to) for state, row in transitions.items() for symbol, to in row.items()}

    return (
        set(read.states) == set(truth["states"])
        and set(read.alphabet) == set(truth["alphabet"])
        and read.start_state == truth["start_state"]
        and set(read.accept_states) == set(truth["accept_states"])
        and arrows(read.transitions) == arrows(truth["transitions"])
    )


def gaps(truth: dict) -> set:
    """The (state, symbol) pairs with no arrow in the picture itself."""
    return {
        (state, symbol)
        for state in truth["states"]
        for symbol in truth["alphabet"]
        if symbol not in truth["transitions"].get(state, {})
    }


def same_language(truth: dict, read: DFA) -> str:
    """Whether both accept the same strings, of every length: "yes", "no" or "not measured"."""
    try:
        return "yes" if find_difference(DFA(**truth), read) is None else "no"
    except ValueError:  # different alphabets, or too large: nothing is known
        return "not measured"


def outcome(case: dict, agent: VisionAgent) -> tuple:
    """(outcome, same language). The second is None when there is no pair to compare."""
    data = case["image"].read_bytes()
    try:
        read = agent.process_image(base64.b64encode(data).decode("ascii"), image_type(data))
    except DiagramRefused as refusal:
        # Garbage is not a judgement about the picture, so it earns nothing on a "refuse" one.
        return ("unreadable reply" if refusal.problems[0]["code"] == "unreadable" else "refused"), None
    except ReaderUnavailable:
        return "no answer", None
    # A "refuse" picture has no right machine.
    if "dfa" not in case:
        return "silently wrong", None
    same = same_language(case["dfa"], read)
    if is_exact(read, case["dfa"]):
        return "exact", same
    # A gap the picture has too warns nobody: the user expects to see it listed.
    listed = {(gap["state"], gap["symbol"]) for gap in missing_arrows(read)}
    return ("wrong, gaps listed" if listed - gaps(case["dfa"]) else "silently wrong"), same


def run(cases: list, agent: VisionAgent, runs: int) -> list:
    results = []
    for case in cases:
        for _ in range(runs):
            began = time.monotonic()
            result, same = outcome(case, agent)
            results.append({
                "name": case["name"], "kind": case["kind"], "set": case["set"],
                "outcome": result, "same_language": same, "seconds": time.monotonic() - began,
            })
    return results


def report(results: list) -> str:
    lines = []
    for group in sorted({(r["set"], r["kind"]) for r in results}):
        mine = [r for r in results if (r["set"], r["kind"]) == group]
        answered = [r for r in mine if r["outcome"] != "no answer"]
        lines.append(f"set {group[0]}, kind {group[1]}: {len(mine)} runs")
        for name in OUTCOMES[:-1]:
            count = sum(r["outcome"] == name for r in answered)
            lines.append(f"  {name}: {count} of {len(answered)}")
        lines.append(f"  no answer (service down or too slow): {len(mine) - len(answered)} of {len(mine)}")
        # Renamed states or a different shape can still accept the same strings.
        pairs = [r["same_language"] for r in mine if r["same_language"] is not None]
        if pairs:
            unknown = pairs.count("not measured")
            lines.append(
                f"  same language: {pairs.count('yes')} of {len(pairs) - unknown} machines compared, "
                f"{unknown} not measured"
            )
        lines.append(f"  median time: {median(r['seconds'] for r in mine):.1f} s")
    lines.append('A "refuse" picture is right when it is refused; any machine for it is wrong.')
    return "\n".join(lines)


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--set", choices=["tune", "score"], help="only these pictures")
    parser.add_argument("--runs", type=int, default=3, help="readings of each picture")
    parser.add_argument("--timeout", type=float, default=50, help="seconds for one reading; the server allows 50")
    parser.add_argument("--details", action="store_true", help="print every run")
    options = parser.parse_args(arguments)

    agent = VisionAgent(time_limit=options.timeout)
    models = [f"{type(p).__name__}: {m}" for p in agent.providers for m in p.get_models()]
    if not models:
        print("No model is named, so nothing was asked. See .env.example.")
        return 2
    print("Asking " + ", ".join(models))

    cases = [c for c in load_cases(options.cases) if options.set in (None, c["set"])]
    results = run(cases, agent, options.runs)
    if options.details:
        for r in results:
            same = f", same language: {r['same_language']}" if r["same_language"] else ""
            print(f"{r['name']}: {r['outcome']}{same} ({r['seconds']:.1f} s)")
    print(report(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
