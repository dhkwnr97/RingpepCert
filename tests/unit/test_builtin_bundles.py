"""The built-in RING model, synthetic fixture and legacy B2 baseline.

What is pinned here: the files load and are vouched for by ``SHA256SUMS``; the default
choice between them follows engine and condition; the B2 knots are the per-level contact
rates of the DEV counts given in the model card; the notice, the label-basis detail and the
training record state the same figures; the model card names the shipped file.

Hand derivation of the B2 knots. The calibrator is an isotonic fit of ``y`` on
``k_label / 5`` over the 41,775 DEV pairs of the comparison set, without weights. Isotonic
least squares pools adjacent levels only where their means decrease; the six level rates
below increase strictly (0.028 < 0.075 < 0.107 < 0.229 < 0.317 < 0.756), so nothing is
pooled and each knot is its level's rate ``positives / pairs``.
"""

from __future__ import annotations

import hashlib
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from ringpepcert.predict.bundle import (
    BUNDLE_SUFFIX,
    SUMS_NAME,
    bundle_refs,
    choose_bundle,
    list_bundles,
    load_bundle,
    rejected_bundles,
)
from ringpepcert.predict.score import calibrate
from ringpepcert.settings import Settings, builtin_bundle_dir

B2 = "b2-dev-protenix-v2-v1"
SYNTHETIC = "synthetic-fixture-v1"
HOLO = "holo_receptor_template_given"
# SHA-256 of the released files (LF line endings). A change of either file fails here first.
RING = "rp-ring-dev-protenix-v2-s20261205"
DIGESTS = {
    RING: "1ee839de5fde5fc6dee3ec2fb13366ed0df0818f8aea1bda27f76189324ce945",
    B2: "be3f2eefe9b2bccb37062bd4cf8ab60cd8d31b3582af799d067a1376ded33418",
    SYNTHETIC: "ab413a015e5ed31525255def3ee8201ccaddf69f2720b118b9c953d9ed291bb6",
}
# (positives, pairs) of the DEV comparison set at k_label = 0..5 (model card, section 5).
LEVEL_COUNTS = ((873, 30952), (321, 4261), (152, 1420), (171, 748), (210, 662), (2821, 3732))
MODEL_CARD = Path(__file__).resolve().parents[2] / "docs" / "model-cards" / f"{B2}.md"


def _b2():
    return load_bundle(builtin_bundle_dir() / f"{B2}{BUNDLE_SUFFIX}")


def test_all_built_in_bundles_load_and_are_listed(settings: Settings) -> None:
    folder = builtin_bundle_dir()
    assert sorted(p.name for p in folder.glob("*" + BUNDLE_SUFFIX)) == [
        f"{B2}{BUNDLE_SUFFIX}",
        f"{RING}{BUNDLE_SUFFIX}",
        f"{SYNTHETIC}{BUNDLE_SUFFIX}",
    ]
    for bundle_id, digest in DIGESTS.items():
        bundle, loaded = load_bundle(folder / f"{bundle_id}{BUNDLE_SUFFIX}")
        assert (bundle.bundle_id, loaded) == (bundle_id, digest)
    listed = [(b.bundle_id, d) for b, d, _path in list_bundles(settings)]
    assert listed == [
        (B2, DIGESTS[B2]),
        (RING, DIGESTS[RING]),
        (SYNTHETIC, DIGESTS[SYNTHETIC]),
    ]  # file-name order
    assert rejected_bundles(settings) == []


def test_sha256sums_lists_all_files_in_canonical_form() -> None:
    """LF, no byte order mark, one ``<sha256>  <name>`` line per bundle, sorted by name.

    That is the form ``scripts/make_synthetic_bundle.py`` writes and checks, so its
    ``--check`` keeps passing with the B2 line in the file.
    """
    data = (builtin_bundle_dir() / SUMS_NAME).read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data
    expected = "".join(f"{DIGESTS[name]}  {name}{BUNDLE_SUFFIX}\n" for name in sorted(DIGESTS))
    assert data.decode("utf-8") == expected
    for name, digest in DIGESTS.items():
        content = (builtin_bundle_dir() / f"{name}{BUNDLE_SUFFIX}").read_bytes()
        assert hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest() == digest


@pytest.mark.parametrize(
    ("engine", "condition", "chosen"),
    [
        ("protenix-v2", HOLO, B2),
        ("protenix-v2", "unknown", None),  # restricted to one condition: never assumed
        ("protenix-v2", "apo run", None),
        ("synthetic-fixture", "synthetic", SYNTHETIC),
        ("synthetic-fixture", HOLO, SYNTHETIC),  # the synthetic bundle takes any condition
        ("af3", HOLO, None),  # no bundle for another engine
    ],
)
def test_default_choice_follows_engine_and_condition(
    settings: Settings, engine: str, condition: str, chosen: str | None
) -> None:
    refs = bundle_refs(
        settings,
        engine=engine,
        condition=condition,
        has_summaries=False,
        has_closures=False,
        has_full_data=False,
    )
    assert choose_bundle(None, refs) == chosen


def test_b2_bundle_is_labelled_and_scoped() -> None:
    bundle, _digest = _b2()
    assert (bundle.bundle_kind, bundle.label_basis) == ("baseline_b2_dev", "provisional")
    assert (bundle.engines, bundle.conditions) == (["protenix-v2"], [HOLO])
    assert (bundle.features, bundle.required_inputs) == (["k_label_frac"], ["poses"])
    assert (bundle.c_star_A, bundle.n_poses, bundle.candidate_radius_A) == (4.5, 5, 8.0)
    (member,) = bundle.members
    assert (member.scorer.kind, member.scorer.feature) == ("feature", "k_label_frac")
    assert bundle.policy.min_poses_required == 5 and not bundle.policy.withhold_out_of_range


def test_b2_knots_are_the_level_rates_of_the_model_card_counts() -> None:
    bundle, _digest = _b2()
    (member,) = bundle.members
    assert member.calibrator.x == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    rates = [Fraction(pos, n) for pos, n in LEVEL_COUNTS]
    assert all(a < b for a, b in zip(rates, rates[1:], strict=False))  # nothing to pool
    assert member.calibrator.y == [float(rate) for rate in rates]
    training = bundle.training
    assert sum(n for _pos, n in LEVEL_COUNTS) == training["n_pairs"] == 41775
    assert sum(pos for pos, _n in LEVEL_COUNTS) == training["n_positive_pairs"] == 4548
    assert (training["n_cases"], training["n_groups"]) == (142, 55)
    assert training["excluded_cases"] == ["9DBN_B"] and training["split"] == "DEV"
    assert training["weighting"] == "none" and training["dev_oof_fold_method"] == "gate-groupkfold"


def test_k_over_5_lands_on_the_knots_exactly() -> None:
    """``k / 5`` is the double of the JSON knot, and np.interp returns the knot's y there."""
    bundle, _digest = _b2()
    (member,) = bundle.members
    raw = np.arange(6) / 5
    assert raw.tolist() == member.calibrator.x
    p, out_of_range = calibrate(raw, member.calibrator)
    assert p.tolist() == member.calibrator.y
    assert not out_of_range.any()


def test_b2_notice_detail_and_training_state_the_same_figures() -> None:
    """The figures a user reads (notice) agree with the record they come from (training,
    label_basis_detail), at the precision the notice prints."""
    bundle, _digest = _b2()
    notice, training, detail = bundle.notice, bundle.training, bundle.label_basis_detail
    for phrase in ("DEV-calibrated B2 baseline", "NOT evaluated on TEST", "PROVISIONAL", "A5"):
        assert phrase in notice, phrase
    assert f"Brier {training['dev_oof_hierarchical_brier']:.4f}" in notice
    low, high = training["dev_oof_brier_ci95_low"], training["dev_oof_brier_ci95_high"]
    assert f"95% CI {low:.4f}-{high:.4f}" in notice
    assert f"{training['dev_bootstrap_n']:,} group-bootstrap draws" in notice
    assert (
        round(training["dev_oof_hierarchical_brier"], 6) == training["gate_b2_brier_hierarchical"]
    )
    # A5 item 5: both denominators, always together.
    assert (
        detail["provisional_pool_eval_pdbs"],
        detail["provisional_pool_split_groups"],
        detail["provisional_pool_comparisons"],
        detail["provisional_pool_kappa"],
    ) == ("27", "15", "209", "0.7048")
    assert (
        detail["strict_a2_eval_pdbs"],
        detail["strict_a2_split_groups"],
        detail["strict_a2_comparisons"],
        detail["strict_a2_kappa"],
    ) == ("18", "11", "105", "0.7605")
    assert detail["registered_min_eval_pdbs"] == "20"
    assert "0.7048 on 27 PDBs/15 groups" in notice and "0.7605 on 18 PDBs/11 groups" in notice
    assert "registered minimum 20" in notice
    assert "conditional on the pair being observable" in notice


def test_model_card_names_the_shipped_file_and_its_knots() -> None:
    """docs/model-cards describes this file: its id, its SHA-256 and its six knots."""
    card = MODEL_CARD.read_text(encoding="utf-8")
    bundle, digest = _b2()
    assert B2 in card and digest in card
    for k, (pos, n) in enumerate(LEVEL_COUNTS):
        assert f"{n:,}" in card and f"{pos:,}" in card, k
        assert f"{bundle.members[0].calibrator.y[k]:.4f}" in card, k
    for phrase in ("PROVISIONAL", "TEST", "DEV", "0.7048", "0.7605", "0.678", "1,856", "4,560"):
        assert phrase in card, phrase
