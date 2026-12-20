"""Exercise helper-only changes with a synthetic caller around pinned upstream code."""

import json
from pathlib import Path

from .python_reviews import experiment
from .python_sources import SOURCES, cases, fetch


def run():
    for repo, name, params, predicate, original, mutant, rewrite in cases():
        if repo not in {"calendar", "pydatetime", "tomli"}:
            continue
        args = ", ".join(params)
        source = fetch(repo) + f"\n\ndef reviewed({args}):\n    return {name}({args})\n"
        if source.count(original) != 1:
            raise ValueError(f"Ambiguous edit in {name}")
        targets = [(repo, "reviewed", params, predicate)]
        variants = [
            ("equivalent", source.replace(original, rewrite), "VERIFIED"),
            ("synthetic", source.replace(original, mutant), "BLOCKED"),
        ]
        kind = "int" if name in {"_cmp", "_days_before_year"} else "bool"
        for result in experiment(source, targets, variants, result_type=kind):
            (finding,) = result["findings"]
            expected = "VERIFIED" if result["variant"] == "equivalent" else "REFUTED"
            if finding["status"] != expected or not finding["dependency_changed"]:
                raise AssertionError(result)
            yield {"source": SOURCES[repo][0], "helper": name, **result}


if __name__ == "__main__":
    output = Path("benchmarks/local/composition.json")
    output.parent.mkdir(exist_ok=True, parents=True)
    reports = list(run())
    output.write_text(json.dumps(reports, indent=2, sort_keys=True) + "\n")
    print(f"{len(reports)} helper-only reviews written to {output}")
