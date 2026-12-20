"""Generate labelled evaluation inputs independently of the solver and training examples."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass


@dataclass(frozen=True)
class Pair:
    name: str
    alert: bool
    rationale: str
    before: dict
    after: dict


LABELS = {
    "safe": (False, "The budget still covers every request, and no obligation is lost."),
    "loss": (True, "The revised promise permits equality or removes a promised bound."),
    "premise": (True, "An originally valid input is no longer considered."),
    "modules": (True, "The producer still meets its own floor but the consumer can fail."),
    "equivalent": (False, "The integer inequalities describe the same set."),
}


def pairs():
    for category, (alert, reason) in LABELS.items():
        for i in range(20):
            n = (7, 17, 100, 4096)[i // 5]
            variant = i % 5
            before = {
                "name": "Batch",
                "schema": "proofkiwi/1",
                "variables": {"size": "int", "budget": "int", "legacy": "bool"},
                "premises": {
                    "batch.range": f"1 <= size <= {n}",
                    "pool.capacity": {
                        "file": "settings.json",
                        "key": "budget",
                        "variable": "budget",
                        "unit": "items",
                    },
                },
                "goals": {
                    "pool.available": {"claim": "budget >= 1", "requires": ["pool.capacity"]},
                    "batch.fits": {
                        "claim": "size < budget",
                        "requires": ["batch.range", "pool.available"],
                    },
                },
            }
            base = {"project": before, "budget": n + 4}
            candidate = deepcopy(base)
            project = candidate["project"]
            target = project["goals"]["batch.fits"]
            if category == "safe":
                if variant == 4:
                    del project["variables"]["legacy"]
                else:
                    candidate["budget"] = n + (1, 2, 5, 8)[variant]
            elif category == "loss":
                if variant == 4:
                    del project["goals"]["batch.fits"]
                else:
                    target["claim"] = (
                        "size <= budget",
                        "size < budget + 2",
                        "True",
                        "size < budget or size == 1",
                    )[variant]
            elif category == "premise":
                project["premises"]["batch.range"] = (
                    f"1 <= size < {n}",
                    f"2 <= size <= {n}",
                    f"size == {n}",
                    "size == 1",
                    f"1 <= size <= {n} and size != 2",
                )[variant]
            elif category == "modules":
                candidate["budget"] = (1, 2, n - 1, n, 3)[variant]
            else:
                target["claim"] = (
                    "budget > size",
                    "size + 1 <= budget",
                    "budget - size >= 1",
                    "not (size >= budget)",
                    "size - budget < 0",
                )[variant]
            yield Pair(f"{category}-{i:02d}", alert, reason, base, candidate)
