"""Population audit of the DEV B2 bundle (R-06): which tool candidates the calibrator covers.

Example (the audit of 2026-12-11)::

    uv run --no-sync python scripts/research/population_audit.py \\
        --pairs results/20261211_r04_dev_pairs/pairs_DEV.csv --split configs/split_v1.csv \\
        --out results/20261211_r06_b2/population_audit.json

Why. The B2 calibrator is fitted on the gate's pair rows (``pairs_DEV.csv``), and the tool
applies it to its own candidate pairs. The two sets are made by the same geometry but are
not the same set, and ``p_contact`` means "probability of contact" only on the rows the
calibrator was fitted and evaluated on. This script counts, for every DEV case, how the two
sets overlap; ``build_b2_registered.py`` stores the totals in the bundle's ``training``.

Two populations, one DEV case.

* Tool candidates ``T``: polymer peptide residue x receptor residue, with the minimum
  heavy-atom distance within 8 A in at least one of the five poses. They are computed here
  by the tool's own code (``io.case.load_case``, ``geometry.build_mapped_case``,
  ``geometry.featurize`` at ``names.C_STAR_A``) with the chains of ``chain_map.csv``
  (``model_peptide_chains``, ``model_receptor_chains``). The tool infers its chains itself;
  that it picks these chains was checked by running it on 13 DEV cases (R-06 notes), not
  here.
* Fit rows ``F``: the rows of ``pairs_DEV.csv`` for the case, i.e. the gate's shard rows:
  gate peptide items (peptide segments, then the attached ligand/cap components) x gate
  receptor items, both observed in the reference structure, a candidate in the poses,
  and a label that is determinate under amendment A2 (``scripts/gates/g3_build_pairs.py``
  keeps ``label >= 0`` only).

The gate items come from the gate's correspondence (``scripts/gates/correspond.py``,
imported unchanged, no bytecode written). A tool candidate is matched to gate indices by
residue identity in pose 0: the tool's residue id (``label_asym_id:seq[ins]:comp``) gives
the model chain and the position in that chain, which is how the gate indexes the poses.

Every tool candidate falls in exactly one class:

* ``in_fit``: both residues have gate items and the pair is a row of ``F``;
* ``receptor_unobserved``: the receptor residue has no reference counterpart (not
  modelled in the experimental structure), so the gate never formed the pair;
* ``peptide_unobserved``: likewise for the peptide residue (checked first, so a pair
  with both residues unobserved counts here);
* ``undetermined_label``: both residues have gate items but the pair is not in ``F``; the
  geometry is the same, so the gate dropped it because its label is undetermined (A2:
  missing atoms without a contact, a contact only through low-occupancy atoms, or altloc
  configurations that disagree).

Every fit row is either matched by exactly one tool candidate or is an
``attached_component`` row (its peptide item is an attached ligand/cap chain, which the
tool does not score). The script stops (exit code 2, nothing written) unless that holds
in every case and every matched row has the same ``k_label`` in both tables: the counts
are only meaningful if the two tables measure the same pairs the same way.

What is opened: the split file (compared with the frozen digest; a different file stops
the run); ``pairs_DEV.csv`` (every case must be DEV); the rows of ``chain_map.csv``
(``model == Protenix``) and the entries of ``peptide_manifest.json`` whose case is DEV
(other rows pass through the reader and are dropped without being kept); for each DEV
case its five Protenix poses (folder from ``splits.prediction_dir``) and its reference
entry ``RCSB/entries/<PDB>.cif.gz``. A PDB id that also names a non-DEV case of the split
file stops the run before its entry is opened. No TEST prediction, label or score is read.

Output (JSON, UTF-8): the inputs' SHA-256, the definitions, per-case counts, totals over
all DEV cases and over the comparison set (DEV cases with a ``b3_prob`` value on some row,
the rule of ``scripts/gates/g3_headroom.py``), the ``k_label`` levels of the tool
candidates outside ``F``, and the per-level positive rates of the fit rows with and
without the attached-component rows. These are descriptions of DEV, not validations: the
labels of the pairs outside ``F`` do not exist, so nothing here measures how well
``p_contact`` would do on them.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType, SimpleNamespace

from ringpepcert.contracts import CaseManifest, Roles
from ringpepcert.geometry import build_mapped_case, featurize
from ringpepcert.io.case import load_case
from ringpepcert.io.hashing import sha256_file
from ringpepcert.names import C_STAR_A, CANDIDATE_RADIUS_A, N_POSES
from ringpepcert.research.splits import (
    DEV,
    SplitTable,
    SplitViolation,
    case_id,
    case_key,
    check_split_file,
    dev_cases,
    load_split,
    prediction_dir,
    require_dev,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "ringpepcert.research.population_audit.v1"
EXIT_INPUT = 2
FREEZE_FILES: tuple[Path, ...] = (
    ROOT / "configs" / "FREEZE_v2.sha256",
    ROOT / "configs" / "FREEZE_v1.sha256",
)
PRETZEL = ROOT / "data" / "raw" / "PRETZEL"
RCSB_ENTRIES = ROOT / "data" / "raw" / "RCSB" / "entries"
GATES = ROOT / "scripts" / "gates"
TOOL_CLASSES = ("in_fit", "receptor_unobserved", "peptide_unobserved", "undetermined_label")
OUTSIDE_CLASSES = TOOL_CLASSES[1:]
_PAIR_COLUMNS = ("case_pdb", "case_chain", "peptide_residue_id", "receptor_residue_id")
_LARGEST = 10

Item = tuple[str, int]  # (model chain name, position in the pose-0 residue list of that chain)


@dataclass
class FitRow:
    k_label: int
    y: int


@dataclass
class CaseAudit:
    """Counts of one case (see the module docstring for the classes)."""

    tool: Counter[str] = field(default_factory=Counter)
    tool_unmapped: int = 0
    fit_rows: int = 0
    fit_attached_component: int = 0
    k_outside_fit: Counter[int] = field(default_factory=Counter)
    # k_label -> [positives, rows], all fit rows and fit rows without attached components
    levels_all: dict[int, list[int]] = field(default_factory=dict)
    levels_polymer: dict[int, list[int]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def tool_candidates(self) -> int:
        return sum(self.tool.values())

    @property
    def outside_fit(self) -> int:
        return sum(self.tool[c] for c in OUTSIDE_CLASSES)


def _tally(levels: dict[int, list[int]], k: int, y: int) -> None:
    cell = levels.setdefault(k, [0, 0])
    cell[0] += y
    cell[1] += 1


def classify_case(
    tool_rows: Iterable[tuple[Item, Item, int, bool]],
    gate_peptide: Mapping[Item, int],
    gate_receptor: Mapping[Item, int],
    fit: Mapping[tuple[int, int], FitRow],
    attached_peptide: set[int],
) -> CaseAudit:
    """Classify the tool candidates and the fit rows of one case.

    ``tool_rows``: ``(peptide item, receptor item, k_label, ok)`` per tool candidate, where
    ``ok`` is false for a row the tool withholds as unmapped. ``gate_peptide`` and
    ``gate_receptor`` give the gate index of an item; an item without one is unobserved in
    the reference. ``fit`` maps ``(i_pep, j_rec)`` to the row of ``pairs_DEV.csv``.
    ``attached_peptide`` holds the gate peptide indices of attached components.

    Problems (recorded, the caller stops): a fit row matched twice, a matched row whose
    ``k_label`` differs, a fit row of a polymer peptide item that no tool candidate matches.
    """
    audit = CaseAudit()
    matched: Counter[tuple[int, int]] = Counter()
    for pep_item, rec_item, k, ok in tool_rows:
        audit.tool_unmapped += not ok
        i, j = gate_peptide.get(pep_item), gate_receptor.get(rec_item)
        if i is None:
            cls = "peptide_unobserved"
        elif j is None:
            cls = "receptor_unobserved"
        elif (i, j) in fit:
            cls = "in_fit"
            matched[(i, j)] += 1
            if fit[(i, j)].k_label != k:
                audit.problems.append(
                    f"k_label differs at gate pair {(i, j)}: tool {k}, table {fit[(i, j)].k_label}"
                )
        else:
            cls = "undetermined_label"
        audit.tool[cls] += 1
        if cls != "in_fit":
            audit.k_outside_fit[k] += 1
    for (i, j), row in fit.items():
        audit.fit_rows += 1
        _tally(audit.levels_all, row.k_label, row.y)
        if i in attached_peptide:
            audit.fit_attached_component += 1
            if matched[(i, j)]:
                audit.problems.append(f"attached-component row {(i, j)} matched a tool candidate")
            continue
        _tally(audit.levels_polymer, row.k_label, row.y)
        if matched[(i, j)] != 1:
            audit.problems.append(
                f"fit row {(i, j)} is matched by {matched[(i, j)]} tool candidate(s), not 1"
            )
    return audit


def _rates(levels: Mapping[int, list[int]]) -> dict[str, list[float]]:
    return {str(k): [pos, n, pos / n] for k, (pos, n) in sorted(levels.items())}


def summarize(per_case: Mapping[str, CaseAudit], cases: Sequence[str]) -> dict[str, object]:
    """Totals over ``cases``. Shares are tool-candidate shares; nothing is weighted."""
    tool: Counter[str] = Counter()
    k_outside: Counter[int] = Counter()
    levels_all: dict[int, list[int]] = {}
    levels_polymer: dict[int, list[int]] = {}
    fit_rows = attached = unmapped = 0
    attached_cases = []
    shares = []
    for case in cases:
        audit = per_case[case]
        tool.update(audit.tool)
        k_outside.update(audit.k_outside_fit)
        fit_rows += audit.fit_rows
        attached += audit.fit_attached_component
        unmapped += audit.tool_unmapped
        if audit.fit_attached_component:
            attached_cases.append(case)
        for source, target in (
            (audit.levels_all, levels_all),
            (audit.levels_polymer, levels_polymer),
        ):
            for k, (pos, n) in source.items():
                cell = target.setdefault(k, [0, 0])
                cell[0] += pos
                cell[1] += n
        if audit.tool_candidates:
            shares.append((audit.outside_fit / audit.tool_candidates, case, audit))
    shares.sort(key=lambda t: (-t[0], t[1]))
    total = sum(tool.values())
    outside = sum(tool[c] for c in OUTSIDE_CLASSES)
    rates_all, rates_polymer = _rates(levels_all), _rates(levels_polymer)
    common = sorted(set(rates_all) & set(rates_polymer), key=int)
    return {
        "cases": len(cases),
        "fit_rows": fit_rows,
        "fit_rows_attached_component": attached,
        "cases_with_attached_component_rows": len(attached_cases),
        "tool_candidates": total,
        "tool_candidates_in_fit": tool["in_fit"],
        "tool_candidates_outside_fit": outside,
        "tool_candidates_outside_fit_share": outside / total if total else 0.0,
        **{f"outside_fit_{c}": tool[c] for c in OUTSIDE_CLASSES},
        "tool_candidates_unmapped": unmapped,
        "k_label_of_tool_candidates_outside_fit": {str(k): n for k, n in sorted(k_outside.items())},
        "largest_case_shares_outside_fit": [
            f"{case}: {a.outside_fit}/{a.tool_candidates} ({share:.3f})"
            for share, case, a in shares[:_LARGEST]
        ],
        "fit_rate_by_k_label": rates_all,
        "fit_rate_by_k_label_without_attached_components": rates_polymer,
        "max_abs_rate_difference_without_attached_components": max(
            (abs(rates_all[k][2] - rates_polymer[k][2]) for k in common), default=0.0
        ),
    }


# --------------------------------------------------------------------------- reading


def _gates_module(name: str) -> ModuleType:
    """Import a module of ``scripts/gates`` without writing bytecode there."""
    sys.dont_write_bytecode = True
    if str(GATES) not in sys.path:
        sys.path.insert(0, str(GATES))
    return __import__(name)


def _read_fit_rows(
    path: Path, table: SplitTable
) -> tuple[dict[str, dict[tuple[int, int], FitRow]], set[str]]:
    """Fit rows by case, and the cases that have a ``b3_prob`` on some row."""
    rows: dict[str, dict[tuple[int, int], FitRow]] = {}
    with_b3: set[str] = set()
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        lacking = [
            c
            for c in (*_PAIR_COLUMNS, "k_label", "y", "b3_prob")
            if c not in (reader.fieldnames or [])
        ]
        if lacking:
            raise ValueError(f"{path}: column(s) {lacking} are missing")
        for raw in reader:
            key = case_key(raw["case_pdb"], raw["case_chain"])
            require_dev(key, table)  # SplitViolation before anything of the case is kept
            case = case_id(key)
            pair = (int(raw["peptide_residue_id"]), int(raw["receptor_residue_id"]))
            by_pair = rows.setdefault(case, {})
            if pair in by_pair:
                raise ValueError(f"{path}: {case} repeats gate pair {pair}")
            by_pair[pair] = FitRow(int(raw["k_label"]), int(raw["y"]))
            if raw["b3_prob"].strip():
                with_b3.add(case)
    return rows, with_b3


def _dev_chain_map(path: Path, table: SplitTable) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            if raw.get("model") != "Protenix":
                continue
            key = case_key(raw["pdb"].upper(), raw["chain"])
            row = table.get(key)
            if row is None or row.split != DEV:
                continue
            out[case_id(key)] = dict(raw)
    return out


def _dev_builds(path: Path, table: SplitTable) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    for entry in json.loads(path.read_text(encoding="utf-8")):
        key = case_key(str(entry["pdb"]).upper(), entry["chain"])
        row = table.get(key)
        if row is None or row.split != DEV:
            continue
        out[case_id(key)] = entry["build"]
    return out


def _read_reference(path: Path) -> tuple[dict, dict]:
    import gemmi

    st = gemmi.read_structure(str(path))
    st.setup_entities()
    by_key: dict = {}
    by_label: dict = {}
    for chain in st[0]:
        for res in chain:
            by_key[(res.subchain, res.seqid.num, (res.seqid.icode or "").strip())] = res
            if res.label_seq is not None:
                by_label[(res.subchain, int(res.label_seq))] = res
    return by_key, by_label


def _pose_items(path: Path) -> tuple[dict[str, list], dict[str, Item]]:
    """Pose 0 as the gate indexes it, and tool residue id -> (chain name, position)."""
    import gemmi

    st = gemmi.read_structure(str(path))
    st.setup_entities()
    pose: dict[str, list] = {}
    by_id: dict[str, Item] = {}
    for chain in st[0]:
        residues = list(chain)
        pose[chain.name] = residues
        for j, res in enumerate(residues):
            seq = res.label_seq if res.label_seq is not None else res.seqid.num
            rid = f"{res.subchain or chain.name}:{int(seq)}{res.seqid.icode.strip()}:{res.name}"
            if rid in by_id:
                raise ValueError(f"{path}: residue id {rid} occurs twice")
            by_id[rid] = (chain.name, j)
    return pose, by_id


def audit_case(
    case: str,
    table: SplitTable,
    fit: Mapping[tuple[int, int], FitRow],
    chain_row: Mapping[str, str],
    build: Mapping[str, object],
    *,
    pretzel: Path,
    rcsb: Path,
) -> CaseAudit:
    correspond = _gates_module("correspond")
    split_list = correspond.split_list
    key = case_key(*case.split("_", 1))
    folder = prediction_dir(pretzel, key, table)  # raises SplitViolation unless DEV
    pdb = key[0]
    pose_names = [f"{case}_seq_Protenix_sample_{k}.cif" for k in range(N_POSES)]

    peptide_chains = split_list(chain_row["model_peptide_chains"])
    receptor_chains = split_list(chain_row["model_receptor_chains"])
    roles = Roles(peptide_chains=peptide_chains, receptor_chains=receptor_chains)
    manifest = CaseManifest(case_id=case, engine="protenix-v2", poses=pose_names, roles=roles)
    loaded = load_case(manifest, folder, roles_override=roles)
    pair_table = featurize(
        build_mapped_case(loaded.poses, roles),
        roles,
        c_star_A=C_STAR_A,
        radius_A=CANDIDATE_RADIUS_A,
    )

    pose0, item_of = _pose_items(folder / pose_names[0])
    by_key, by_label = _read_reference(rcsb / f"{pdb}.cif.gz")
    rec = SimpleNamespace(
        **{
            name: chain_row[name]
            for name in (
                "model_peptide_chains",
                "model_ligand_chains",
                "model_receptor_chains",
                "ref_receptor_chains",
            )
        }
    )
    pairs, _codes, _ok = correspond.build_correspondence(rec, build, by_key, by_label, [pose0])
    peptide_items = [(p[2], p[3]) for p in pairs if p[0] == "peptide"]
    receptor_items = [(p[2], p[3]) for p in pairs if p[0] == "receptor"]
    gate_peptide = {item: i for i, item in enumerate(peptide_items)}
    gate_receptor = {item: j for j, item in enumerate(receptor_items)}
    if len(gate_peptide) != len(peptide_items) or len(gate_receptor) != len(receptor_items):
        raise ValueError(f"{case}: a pose residue appears twice in the gate correspondence")
    ligand_chains = set(split_list(chain_row["model_ligand_chains"]))
    attached = {i for i, (chain, _) in enumerate(peptide_items) if chain in ligand_chains}

    tool_rows = []
    for row in range(len(pair_table)):
        pep_id, rec_id = pair_table.peptide_ids[row], pair_table.receptor_ids[row]
        if pep_id not in item_of or rec_id not in item_of:
            raise ValueError(f"{case}: tool residue {pep_id} or {rec_id} is not in pose 0")
        ok = pair_table.status[row] == "ok"
        tool_rows.append((item_of[pep_id], item_of[rec_id], int(pair_table.k_label[row]), ok))
    return classify_case(tool_rows, gate_peptide, gate_receptor, fit, attached)


def _case_record(audit: CaseAudit) -> dict[str, int]:
    return {
        "tool_candidates": audit.tool_candidates,
        **{f"tool_{c}": audit.tool[c] for c in TOOL_CLASSES},
        "tool_unmapped": audit.tool_unmapped,
        "fit_rows": audit.fit_rows,
        "fit_rows_attached_component": audit.fit_attached_component,
    }


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def run(args: argparse.Namespace) -> dict[str, object]:
    if args.out.exists() and not args.overwrite:
        raise FileExistsError(f"{args.out} exists; pass --overwrite to replace it")
    split_check = check_split_file(args.split, FREEZE_FILES)
    if not split_check.frozen:
        raise SplitViolation(
            f"{args.split} is not the frozen split file ({split_check.problem or 'digest differs'})"
        )
    table = load_split(args.split)
    non_dev_pdbs = {key[0] for key, row in table.items() if row.split != DEV}
    fit_by_case, with_b3 = _read_fit_rows(args.pairs, table)
    dev = [case_id(key) for key in dev_cases(table)]
    missing = sorted(set(dev) - set(fit_by_case))
    if missing:
        raise ValueError(f"{args.pairs}: DEV case(s) without rows: {missing}")
    chain_map = _dev_chain_map(args.pretzel / "chain_map.csv", table)
    builds = _dev_builds(args.pretzel / "peptide_manifest.json", table)

    per_case: dict[str, CaseAudit] = {}
    problems: list[str] = []
    for case in dev:
        pdb = case.split("_", 1)[0]
        if pdb in non_dev_pdbs:
            raise SplitViolation(f"{pdb} also names a non-DEV case; its entry is not opened")
        if case not in chain_map or case not in builds:
            raise ValueError(f"{case}: no Protenix chain_map row or peptide_manifest entry")
        audit = audit_case(
            case,
            table,
            fit_by_case[case],
            chain_map[case],
            builds[case],
            pretzel=args.pretzel,
            rcsb=args.rcsb,
        )
        per_case[case] = audit
        problems += [f"{case}: {p}" for p in audit.problems]
        print(case, _case_record(audit), file=sys.stderr, flush=True)
    if problems:
        shown = "; ".join(problems[:_LARGEST])
        raise ValueError(f"{len(problems)} identity problem(s), nothing written: {shown}")

    comparison = sorted(with_b3)
    return {
        "schema": SCHEMA,
        "purpose": (
            "R-06: overlap of the tool's candidate pairs and the B2 calibrator's fit rows "
            "on the DEV cases (descriptive, not a validation)"
        ),
        "script": _relative(Path(__file__)),
        "script_sha256": sha256_file(Path(__file__)),
        "pairs_file": args.pairs.name,
        "pairs_sha256": sha256_file(args.pairs),
        "split_file": split_check.file_name,
        "split_sha256": split_check.sha256,
        "split_frozen": "yes",
        "c_star_A": C_STAR_A,
        "candidate_radius_A": CANDIDATE_RADIUS_A,
        "tool_chains": "chain_map.csv model_peptide_chains x model_receptor_chains",
        "definitions": {
            "tool_candidates": (
                "polymer peptide residue x receptor residue within 8 A in at least one pose, "
                "computed by the tool's own code"
            ),
            "fit_rows": (
                "rows of pairs_DEV.csv (gate shard rows): both residues observed in the "
                "reference, determinate A2 label; peptide rows include attached components"
            ),
            "receptor_unobserved": "receptor residue has no reference counterpart",
            "peptide_unobserved": "peptide residue has no reference counterpart",
            "undetermined_label": "both residues observed, label undetermined under A2",
            "comparison_set": "DEV cases with a b3_prob value on some row (g3_headroom.py)",
        },
        "comparison_set_excluded_cases": sorted(set(dev) - with_b3),
        "comparison_set": summarize(per_case, comparison),
        "all_dev": summarize(per_case, dev),
        "per_case": {case: _case_record(audit) for case, audit in per_case.items()},
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pairs", required=True, type=Path, help="R-04 pairs_DEV.csv")
    parser.add_argument("--split", required=True, type=Path, help="configs/split_v1.csv")
    parser.add_argument("--out", required=True, type=Path, help="JSON file to write")
    parser.add_argument("--pretzel", type=Path, default=PRETZEL, help="data/raw/PRETZEL")
    parser.add_argument("--rcsb", type=Path, default=RCSB_ENTRIES, help="data/raw/RCSB/entries")
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = run(args)
    except SplitViolation as exc:
        print(f"split violation, nothing was written: {exc}", file=sys.stderr)
        return EXIT_INPUT
    except (ValueError, OSError) as exc:
        print(f"input problem, nothing was written: {exc}", file=sys.stderr)
        return EXIT_INPUT
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_name(args.out.name + ".tmp")
    tmp.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, args.out)
    summary = {k: report[k] for k in ("comparison_set_excluded_cases", "comparison_set", "all_dev")}
    json.dump(summary, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
