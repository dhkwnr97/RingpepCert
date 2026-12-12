"""Inspect DEV residue names and candidate membership without inspecting outcomes."""

import argparse
from pathlib import Path

from ringpepcert.research.dev_audit import ENTRIES, dev_builds
from ringpepcert.research.dev_inputs import PRETZEL, dev_declarations, verified_inputs, write_json
from ringpepcert.research.reference import (
    build_correspondence,
    index_pose,
    index_ref,
    pose_files,
    read_ref,
    split_list,
)
from ringpepcert.research.splits import case_id, dev_cases, read_dev_table
from ringpepcert.types import ResidueKey


def audit(folder: Path):
    table, _, _ = verified_inputs()
    declarations = dev_declarations(table)
    builds = dev_builds(table)
    features = read_dev_table(folder / "features_DEV.parquet", table)
    mismatches = []
    checked = 0
    for key in dev_cases(table):
        sub = features[(features.case_pdb == key[0]) & (features.case_chain == key[1])]
        pose = index_pose(pose_files(PRETZEL, key, table)[0][0])
        ref = read_ref(ENTRIES, key, table)
        declared = declarations[key]
        pairs, _, ok = build_correspondence(declared, builds[key], *index_ref(ref), [pose])
        if not ok:
            raise ValueError(case_id(key))
        for role, res, chain, j in pairs:
            if role == "peptide" and chain not in split_list(declared.model_peptide_chains):
                continue
            checked += 1
            m = pose[chain][j]
            if m.name == res.name:
                continue
            ident = ResidueKey(chain, m.seqid.num, m.seqid.icode.strip(), m.name).id
            mismatches.append(
                dict(
                    case=case_id(key),
                    role=role,
                    model=ident,
                    ref_chain=res.subchain,
                    ref_pos=res.label_seq,
                    ref_name=res.name,
                    candidates=int(sub[role + "_residue_id"].eq(ident).sum()),
                )
            )
    result = {
        "checked": checked,
        "mismatches": mismatches,
        "candidate_rows": sum(item["candidates"] for item in mismatches),
    }
    write_json(folder / "component_audit.json", result)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table", type=Path, required=True)
    audit(parser.parse_args().table)
