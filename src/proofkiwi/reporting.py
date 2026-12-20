"""Render a bounded, public projection of a private SpecVeto audit."""

from __future__ import annotations

import json
import re
from importlib.metadata import version

import z3

from .audit import audit
from .contracts import identifier
from .policy import manifest_path
from .revisions import resolve

MAX_FINDINGS = 100


def validate_options(timeout_ms: int, show: list[str], project: str) -> None:
    if not 1 <= timeout_ms <= 2147483647 or len(show) > 8 or len(project) > 512:
        raise ValueError("invalid review limits")
    for name in show:
        identifier(name)
        if len(name) > 64:
            raise ValueError("invalid display symbol")


def public_values(sample: dict, show: list[str]) -> dict:
    return {k: sample[k] for k in show if k in sample and abs(sample[k]) < 2**63}


def finding(goal: str, item: dict, show: list[str]) -> dict:
    # Only publish names from the trusted baseline. Added goals can contain secrets.
    public = {
        "goal": goal if item["baseline_check"] and len(goal) <= 160 else None,
        "change": item["status"],
        "baseline": item["baseline_check"],
        "candidate": item["candidate_check"],
        "binding_changed": item.get("binding_changed", False),
        "restricted_premises": item.get("excluded_by_premises") is not None,
    }
    for key in ("domain", "claim"):
        if key in item:
            public[key] = item[key]["kind"]
    examples = item.get("counterexamples", {})
    for kind, sample in (
        ("replay", examples.get("replay")),
        ("candidate", examples.get("candidate")),
        ("lost_input", item.get("domain", {}).get("old_only")),
        ("weaker_claim", item.get("claim", {}).get("new_only")),
        ("new_premise", item.get("excluded_by_premises")),
    ):
        if sample is None:
            continue
        public["witness"] = {
            "kind": kind,
            "values": public_values(sample, show),
        }
        break
    return public


def review(
    base: str, head: str, project: str, mode: str, timeout_ms: int, show: list[str]
) -> dict:
    report = {
        "schema": "proofkiwi-review/1",
        "version": version("proofkiwi"),
        "solver": z3.get_version_string(),
        "status": "INVALID",
        "mode": mode,
        "findings": [],
    }
    try:
        validate_options(timeout_ms, show, project)
        scope = manifest_path(project)
        report["project"] = scope
        for name, ref in (("base", base), ("head", head)):
            # Preserve missing SHA references for reproduction, never raw ref names.
            report[name] = (
                ref if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", ref) else resolve(ref)
            )
        report["reproduce"] = (
            f"proofkiwi review --base {report['base']} --head {report['head']} "
            f"--project {scope} --mode {mode} --timeout-ms {timeout_ms}"
            + "".join(f" --show {key}" for key in show)
        )
        result = audit(
            base=report["base"], head=report["head"], project=scope, timeout_ms=timeout_ms
        )
    except (ValueError, OSError, RecursionError, OverflowError, z3.Z3Exception):
        # Parser and Git diagnostics may include untrusted strings or private values.
        return report
    blocked = result["blocked"]
    return dict(
        report,
        status=result["status"],
        policy_changed=result["policy_changed"],
        affected=len(blocked),
        findings=[finding(g, result["results"][g], show) for g in blocked[:MAX_FINDINGS]],
    )


def markdown(report: dict) -> str:
    lines = [
        f"## ProofKiwi · {report['status']}",
        "",
        f"Mode **{report['mode']}** · ProofKiwi {report['version']} · Z3 {report['solver']}",
        "",
    ]
    if "project" in report:
        lines.append(f"Manifest `{report['project']}`")
    if report["status"] == "INVALID":
        lines.append("Check both commits, the manifest and baseline consistency locally.")
    if report["status"] == "UNKNOWN":
        lines.append("The solver was inconclusive. Review the query budget.")
    if report.get("policy_changed"):
        lines.append("**Protected policy changed.** Review the workflow and policy trees.")
    if report["findings"]:
        lines.extend(["", "| Goal | Finding | Candidate | Witness |", "|---|---|---|---|"])
        for item in report["findings"]:
            changes = [item["change"]]
            for key in ("domain", "claim"):
                if key in item and item[key] != "EQUIVALENT":
                    changes.append(item[key])
            if item["binding_changed"]:
                changes.append("binding changed")
            if item["restricted_premises"]:
                changes.append("restricted premises")
            sample = item.get("witness")
            witness = "—"
            if sample:
                values = (
                    json.dumps(sample["values"], sort_keys=True)
                    if sample["values"]
                    else "hidden"
                )
                witness = f"{sample['kind']} `{values}`"
            lines.append(
                f"| `{item['goal'] or '(withheld)'}` | {', '.join(changes)} "
                f"| {item['candidate'] or '—'} | {witness} |"
            )
        if report["affected"] > MAX_FINDINGS:
            lines.append(f"\nShowing {MAX_FINDINGS} of {report['affected']} affected goals.")
    if "reproduce" in report:
        lines.extend(["", "### Reproduce locally", "", "```sh", report["reproduce"], "```"])
    return "\n".join(lines) + "\n"
