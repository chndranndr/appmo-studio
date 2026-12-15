"""Commercial License & Provenance Audit Gatekeeper (Phase 3 / V1).

Verifies that commercial builds and training runs have:
1. 0% contamination from non-commercial R&D datasets (GigaMIDI, MidiCaps, Aria-MIDI, ml/data/rd/).
2. 0% GPL/copyleft runtime dependencies (e.g., musiclang-predict) in backend manifests.
3. Valid commercial license tags on all commercial dataset manifests.

Usage:
  uv run --project services/api python ml/scripts/audit_license.py --repo-root .
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ALLOWED_COMMERCIAL_LICENSES = {
    "CC0-1.0",
    "Public-Domain",
    "MIT",
    "Apache-2.0",
    "BSD-3-Clause",
    "APPMO-Commissioned",
}

FORBIDDEN_PACKAGES = {
    "musiclang-predict",
    "musiclang",
}

FORBIDDEN_DATA_TOKENS = (
    "ml/data/rd",
    "ml\\data\\rd",
    "gigamidi",
    "midicaps",
    "aria-midi",
    "cc-by-sa",
    "non-commercial",
    "gpl-3",
    "gplv3",
)


def _scan_text_for_forbidden(text: str, source_label: str) -> list[str]:
    lower = text.lower()
    issues: list[str] = []
    for tok in FORBIDDEN_DATA_TOKENS:
        if tok in lower:
            issues.append(f"{source_label}: forbidden non-commercial/copyleft token '{tok}' found")
    return issues


def audit_repository(
    repo_root: Path,
    commercial_manifest: Path | None = None,
) -> dict:
    """Run full commercial compliance audit and return a structured report."""
    violations: list[str] = []
    checks_passed: list[str] = []

    # 1. Check backend dependencies (pyproject.toml)
    pyproject_path = repo_root / "services" / "api" / "pyproject.toml"
    if pyproject_path.exists():
        content = pyproject_path.read_text(encoding="utf-8").lower()
        found_bad = [pkg for pkg in FORBIDDEN_PACKAGES if pkg in content]
        if found_bad:
            violations.append(f"pyproject.toml contains forbidden GPL packages: {found_bad}")
        else:
            checks_passed.append("pyproject.toml: 0 GPL/copyleft packages")
    else:
        violations.append(f"Missing backend pyproject.toml at {pyproject_path}")

    # 2. Check ML training configs for R&D contamination
    configs_dir = repo_root / "ml" / "configs"
    if configs_dir.exists():
        for cfg_file in sorted(configs_dir.glob("*.yaml")):
            text = cfg_file.read_text(encoding="utf-8")
            # Ignore comment lines so explanatory notes like "# exclude GigaMIDI" don't false-positive
            active_lines = "\n".join(
                line for line in text.splitlines() if not line.lstrip().startswith("#")
            )
            cfg_issues = _scan_text_for_forbidden(active_lines, str(cfg_file.name))
            if cfg_issues:
                violations.extend(cfg_issues)
            else:
                checks_passed.append(f"config/{cfg_file.name}: clean commercial paths")

    # 3. Check commercial dataset directory / explicit manifest
    commercial_dir = repo_root / "ml" / "data" / "commercial"
    manifests_to_check: list[Path] = []
    if commercial_manifest is not None:
        manifests_to_check.append(commercial_manifest)
    elif commercial_dir.exists():
        manifests_to_check.extend(sorted(commercial_dir.rglob("*manifest*.json")))
        manifests_to_check.extend(sorted(commercial_dir.rglob("*manifest*.jsonl")))

    if not manifests_to_check:
        checks_passed.append("ml/data/commercial: no contaminated manifests present")
    else:
        for mpath in manifests_to_check:
            if not mpath.exists():
                violations.append(f"Commercial manifest not found: {mpath}")
                continue
            raw = mpath.read_text(encoding="utf-8")
            violations.extend(_scan_text_for_forbidden(raw, str(mpath)))

            # Parse JSON / JSONL entries and verify license & split fields if present
            entries: list[dict] = []
            if mpath.suffix == ".jsonl":
                for ln in raw.splitlines():
                    ln = ln.strip()
                    if ln:
                        entries.append(json.loads(ln))
            else:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    entries = parsed
                elif isinstance(parsed, dict):
                    entries = parsed.get("items", [parsed])

            for idx, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    continue
                split = entry.get("split")
                if split is not None and split != "commercial":
                    violations.append(f"{mpath.name}[{idx}]: invalid split '{split}' (must be 'commercial')")
                lic = entry.get("license")
                if lic is not None and lic not in ALLOWED_COMMERCIAL_LICENSES:
                    violations.append(
                        f"{mpath.name}[{idx}]: disallowed license '{lic}' "
                        f"(allowed: {sorted(ALLOWED_COMMERCIAL_LICENSES)})"
                    )
            checks_passed.append(f"manifest/{mpath.name}: audited {len(entries)} entries")

    return {
        "passed": len(violations) == 0,
        "checks_passed": checks_passed,
        "violations": violations,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="APPMO Studio commercial license & provenance audit.")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--commercial-manifest", type=Path, default=None)
    args = parser.parse_args()

    report = audit_repository(args.repo_root.resolve(), args.commercial_manifest)
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
