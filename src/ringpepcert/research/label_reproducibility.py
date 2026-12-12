"""Independent G5 exception. Only raw repeat coordinates and the historical label audit enter."""

from __future__ import annotations

import collections
import difflib
import json
from functools import lru_cache

import gemmi
import numpy as np
import pandas as pd

from .dev_inputs import CCD, CFG, RAW, ROOT, verify_file, write_json
from .labels import labels_for, load_ccd
from .splits import load_split

GATES = ROOT / "results/20261206_gates"
GRID = (4.0, 4.5, 5.0, 5.5, 6.0)


def norm_seq(v) -> str:
    """mmCIF one-letter sequence -> bare string.

    Values that contain parentheses are quoted in mmCIF, and multi-line values
    are delimited by semicolons; both must come off before comparing."""
    t = "".join(str(v).split())
    t = t.replace(";", "")
    while len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        t = t[1:-1]
    return t


def seq_tokens(v):
    """one-letter sequence -> list of residue tokens, '(ABC)' kept whole."""
    s = norm_seq(v)
    out, i = [], 0
    while i < len(s):
        if s[i] == "(":
            j = s.find(")", i)
            if j < 0:
                out.append(s[i])
                i += 1
            else:
                out.append(s[i : j + 1])
                i = j + 1
        else:
            out.append(s[i])
            i += 1
    return out


def one_letter(blk):
    """label chain -> residue token list, from the NON-canonical one-letter code
    so that modified residues keep their CCD identity during alignment."""
    seq = {}
    for eid, s in blk.find("_entity_poly.", ["entity_id", "?pdbx_seq_one_letter_code"]):
        seq[eid] = seq_tokens(s)
    lab2ent = {lab: ent for lab, ent in blk.find("_struct_asym.", ["id", "entity_id"])}
    return {lab: seq.get(ent, []) for lab, ent in lab2ent.items()}, lab2ent


def align_index(sa, sb):
    """index correspondence between two residue-token lists (0-based)."""
    if sa == sb:
        return list(range(len(sa))), list(range(len(sb)))
    sm = difflib.SequenceMatcher(None, sa, sb, autojunk=False)
    ia, ib = [], []
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            ia.append(blk.a + k)
            ib.append(blk.b + k)
    return ia, ib


def polymer_by_label_seq(st, lab):
    d = {}
    for ch in st[0]:
        for r in ch:
            if r.subchain == lab and r.label_seq is not None:
                d[int(r.label_seq)] = r
    return d


def kappa_from_table(t):
    n11, n10, n01, n00 = t
    s = n11 + n10 + n01 + n00
    if s <= 0:
        return None, None, None, None
    n11, n10, n01, n00 = (x / s for x in (n11, n10, n01, n00))
    po = n11 + n00
    p1, p2 = n11 + n10, n11 + n01
    pe = p1 * p2 + (1 - p1) * (1 - p2)
    if abs(1 - pe) < 1e-12:
        return None, po, p1, p2
    return (po - pe) / (1 - pe), po, p1, p2


def per_group_tables(df, cutoff):
    """normalised 2x2 per comparison -> mean per case -> mean per group"""
    cols = [f"n11_{cutoff}", f"n10_{cutoff}", f"n01_{cutoff}", f"n00_{cutoff}"]
    M = df[cols].to_numpy(float)
    s = M.sum(1)
    ok = s > 0
    P = np.zeros_like(M)
    P[ok] = M[ok] / s[ok, None]
    case = collections.defaultdict(list)
    for i, r in enumerate(df.itertuples()):
        if ok[i]:
            case[(r.group_id, r.eval_pdb, r.eval_chain)].append(P[i])
    grp = collections.defaultdict(list)
    for (g, _, _), lst in case.items():
        grp[g].append(np.mean(lst, axis=0))
    return {g: np.mean(v, axis=0) for g, v in grp.items()}


def read_structure(path):
    block = gemmi.cif.read(str(path)).sole_block()
    structure = gemmi.make_structure_from_block(block)
    structure.setup_entities()
    seq, _ = one_letter(block)
    return structure, seq


@lru_cache(maxsize=16)
def repeat_structure(pdb):
    for root in (
        RAW / "RCSB/entries",
        GATES / "repeat_overlay/entries",
        RAW / "RCSB_repeats/entries",
    ):
        path = root / f"{pdb}.cif.gz"
        if path.exists():
            return read_structure(path)
    raise FileNotFoundError(pdb)


def matched(a, b, lab_a, lab_b):
    ar = polymer_by_label_seq(a[0], lab_a)
    br = polymer_by_label_seq(b[0], lab_b)
    ia, ib = align_index(a[1].get(lab_a, []), b[1].get(lab_b, []))
    pairs = [
        (ar[i + 1], br[j + 1]) for i, j in zip(ia, ib, strict=True) if i + 1 in ar and j + 1 in br
    ]
    if not pairs:
        raise ValueError(f"Missing aligned positions {lab_a}, {lab_b}")
    return [p[0] for p in pairs], [p[1] for p in pairs]


def count_tables(left, right, ccd):
    pa, pb = left
    ra, rb = right
    a = labels_for(pa, ra, GRID, ccd)
    b = labels_for(pb, rb, GRID, ccd)
    available = {c: (a[c] >= 0) & (b[c] >= 0) for c in GRID}
    common = np.logical_and.reduce(list(available.values()))
    result = dict(n_pep=len(pa), n_rec=len(ra), n_pairs=common.size, n_common=int(common.sum()))
    for c in GRID:
        result[f"avail_{c}"] = int(available[c].sum())
        result[f"left_only_{c}"] = int(((a[c] >= 0) & (b[c] < 0)).sum())
        result[f"right_only_{c}"] = int(((a[c] < 0) & (b[c] >= 0)).sum())
        result[f"neither_{c}"] = int(((a[c] < 0) & (b[c] < 0)).sum())
        for i, j in ((1, 1), (1, 0), (0, 1), (0, 0)):
            match = (a[c] == i) & (b[c] == j)
            result[f"n{i}{j}_{c}"] = int((match & common).sum())
            result[f"available_n{i}{j}_{c}"] = int(match.sum())
    return result


def one_per_pair(df):
    d = df[df.group_id.notna()].copy()
    d["group_id"] = d.group_id.astype(int)
    d["pair_key"] = [tuple(sorted((a, b))) for a, b in zip(d.eval_pdb, d.repeat_pdb, strict=True)]
    return d.sort_values(["eval_pdb", "eval_chain"]).drop_duplicates("pair_key").sort_index()


def blocks(df, papers):
    components = {}
    for row in df.itertuples():
        seen = components.setdefault(row.group_id, set())
        for pdb in (row.eval_pdb, row.repeat_pdb):
            seen.add(pdb)
            seen.update(papers.get(pdb, ()))
    groups = list(components)
    result = []
    while groups:
        block = [groups.pop(0)]
        identifiers = components[block[0]].copy()
        while add := [g for g in groups if components[g] & identifiers]:
            for g in add:
                identifiers.update(components[g])
                groups.remove(g)
                block.append(g)
        result.append(sorted(block, key=list(components).index))
    return result


def summarize(df, subset, mode):
    rows = []
    for c in GRID:
        group = per_group_tables(df, c)
        if not group:
            raise ValueError("No comparisons")
        tab = np.mean(list(group.values()), axis=0)
        k, po, p1, p2 = kappa_from_table(tab)
        raw = df[[f"n{i}_{c}" for i in ("11", "10", "01", "00")]].sum()
        rows.append(
            dict(
                subset=subset,
                analysis=mode,
                cutoff=c,
                kappa=k,
                agreement=po,
                pos_rate_eval=p1,
                pos_rate_repeat=p2,
                groups=len(group),
                comparisons=len(df),
                pdb=df.eval_pdb.nunique(),
                **dict(zip(("n11", "n10", "n01", "n00"), raw, strict=True)),
            )
        )
    return rows


def resample(df, parts, spec):
    tables = {c: per_group_tables(df, c) for c in GRID}

    def values(groups):
        return {
            c: kappa_from_table(np.mean([tabs[g] for g in groups], axis=0))[0]
            for c, tabs in tables.items()
        }

    def choose(d):
        return max(
            [c for c in GRID if d[c] is not None],
            key=lambda c: (d[c], -abs(c - 5), -c),
            default=None,
        )

    lobo = []
    for part in parts:
        ks = values([g for group in parts if group != part for g in group])
        lobo.append(
            dict(
                excluded=",".join(map(str, part)),
                argmax=choose(ks),
                **{f"kappa_{c}": ks[c] for c in GRID},
            )
        )
    rng = np.random.default_rng(spec["bootstrap_seed"])
    chosen = collections.Counter()
    k45 = []
    for pick in rng.integers(0, len(parts), size=(spec["n_boot"], len(parts))):
        ks = values([g for idx in pick for g in parts[idx]])
        chosen[choose(ks)] += 1
        if ks[4.5] is not None:
            k45.append(ks[4.5])
    return lobo, dict(
        blocks=len(parts),
        selection=[chosen[c] for c in GRID],
        ci=np.quantile(k45, [0.025, 0.975]).tolist(),
        defined=len(k45),
        undefined_grid_draws=chosen[None],
        undefined_lobo={str(c): sum(row[f"kappa_{c}"] is None for row in lobo) for c in GRID},
    )


def analyze(out, expected_v4):
    verify_file(CFG / "FREEZE_v4.sha256", expected_v4)
    spec = json.loads((CFG / "p3_analysis_spec.json").read_text())
    targets = json.loads((CFG / "p3_regression_targets.json").read_text())["g5"]
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    split = load_split(CFG / "split_v1.csv")
    baseline = GATES / "g5_comparison_tables.csv"
    citations = GATES / "g5_publication_audit_v2.csv"
    amendment = next((ROOT / "docs").glob("preregistration*_*_A5.md")).read_text(encoding="utf-8")
    from ..io.hashing import sha256_file

    if any(sha256_file(f) not in amendment for f in (baseline, citations)):
        raise ValueError("A5 input changed")
    expected = pd.read_csv(baseline, dtype={"eval_chain": str})
    plan = pd.read_csv(GATES / "g5_comparison_plan.csv", dtype={"eval_chain": str})
    audit = pd.read_csv(citations, dtype=str, keep_default_na=False)
    strict = set(audit.loc[audit.a2_tier == "distinct_publication", "eval_pdb"])
    papers = collections.defaultdict(set)
    for row in audit.itertuples():
        for side in ("eval", "repeat"):
            pdb = getattr(row, f"{side}_pdb")
            for field in ("doi", "pmid"):
                ref = getattr(row, f"{side}_{field}").strip().lower()
                if ref not in ("", "nan", "none", "?", "."):
                    papers[pdb].add((field, ref))
    results = []
    for row in plan.loc[plan.status == "OK"].itertuples():
        a, b = repeat_structure(row.eval_pdb), repeat_structure(row.repeat_pdb)
        p = matched(a, b, row.ev_pep_labels.split(",")[0], row.rp_pep_labels.split(",")[0])
        r = matched(a, b, row.ev_rec_labels.split(",")[0], row.rp_rec_labels.split(",")[0])
        group = split.get((row.eval_pdb, row.eval_chain))
        results.append(
            dict(
                eval_pdb=row.eval_pdb,
                eval_chain=row.eval_chain,
                repeat_pdb=row.repeat_pdb,
                basis=row.basis,
                group_id=int(group.group_id) if group else None,
                split=group.split if group else np.nan,
                resolution=float(b[0].resolution),
                **count_tables(p, r, ccd),
            )
        )
    computed = pd.DataFrame(results)
    pd.testing.assert_frame_equal(
        computed[expected.columns], expected, check_dtype=False, check_exact=True
    )
    print(len(computed), "comparisons reproduced", flush=True)
    summary = {}
    data = []
    excluded = []
    for subset, base in (
        ("strict", computed[computed.eval_pdb.isin(strict)]),
        ("provisional", computed),
    ):
        df = one_per_pair(base)
        registered = summarize(df, subset, "common")
        target = targets[subset]
        if [round(r["kappa"], 4) for r in registered] != target["kappa"] or any(
            registered[0][k] != target[k] for k in ("pdb", "comparisons", "groups")
        ):
            raise ValueError(f"{subset}: grid regression")
        data.extend(registered)
        high = df.loc[df.resolution.between(0, 3, inclusive="right")]
        data.extend(summarize(high, subset, "resolution_le_3A"))
        available = df.copy()
        for c in GRID:
            for pair in ("11", "10", "01", "00"):
                available[f"n{pair}_{c}"] = df[f"available_n{pair}_{c}"]
        data.extend(summarize(available, subset, "available"))
        summary[subset] = dict(resolution_missing=int((df.resolution <= 0).sum()))
        for label, links in (("shared_pdb", {}), ("shared_pdb_and_paper", papers)):
            lobo, boot = resample(df, blocks(df, links), spec)
            if not links and (
                boot["selection"] != target["selection"]
                or [round(t, 4) for t in boot["ci"]] != target["ci"]
            ):
                raise ValueError(f"{subset}: bootstrap mismatch {boot}")
            excluded.extend(dict(subset=subset, block_rule=label, **r) for r in lobo)
            summary[subset][label] = boot
    out.mkdir(parents=True, exist_ok=False)
    for file, frame in (
        ("g5_reproduced.csv", computed),
        ("g5_disclosure_tables.csv", pd.DataFrame(data)),
        ("a2_lobo_selected_cutoff.csv", pd.DataFrame(excluded)),
    ):
        frame.to_csv(out / file, index=False, lineterminator="\n")
    for mode, name in (
        ("resolution_le_3A", "a1c_resolution_kappa"),
        ("available", "a2_availability_mask_kappa"),
    ):
        pd.DataFrame([r for r in data if r["analysis"] == mode]).to_csv(
            out / f"{name}.csv", index=False
        )
    write_json(out / "a2_undefined_kappa.json", summary)
    write_json(
        out / "run.json",
        dict(
            summary=summary,
            comparisons=len(computed),
            freeze=expected_v4,
            inputs={
                p.name: sha256_file(p)
                for p in (
                    baseline,
                    citations,
                    CCD,
                    GATES / "g5_comparison_plan.csv",
                    CFG / "split_v1.csv",
                )
            },
            code=sha256_file(__file__),
            bootstrap_seed=spec["bootstrap_seed"],
            n_boot=spec["n_boot"],
        ),
    )
    print(summary)
