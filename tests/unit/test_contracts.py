"""contracts.py: the invariants the Pydantic models enforce by construction."""

from __future__ import annotations

import math
import typing
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

import ringpepcert.types as pair_types
from ringpepcert.contracts import (
    AtomRef,
    Bundle,
    BundleMember,
    BundlePolicy,
    CaseManifest,
    Closure,
    ErrorItem,
    FeatureScorer,
    IsotonicCalibrator,
    LogisticScorer,
    PoseAgreement,
    Question,
    Roles,
    RunState,
    RunStatus,
    ScoredContact,
    WithheldContact,
)
from ringpepcert.errors import RingpepCertError
from ringpepcert.names import (
    C_STAR_A,
    CANDIDATE_RADIUS_A,
    EVIDENCE_ONLY_C_STAR_A,
    FEATURE_COLUMNS,
    N_POSES,
)


def _bundle_fields(**overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "bundle_id": "unit-b2",
        "bundle_kind": "baseline_b2_dev",
        "label_basis": "provisional",
        "notice": "unit test bundle",
        "engines": ["protenix-v2"],
        "c_star_A": 4.5,
        "features": ["k_label_frac", "min_distance_A"],
        "members": [
            {
                "scorer": {"kind": "feature", "feature": "k_label_frac"},
                "calibrator": {"x": [0.0, 1.0], "y": [0.1, 0.9]},
            }
        ],
        "created": "2026-12-08",
    }
    fields.update(overrides)
    return fields


def _logistic_member(**overrides: Any) -> dict[str, Any]:
    scorer = {
        "kind": "logistic",
        "intercept": 0.0,
        "coef": [1.0, -1.0],
        "mean": [0.0, 5.0],
        "scale": [1.0, 2.0],
    }
    scorer.update(overrides)
    return {"scorer": scorer, "calibrator": {"x": [-1.0, 1.0], "y": [0.0, 1.0]}}


# --------------------------------------------------------------------------- Roles


def test_roles_reject_overlap_duplicates_and_empty_lists() -> None:
    roles = Roles(peptide_chains=["B", "C"], receptor_chains=["A"])
    assert (roles.source, roles.closures, roles.schema_version) == (
        "declared",
        [],
        "ringpepcert.roles.v1",
    )
    with pytest.raises(ValidationError, match="both peptide and receptor"):
        Roles(peptide_chains=["A", "B"], receptor_chains=["B"])
    with pytest.raises(ValidationError, match="duplicate peptide"):
        Roles(peptide_chains=["B", "B"], receptor_chains=["A"])
    with pytest.raises(ValidationError, match="duplicate receptor"):
        Roles(peptide_chains=["B"], receptor_chains=["A", "A"])
    with pytest.raises(ValidationError):
        Roles(peptide_chains=[], receptor_chains=["A"])
    with pytest.raises(ValidationError):
        Roles(peptide_chains=["B"], receptor_chains=[])
    with pytest.raises(ValidationError):
        Roles(peptide_chains=["B"], receptor_chains=["A"], source="guessed")


# --------------------------------------------------------------------------- calibrator


def test_isotonic_calibrator_rejects_non_monotone_knots() -> None:
    flat = IsotonicCalibrator(x=[0.0, 0.5, 1.0], y=[0.2, 0.2, 0.7])  # plateaus are allowed in y
    assert flat.y == [0.2, 0.2, 0.7]
    assert IsotonicCalibrator(x=[0.0, 1.0], y=[0.0, 1.0]).kind == "isotonic"

    with pytest.raises(ValidationError, match="non-decreasing"):
        IsotonicCalibrator(x=[0.0, 0.5, 1.0], y=[0.2, 0.6, 0.5])
    with pytest.raises(ValidationError, match="strictly increasing"):
        IsotonicCalibrator(x=[0.0, 0.5, 0.5], y=[0.2, 0.3, 0.5])  # repeated x
    with pytest.raises(ValidationError, match="strictly increasing"):
        IsotonicCalibrator(x=[0.0, 1.0, 0.5], y=[0.2, 0.3, 0.5])  # decreasing x
    with pytest.raises(ValidationError, match="same length"):
        IsotonicCalibrator(x=[0.0, 0.5, 1.0], y=[0.2, 0.5])
    with pytest.raises(ValidationError, match=r"\[0, 1\]"):
        IsotonicCalibrator(x=[0.0, 1.0], y=[0.2, 1.2])
    with pytest.raises(ValidationError, match=r"\[0, 1\]"):
        IsotonicCalibrator(x=[0.0, 1.0], y=[-0.1, 0.5])
    with pytest.raises(ValidationError):
        IsotonicCalibrator(x=[0.0], y=[0.5])  # one knot is not a map


# --------------------------------------------------------------------------- Bundle


def test_bundle_defaults_come_from_the_fixed_constants() -> None:
    bundle = Bundle(**_bundle_fields())
    assert (bundle.n_poses, bundle.candidate_radius_A) == (N_POSES, CANDIDATE_RADIUS_A) == (5, 8.0)
    assert bundle.conditions == ["*"]
    assert bundle.required_inputs == ["poses"]
    assert bundle.policy == BundlePolicy(min_poses_required=5, withhold_out_of_range=False)
    assert isinstance(bundle.members[0].scorer, FeatureScorer)
    logistic = Bundle(**_bundle_fields(members=[_logistic_member()]))
    assert isinstance(logistic.members[0].scorer, LogisticScorer)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        pytest.param(
            {
                "members": [
                    {
                        **_bundle_fields()["members"][0],
                        "scorer": {"kind": "feature", "feature": "k8_frac"},
                    }
                ]
            },
            "not in features",
            id="scorer_feature_not_listed",
        ),
        pytest.param(
            {"members": [_logistic_member(coef=[1.0])]},
            "match the number",
            id="logistic_coef_length",
        ),
        pytest.param(
            {"members": [_logistic_member(mean=[0.0, 1.0, 2.0])]},
            "match the number",
            id="logistic_mean_length",
        ),
        pytest.param(
            {"members": [_logistic_member(scale=[1.0, 0.0])]}, "positive", id="logistic_zero_scale"
        ),
        pytest.param({"n_poses": 4}, "fixed by the preregistration", id="n_poses_4"),
        pytest.param({"candidate_radius_A": 8.5}, "fixed by the preregistration", id="radius_8.5"),
        pytest.param({"c_star_A": 0.0}, "c_star_A", id="c_star_zero"),
        pytest.param({"c_star_A": -4.5}, "c_star_A", id="c_star_negative"),
        pytest.param({"c_star_A": 5.0}, "fixed at 4.5", id="c_star_5.0"),
        pytest.param({"c_star_A": 9.0}, "c_star_A", id="c_star_above_radius"),
        pytest.param({"c_star_A": math.inf}, "c_star_A", id="c_star_inf"),
        pytest.param({"c_star_A": math.nan}, "c_star_A", id="c_star_nan"),
        pytest.param(
            {"features": ["k_label_frac", "plddt_mean"]}, "plddt_mean", id="unknown_feature"
        ),
        pytest.param(
            {"features": ["k_label_frac", "k_label_frac"]}, "listed twice", id="feature_twice"
        ),
        pytest.param(
            {"members": [_logistic_member(scale=[1.0, math.inf])]},
            "finite",
            id="logistic_inf_scale",
        ),
        pytest.param(
            {"members": [_logistic_member(coef=[math.nan, -1.0])]}, "finite", id="logistic_nan_coef"
        ),
        pytest.param({"bundle_id": "Has Space"}, "bundle_id", id="bundle_id_pattern"),
        pytest.param({"bundle_kind": "final"}, "bundle_kind", id="unknown_kind"),
        pytest.param({"label_basis": "true"}, "label_basis", id="unknown_label_basis"),
        pytest.param({"engines": []}, "engines", id="no_engine"),
        pytest.param({"features": []}, "features", id="no_feature"),
        pytest.param({"members": []}, "members", id="no_member"),
        pytest.param({"required_inputs": ["poses", "msa"]}, "required_inputs", id="unknown_input"),
        pytest.param({"policy": {"min_poses_required": 6}}, "min_poses_required", id="min_poses_6"),
        pytest.param({"policy": {"min_poses_required": 0}}, "min_poses_required", id="min_poses_0"),
    ],
)
def test_bundle_rejects_inconsistent_content(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Bundle(**_bundle_fields(**overrides))


def _error_types(fields: dict[str, Any]) -> list[tuple[tuple[Any, ...], str]]:
    """``(location, error type)`` of every schema error ``Bundle(**fields)`` raises."""
    with pytest.raises(ValidationError) as caught:
        Bundle(**fields)
    return [(tuple(err["loc"]), err["type"]) for err in caught.value.errors()]


def test_bundle_pins_c_star_to_the_registered_cutoff() -> None:
    """``c_star_A`` is a constant of the tool (4.5 A); a bundle may state it, not choose it.

    Why it is pinned. ``p_contact`` is the probability that the pair's minimum heavy-atom
    distance in the experimental structure is at most c*. A bundle's calibration was fitted
    to labels at the bundle's own c*, and the core computes ``k_label`` with the value the
    bundle states. A bundle stating 5.0 would therefore return well-formed numbers that
    answer "contact at 5.0 A" under a report text that says 4.5 A. Nothing downstream
    could notice, so the file is refused when it is read.

    The run without a bundle uses the same constant, so ``k_label`` means the same thing
    in an evidence-only run and in a scored run.
    """
    assert C_STAR_A == EVIDENCE_ONLY_C_STAR_A == 4.5
    assert Bundle(**_bundle_fields(c_star_A=4.5)).c_star_A == C_STAR_A
    assert Bundle(**_bundle_fields(c_star_A=C_STAR_A)).c_star_A == 4.5

    # Inside the allowed range (0, 8], but not the registered value: the pin refuses it.
    # 8.0 is the candidate radius itself, the largest value the range check lets through.
    for other in (5.0, 4.0, 4.4999, 4.5001, 1e-9, CANDIDATE_RADIUS_A):
        with pytest.raises(ValidationError, match="fixed at 4.5"):
            Bundle(**_bundle_fields(c_star_A=other))
    # Outside the range, or not a number at all.
    for other in (0.0, -4.5, 9.0, math.inf, -math.inf, math.nan):
        with pytest.raises(ValidationError, match="c_star_A"):
            Bundle(**_bundle_fields(c_star_A=other))
    with pytest.raises(ValidationError, match="c_star_A"):
        Bundle(**{k: v for k, v in _bundle_fields().items() if k != "c_star_A"})  # no default


def test_bundle_rejects_c_star_above_candidate_radius() -> None:
    """``c_star_A <= candidate_radius_A`` is a rule of its own, not a side effect of the pin.

    Candidates are the pairs within the radius R = 8 A in at least one pose; ``k8`` counts
    the poses with d <= R and ``k_label`` the poses with d <= c*. Every label contact has
    to be a candidate, i.e. d <= c* must imply d <= R for every distance d, which holds
    exactly when c* <= R (take d = c* for the "only if"). With c* = 9 a pose at 8.5 A
    counts for ``k_label`` and not for ``k8``, so ``k_label > k8`` becomes possible, and a
    pair at 8.5 A in all five poses would be a contact in every pose without ever being a
    candidate. Equality c* = R is consistent.

    The error for 9.0 comes from the bound on the field (``less_than_equal``), before the
    model-level pin runs: if the pin were ever lifted, the bound would still stand.
    Infinity is above every radius too; it is refused one step earlier, as a non-finite
    number (``finite_number``).
    """
    assert 0 < C_STAR_A <= CANDIDATE_RADIUS_A
    for above in (9.0, 8.000001, 100.0):
        assert _error_types(_bundle_fields(c_star_A=above)) == [(("c_star_A",), "less_than_equal")]
    assert _error_types(_bundle_fields(c_star_A=math.inf)) == [(("c_star_A",), "finite_number")]
    # The radius itself passes the bound; what refuses it is the pin (a model-level error).
    assert _error_types(_bundle_fields(c_star_A=CANDIDATE_RADIUS_A)) == [((), "value_error")]


def test_bundle_rejects_features_outside_the_pair_schema() -> None:
    """Every name in ``features`` must be a column of the declared pair schema, once.

    The old check compared the scorer's feature with the bundle's own list only, so a
    bundle could be consistent in itself and still name a column the pair table does not
    have; it loaded, became the default by kind, and failed with KeyError when scored.
    """
    assert pair_types.FEATURE_COLUMNS is FEATURE_COLUMNS  # one definition, re-exported
    assert len(FEATURE_COLUMNS) == len(set(FEATURE_COLUMNS)) == 18

    def one_feature(name: str) -> dict[str, Any]:
        member = {
            "scorer": {"kind": "feature", "feature": name},
            "calibrator": {"x": [0.0, 1.0], "y": [0.1, 0.9]},
        }
        return _bundle_fields(features=[name], members=[member])

    for name in FEATURE_COLUMNS[:11]:
        assert Bundle(**one_feature(name), feature_schema="ringpepcert.pairs.v1").features == [name]
    for name in FEATURE_COLUMNS[11:]:
        with pytest.raises(ValidationError, match="not defined by ringpepcert.pairs.v1"):
            Bundle(**one_feature(name), feature_schema="ringpepcert.pairs.v1")
    for name in FEATURE_COLUMNS:  # each defined column is usable on its own
        assert Bundle(
            **one_feature(name),
            schema_version="ringpepcert.bundle.v2",
            feature_schema="ringpepcert.pairs.v2",
        ).features == [name]
    assert Bundle(
        **_bundle_fields(
            features=list(FEATURE_COLUMNS),
            schema_version="ringpepcert.bundle.v2",
            feature_schema="ringpepcert.pairs.v2",
        )
    ).features == list(FEATURE_COLUMNS)

    # Self-consistent, but not a column of the schema. Names are compared exactly.
    for name in ("plddt_mean", "K_label_frac", "k_label_frac ", ""):
        with pytest.raises(ValidationError, match="not defined by ringpepcert.pairs.v1"):
            Bundle(**one_feature(name))
    # A listed but unused unknown column is refused as well: "features" is the bundle's
    # statement of what it reads, and the logistic scorer reads all of it.
    with pytest.raises(ValidationError, match="plddt_mean"):
        Bundle(**_bundle_fields(features=["k_label_frac", "plddt_mean"]))
    with pytest.raises(ValidationError, match="listed twice"):
        Bundle(**_bundle_fields(features=["k_label_frac", "min_distance_A", "k_label_frac"]))


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf], ids=["nan", "inf", "neg_inf"])
def test_bundle_models_refuse_non_finite_numbers(bad: float) -> None:
    """No number in a bundle may be NaN or infinite.

    The comparison checks cannot do this job: every comparison with NaN is False, so
    ``b <= a``, ``b < a``, ``min(y) < 0``, ``max(y) > 1`` and ``scale <= 0`` all let NaN
    through, and ``[0, inf]`` is a strictly increasing x. What such a value did before:
    NaN knots or coefficients turned probabilities into NaN (rows withheld as
    "missing_feature" although no feature was missing), and ``scale = inf`` mapped every
    row to the same logit, i.e. one constant probability without any flag.
    """
    finite = ("finite_number",)

    def types_of(model: type[BaseModel], **fields: Any) -> tuple[str, ...]:
        with pytest.raises(ValidationError) as caught:
            model(**fields)
        return tuple(err["type"] for err in caught.value.errors())

    assert types_of(IsotonicCalibrator, x=[0.0, bad], y=[0.1, 0.9]) == finite
    assert types_of(IsotonicCalibrator, x=[bad, 1.0], y=[0.1, 0.9]) == finite
    assert types_of(IsotonicCalibrator, x=[0.0, 0.5, 1.0], y=[0.1, bad, 0.9]) == finite
    good = {"intercept": 0.0, "coef": [1.0, -1.0], "mean": [0.0, 5.0], "scale": [1.0, 2.0]}
    assert LogisticScorer(**good).scale == [1.0, 2.0]
    assert types_of(LogisticScorer, **{**good, "intercept": bad}) == finite
    for name in ("coef", "mean", "scale"):
        assert types_of(LogisticScorer, **{**good, name: [1.0, bad]}) == finite
    # Inside a whole bundle the same value is refused wherever it sits.
    nested = _bundle_fields(members=[_logistic_member(mean=[bad, 5.0])])
    assert [kind for _loc, kind in _error_types(nested)] == ["finite_number"]
    label_detail = _bundle_fields(label_basis_detail={"auc": bad})
    assert any(kind == "finite_number" for _loc, kind in _error_types(label_detail))


# --------------------------------------------------------------------------- enums and optional fields


def test_run_state_lists_only_states_analyze_case_returns() -> None:
    # analyze_case ends as completed (everything scored or withheld by rule), partial
    # (evidence-only, or some rows unscorable) or failed. "unsupported" is a validation
    # status; a published run state that no code path returns would be a false promise.
    assert typing.get_args(RunState) == ("completed", "partial", "failed")
    for state in typing.get_args(RunState):
        assert RunStatus(status=state).status == state
    for not_a_run_state in ("unsupported", "supported", "needs_input", "", "Completed"):
        with pytest.raises(ValidationError):
            RunStatus(status=not_a_run_state)
    # The schema the MCP tool publishes is generated from the same alias.
    assert RunStatus.model_json_schema()["properties"]["status"]["enum"] == [
        "completed",
        "partial",
        "failed",
    ]


def test_question_ids_cover_every_question_validate_case_can_ask() -> None:
    assert typing.get_args(Question.model_fields["id"].annotation) == (
        "choose_case",
        "declare_roles",
        "declare_condition",
    )
    question = Question(id="declare_condition", text="t", how_to_answer="pass condition")
    assert question.options == []
    with pytest.raises(ValidationError):
        Question(id="declare_engine", text="t", how_to_answer="h")


def test_atom_ref_insertion_code_is_optional() -> None:
    # None means "not stated": a roles.v1 file written before the field existed stays valid,
    # and a closure end can still be told apart from its neighbour 52 / 52A when it is given.
    plain = AtomRef(chain="B", seq=52, atom="SG")
    assert (plain.comp, plain.ins) == (None, None)
    assert AtomRef(chain="B", seq=52, atom="SG", ins="A").ins == "A"
    assert AtomRef(chain="B", seq=52, atom="SG", ins="A") != plain
    roles = Roles.model_validate(
        {
            "schema_version": "ringpepcert.roles.v1",
            "peptide_chains": ["B"],
            "receptor_chains": ["A"],
            "closures": [
                {
                    "kind": "disulfide",
                    "atom_a": {"chain": "B", "seq": 2, "atom": "SG"},
                    "atom_b": {"chain": "B", "seq": 9, "atom": "SG", "comp": "CYS", "ins": "A"},
                }
            ],
        }
    )
    assert (roles.closures[0].atom_a.ins, roles.closures[0].atom_b.ins) == (None, "A")
    assert "ins" not in roles.closures[0].atom_a.model_dump(exclude_none=True)


# --------------------------------------------------------------------------- extra keys


@pytest.mark.parametrize(
    ("model", "fields"),
    [
        pytest.param(Roles, {"peptide_chains": ["B"], "receptor_chains": ["A"]}, id="Roles"),
        pytest.param(AtomRef, {"chain": "B", "seq": 1, "atom": "N"}, id="AtomRef"),
        pytest.param(
            IsotonicCalibrator, {"x": [0.0, 1.0], "y": [0.0, 1.0]}, id="IsotonicCalibrator"
        ),
        pytest.param(FeatureScorer, {"feature": "k_label_frac"}, id="FeatureScorer"),
        pytest.param(BundlePolicy, {}, id="BundlePolicy"),
        pytest.param(Bundle, _bundle_fields(), id="Bundle"),
        pytest.param(ErrorItem, {"code": "unknown_run", "message": "m"}, id="ErrorItem"),
        pytest.param(PoseAgreement, {}, id="PoseAgreement"),
        pytest.param(
            CaseManifest,
            {"case_id": "c", "engine": "protenix-v2", "poses": ["a.cif"]},
            id="CaseManifest",
        ),
        pytest.param(
            WithheldContact,
            {
                "peptide_residue_id": "B:1:ALA",
                "receptor_residue_id": "A:1:GLY",
                "status": "unscorable",
                "reason_codes": ["missing_feature"],
            },
            id="WithheldContact",
        ),
        pytest.param(
            ScoredContact,
            {
                "peptide_residue_id": "B:1:ALA",
                "receptor_residue_id": "A:1:GLY",
                "p_contact": 0.5,
                "k_label": 3,
                "k8": 4,
                "min_distance_A": 3.0,
                "median_distance_A": 4.0,
            },
            id="ScoredContact",
        ),
    ],
)
def test_extra_keys_are_rejected(model: type[BaseModel], fields: dict[str, Any]) -> None:
    model(**fields)  # the fields alone are valid
    with pytest.raises(ValidationError, match="[Ee]xtra"):
        model(**fields, unexpected_key=1)


def test_extra_keys_are_rejected_inside_nested_models() -> None:
    member = {**_bundle_fields()["members"][0], "weight": 2.0}
    with pytest.raises(ValidationError, match="[Ee]xtra"):
        Bundle(**_bundle_fields(members=[member]))
    with pytest.raises(ValidationError, match="[Ee]xtra"):
        BundleMember(
            scorer={"kind": "feature", "feature": "k8_frac", "power": 2},
            calibrator={"x": [0.0, 1.0], "y": [0.0, 1.0]},
        )
    with pytest.raises(ValidationError, match="[Ee]xtra"):
        Closure(
            kind="disulfide",
            atom_a={"chain": "B", "seq": 2, "atom": "SG", "element": "S"},
            atom_b={"chain": "B", "seq": 9, "atom": "SG"},
        )


# --------------------------------------------------------------------------- contacts


def test_contact_models_keep_probabilities_and_reasons_apart() -> None:
    ids = {"peptide_residue_id": "B:1:ALA", "receptor_residue_id": "A:1:GLY"}
    evidence = {"k_label": 3, "k8": 4, "min_distance_A": 3.0, "median_distance_A": 4.0}

    assert "p_contact" not in WithheldContact.model_fields
    with pytest.raises(ValidationError):  # no probability at all is not a scored contact
        ScoredContact(**ids, **evidence)
    for bad in (-0.001, 1.001, math.nan, math.inf):
        with pytest.raises(ValidationError):
            ScoredContact(**ids, **evidence, p_contact=bad)
    for good in (0.0, 1.0):
        assert ScoredContact(**ids, **evidence, p_contact=good).p_contact == good
    with pytest.raises(ValidationError):  # pose counts cannot exceed the number of poses
        ScoredContact(**ids, **{**evidence, "k8": 6}, p_contact=0.5)

    with pytest.raises(ValidationError):  # a withheld row must say why
        WithheldContact(**ids, status="unscorable", reason_codes=[])
    with pytest.raises(ValidationError):
        WithheldContact(**ids, status="scored", reason_codes=["x"])
    bare = WithheldContact(**ids, status="unmapped", reason_codes=["missing_pose_atoms"])
    assert (bare.k_label, bare.k8, bare.median_distance_A) == (None, None, None)


def test_case_manifest_pairs_summaries_with_poses() -> None:
    poses = [f"s{i}.cif" for i in range(5)]
    manifest = CaseManifest(case_id="c", engine="protenix-v2", poses=poses)
    assert (manifest.condition, manifest.summaries, manifest.roles) == ("unknown", None, None)
    with pytest.raises(ValidationError, match="one entry per pose"):
        CaseManifest(case_id="c", engine="protenix-v2", poses=poses, summaries=["s0.json"])
    with pytest.raises(ValidationError):
        CaseManifest(case_id="", engine="protenix-v2", poses=poses)


def test_error_carries_a_structured_item() -> None:
    error = RingpepCertError("unknown_run", "no such run", hint="Use the id from analyze_case.")
    assert error.item == ErrorItem(
        code="unknown_run", message="no such run", hint="Use the id from analyze_case.", path=None
    )
    assert str(error) == "unknown_run: no such run"
    with pytest.raises(ValidationError):
        RingpepCertError("not_a_code", "x")  # type: ignore[arg-type]
