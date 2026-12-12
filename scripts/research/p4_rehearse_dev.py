"""Verify P4 extraction, adjudication and scoring on DEV fixtures only."""

import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from p4_evaluate_test import evaluate, extract

from ringpepcert.research.dev_audit import dev_builds
from ringpepcert.research.dev_fit import model_inputs
from ringpepcert.research.dev_inputs import CCD, ROOT, dev_declarations
from ringpepcert.research.labels import load_ccd
from ringpepcert.research.splits import require_dev


def main():
    df, _, table, spec = model_inputs(
        ROOT / "results/20261212_p3_dev_table",
        "e8789845eb084f6adb69745feadc71865a733a87badef2cff6d86496251597f9",
    )
    builds = dev_builds(table)
    declarations = dev_declarations(table)
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    frames = []
    audits = []
    for key in list(sorted(declarations))[:6] + [("9DBN", "B")]:
        row = require_dev(key, table)
        f, a = extract(row, declarations[key], builds[key], spec, ccd)
        valid = f.loc[f.y.notna() & f.status.eq("ok")]
        check = df.loc[(df.case_pdb == row.pdb) & (df.case_chain == row.chain)]
        assert valid.row_id.tolist() == check.row_id.tolist()
        for col in [*spec["arms"]["RING"]["features"], "y", "receptor_component_mismatch"]:
            np.testing.assert_array_equal(valid[col].to_numpy(), check[col].to_numpy())
        frames.append(valid)
        audits.append(a)
    with tempfile.TemporaryDirectory() as d:
        data = pd.concat(frames, ignore_index=True)
        result = evaluate(data, pd.DataFrame(audits), spec, Path(d))
        print("DEV replay", len(frames), len(data), len(result["hashes"]))


if __name__ == "__main__":
    main()
