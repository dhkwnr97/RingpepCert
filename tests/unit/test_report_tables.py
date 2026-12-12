"""CSV and JSON files of a run folder: columns, number format, and no probability for withheld pairs."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from ringpepcert.contracts import (
    CaseResult,
    ResultHeader,
    ScoredContact,
    WithheldContact,
)
from ringpepcert.report.tables import (
    RESULT_FILES,
    SCORED_COLUMNS,
    WITHHELD_COLUMNS,
    write_tables,
)
from ringpepcert.types import FEATURE_COLUMNS, PairTable

NAN = float("nan")


def _result() -> CaseResult:
    header = ResultHeader(
        run_id="run_20261208_101500_abc123",
        tool_version="0.1.0.dev0",
        created="2026-12-08T10:15:00+00:00",
        case_id="demo_case",
        case_handle="case_0123456789abcdef",
        engine="synthetic-fixture",
        condition="unknown",
        n_poses=5,
        peptide_chains=["B"],
        receptor_chains=["A"],
        roles_source="inferred",
        candidate_radius_A=8.0,
        c_star_A=4.5,
        bundle_id="synthetic-demo",
        bundle_kind="synthetic_fixture",
        bundle_sha256="ab" * 32,
        bundle_notice="Synthetic example bundle.",
        label_basis="not_applicable",
        candidate_count=3,
        scored_count=2,
        withheld_count=1,
        withheld_by_reason={"missing_pose_atoms": 1},
        unmapped_residues=["B:3:MLE"],
    )
    scored = [
        ScoredContact(
            peptide_residue_id="B:1:ALA",
            receptor_residue_id="A:10:LYS",
            p_contact=0.8,
            k_label=3,
            k8=4,
            min_distance_A=3.0,
            median_distance_A=4.5,
            rank1_distance_A=3.0,
            flags=["roles_inferred", "out_of_calibration_range"],
        ),
        ScoredContact(
            peptide_residue_id="B:2:GLY",
            receptor_residue_id="A:11:ASP",
            p_contact=0.123457,
            k_label=0,
            k8=1,
            min_distance_A=7.9,
            median_distance_A=9.0,
            rank1_distance_A=None,
        ),
    ]
    withheld = [
        WithheldContact(
            peptide_residue_id="B:3:MLE",
            receptor_residue_id="A:10:LYS",
            status="unmapped",
            reason_codes=["missing_pose_atoms"],
            k_label=2,
            k8=3,
            median_distance_A=4.2,
        )
    ]
    return CaseResult(header=header, scored=scored, withheld=withheld)


def _table() -> PairTable:
    # Row 0: three poses at or below 4.5 (4.5 itself counts), four at or below 8.0.
    distances = np.array(
        [
            [3.0, 3.5, 4.5, 5.0, 9.0],
            [7.9, 8.5, 9.0, 9.5, 10.0],
            [NAN, 4.0, 4.2, NAN, 6.0],
        ]
    )
    features = {name: np.full(3, NAN) for name in FEATURE_COLUMNS}
    features["k_label_frac"] = np.array([0.6, 0.0, NAN])
    features["k8_frac"] = np.array([0.8, 0.2, NAN])
    features["min_distance_A"] = np.array([3.0, 7.9, NAN])
    features["median_distance_A"] = np.array([4.5, 9.0, NAN])
    features["max_distance_A"] = np.array([9.0, 10.0, NAN])
    features["range_distance_A"] = np.array([6.0, 2.1, NAN])
    features["rank1_distance_A"] = np.array([3.0, NAN, NAN])
    features["n_atom_pairs_cstar_median"] = np.array([2.0, 0.0, NAN])
    return PairTable(
        peptide_ids=["B:1:ALA", "B:2:GLY", "B:3:MLE"],
        receptor_ids=["A:10:LYS", "A:11:ASP", "A:10:LYS"],
        distances=distances,
        k_label=np.array([3, 0, 2]),
        k8=np.array([4, 1, 3]),
        features=features,
        status=["ok", "ok", "unmapped"],
        reason_codes=[[], [], ["missing_pose_atoms"]],
        c_star_A=4.5,
        candidate_radius_A=8.0,
        n_poses=5,
    )


def _read(path: str) -> list[list[str]]:
    with Path(path).open(encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


def test_write_tables_files_headers_and_number_format(tmp_path: Path) -> None:
    run_dir = tmp_path / "café runs 1" / "run a"
    files = write_tables(_result(), _table(), run_dir)

    assert list(files) == list(RESULT_FILES[:5])
    assert set(RESULT_FILES) == set(files) | {"report.html", "run.json"}
    for name, path in files.items():
        assert Path(path).is_absolute() and Path(path).name == name
        data = Path(path).read_bytes()
        assert not data.startswith(b"\xef\xbb\xbf"), name
        assert b"\r" not in data, name
        assert data.endswith(b"\n"), name

    scored = Path(files["contacts_scored.csv"]).read_text(encoding="utf-8").splitlines()
    assert scored[0] == ",".join(SCORED_COLUMNS)
    # Distances 3 decimals, probability 6 decimals, flags joined with ";".
    assert scored[1] == (
        "demo_case,B:1:ALA,A:10:LYS,4.500,5,3,4,3.000,4.500,3.000,0.800000,"
        "roles_inferred;out_of_calibration_range,synthetic-demo,synthetic_fixture"
    )
    # rank1 distance None -> empty cell; no flags -> empty cell.
    assert scored[2] == (
        "demo_case,B:2:GLY,A:11:ASP,4.500,5,0,1,7.900,9.000,,0.123457,,"
        "synthetic-demo,synthetic_fixture"
    )
    assert len(scored) == 3


def test_regression_withheld_has_no_probability(tmp_path: Path) -> None:
    files = write_tables(_result(), _table(), tmp_path)

    rows = _read(files["contacts_withheld.csv"])
    assert rows[0] == list(WITHHELD_COLUMNS)
    assert "p_contact" not in rows[0]
    assert not any("p_" in column or "prob" in column for column in rows[0])
    assert rows[1] == [
        "demo_case",
        "B:3:MLE",
        "A:10:LYS",
        "4.500",
        "5",
        "unmapped",
        "missing_pose_atoms",
        "2",
        "3",
        "4.200",
    ]
    stored = json.loads(Path(files["result.json"]).read_text(encoding="utf-8"))
    assert all("p_contact" not in row for row in stored["withheld"])
    assert all("p_contact" in row for row in stored["scored"])


def test_pair_features_columns_nan_and_outcome(tmp_path: Path) -> None:
    files = write_tables(_result(), _table(), tmp_path)
    rows = _read(files["pair_features.csv"])

    assert rows[0] == [
        "peptide_residue_id",
        "receptor_residue_id",
        "d_pose_0",
        "d_pose_1",
        "d_pose_2",
        "d_pose_3",
        "d_pose_4",
        "k_label",
        "k8",
        "status",
        "reason_codes",
        *FEATURE_COLUMNS,
    ]
    first = dict(zip(rows[0], rows[1], strict=True))
    assert [first[f"d_pose_{k}"] for k in range(5)] == ["3.000", "3.500", "4.500", "5.000", "9.000"]
    assert (first["k_label"], first["k8"], first["status"], first["reason_codes"]) == (
        "3",
        "4",
        "scored",
        "",
    )
    # Fractions and counts 4 decimals, distances 3, NaN -> empty.
    assert first["k_label_frac"] == "0.6000"
    assert first["range_distance_A"] == "6.000"
    assert first["n_atom_pairs_cstar_median"] == "2.0000"
    assert first["seq_dist_to_closure"] == ""

    unmapped = dict(zip(rows[0], rows[3], strict=True))
    assert [unmapped[f"d_pose_{k}"] for k in range(5)] == ["", "4.000", "4.200", "", "6.000"]
    assert (unmapped["status"], unmapped["reason_codes"]) == ("unmapped", "missing_pose_atoms")
    assert all(unmapped[name] == "" for name in FEATURE_COLUMNS)
    assert len(rows) == 4


def test_json_files_round_trip(tmp_path: Path) -> None:
    result = _result()
    files = write_tables(result, _table(), tmp_path)

    stored = json.loads(Path(files["result.json"]).read_text(encoding="utf-8"))
    assert CaseResult.model_validate(stored) == result
    header = json.loads(Path(files["summary.json"]).read_text(encoding="utf-8"))
    assert ResultHeader.model_validate(header) == result.header
    assert "scored" not in header


def test_empty_result_writes_header_only_tables(tmp_path: Path) -> None:
    result = _result()
    header = result.header.model_copy(
        update={"candidate_count": 0, "scored_count": 0, "withheld_count": 0}
    )
    empty = CaseResult(header=header, scored=[], withheld=[])
    table = PairTable(
        peptide_ids=[],
        receptor_ids=[],
        distances=np.zeros((0, 5)),
        k_label=np.zeros(0, dtype=np.int64),
        k8=np.zeros(0, dtype=np.int64),
        features={name: np.zeros(0) for name in FEATURE_COLUMNS},
        status=[],
        reason_codes=[],
        c_star_A=4.5,
        candidate_radius_A=8.0,
        n_poses=5,
    )
    files = write_tables(empty, table, tmp_path)
    for name in ("contacts_scored.csv", "contacts_withheld.csv", "pair_features.csv"):
        assert len(_read(files[name])) == 1, name
