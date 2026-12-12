"""Common contracts shared by the core, the CLI and the MCP server.

Rules these models enforce by construction:

* A scored contact always has a numeric ``p_contact``; a withheld contact has no such
  field at all (``extra="forbid"``), so a withheld pair cannot be reported as a hit.
* ``bundle_kind`` and ``label_basis`` are copied from the model bundle, never decided in code.
* Every failure is an ``ErrorItem`` with a stable ``code`` and a concrete ``hint``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .names import (
    C_STAR_A,
    CANDIDATE_RADIUS_A,
    FEATURE_COLUMNS,
    FEATURE_COLUMNS_V1,
    N_POSES,
    SCHEMA_BUNDLE,
    SCHEMA_CASE,
    SCHEMA_PAIRS_V1,
    SCHEMA_RESULT,
    SCHEMA_ROLES,
)

# --------------------------------------------------------------------------- enums

ErrorCode = Literal[
    "path_not_allowed",  # outside the allowed folders
    "path_not_found",
    "manifest_missing",  # no case.json and nothing discoverable
    "manifest_invalid",
    "pose_count",  # not exactly five poses
    "pose_unreadable",
    "summary_unreadable",
    "roles_invalid",  # declared chain does not exist, overlap between roles, ...
    "unknown_handle",
    "stale_handle",  # input files changed after validate_case
    "unknown_run",
    "bundle_missing",  # requested bundle id is not installed
    "bundle_invalid",  # schema or digest check failed
    "incompatible_bundle",  # bundle does not cover this engine / inputs / fixed constants
    "output_not_writable",
    "internal_error",
]

BundleKind = Literal["synthetic_fixture", "baseline_b2_dev", "provisional_dev", "frozen_release"]
LabelBasis = Literal["not_applicable", "provisional", "confirmed", "indeterminate"]
ValidationStatus = Literal["supported", "needs_input", "unsupported", "input_unreadable"]
RunState = Literal["completed", "partial", "failed"]
WithheldStatus = Literal["unmapped", "unscorable", "withheld_by_policy"]
RolesSource = Literal["declared", "arguments", "inferred"]
ClosureKind = Literal["head_to_tail", "disulfide", "thioether", "lactam", "linker", "other"]
RequiredInput = Literal["poses", "summaries", "closures", "full_data_sample_0"]

# Reason codes attached to withheld rows and to flags on scored rows. Plain strings so
# that a newer bundle policy can add codes without a schema bump; these are the known ones.
REASON_MISSING_POSE_ATOMS = "missing_pose_atoms"  # residue absent in at least one pose
REASON_ATOM_SET_DIFFERS = "atom_set_differs"  # heavy-atom names differ between poses
REASON_NO_COMPATIBLE_BUNDLE = "no_compatible_bundle"  # evidence-only run, no probability
REASON_MISSING_FEATURE = "missing_feature"  # a feature the bundle needs is NaN
REASON_POLICY_MIN_POSES = "policy_min_poses"
FLAG_OUT_OF_CALIBRATION_RANGE = "out_of_calibration_range"  # score clipped to the calibrated range
FLAG_ROLES_INFERRED = "roles_inferred"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _BundleModel(BaseModel):
    """Base of the model-bundle classes: unknown keys and non-finite numbers are refused.

    ``json`` reads the tokens ``NaN`` and ``Infinity``; a bundle holding one would turn
    every probability it touches into NaN, so the file is refused when it is loaded.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


# --------------------------------------------------------------------------- errors


class ErrorItem(_Model):
    code: ErrorCode
    message: str
    hint: str | None = Field(
        default=None, description="The single next action that resolves the error."
    )
    path: str | None = None


# --------------------------------------------------------------------------- inputs


class AtomRef(_Model):
    """One atom of a pose, addressed by label_asym_id, label_seq_id and atom name.

    ``comp`` and ``ins`` narrow the address when given; None means "not stated", so a
    roles file written without them stays valid.
    """

    chain: str
    seq: int
    atom: str
    comp: str | None = None
    ins: str | None = Field(default=None, description="Insertion code; omit when there is none.")


class Closure(_Model):
    """A covalent bond that closes the peptide ring, declared by the user or the adapter."""

    kind: ClosureKind
    atom_a: AtomRef
    atom_b: AtomRef


class Roles(_Model):
    """Which model chains are the peptide and which are the receptor.

    Chain identifiers are the pose's ``label_asym_id`` values. Chains named in neither
    list are ignored.
    """

    schema_version: Literal["ringpepcert.roles.v1"] = SCHEMA_ROLES
    peptide_chains: list[str] = Field(min_length=1)
    receptor_chains: list[str] = Field(min_length=1)
    closures: list[Closure] = Field(default_factory=list)
    source: RolesSource = "declared"

    @model_validator(mode="after")
    def _no_overlap(self) -> Roles:
        both = set(self.peptide_chains) & set(self.receptor_chains)
        if both:
            raise ValueError(f"chains declared as both peptide and receptor: {sorted(both)}")
        if len(set(self.peptide_chains)) != len(self.peptide_chains):
            raise ValueError("duplicate peptide chain")
        if len(set(self.receptor_chains)) != len(self.receptor_chains):
            raise ValueError("duplicate receptor chain")
        return self


class CaseManifest(_Model):
    """``case.json``. Relative paths are resolved against the manifest's folder."""

    schema_version: Literal["ringpepcert.case.v1"] = SCHEMA_CASE
    case_id: str = Field(min_length=1, max_length=120)
    engine: str = Field(description='Prediction engine, e.g. "protenix-v2" or "synthetic-fixture".')
    engine_version: str | None = None
    condition: str = Field(
        default="unknown",
        description='Applicability condition, e.g. "holo_receptor_template_given".',
    )
    poses: list[str] = Field(description="Five pose mmCIF files, sample order.")
    summaries: list[str] | None = Field(
        default=None, description="Per-pose confidence JSON, same order as poses."
    )
    full_data_sample_0: str | None = None
    config: str | None = None
    roles: Roles | str | None = Field(
        default=None,
        description="Inline roles, or the path of a roles.json file, or null to infer.",
    )

    @model_validator(mode="after")
    def _paired(self) -> CaseManifest:
        if self.summaries is not None and len(self.summaries) != len(self.poses):
            raise ValueError("summaries must have one entry per pose")
        return self


# --------------------------------------------------------------------------- model bundle


class FeatureScorer(_BundleModel):
    """Use one named feature as the raw score (B2 baseline: ``k_label_frac``)."""

    kind: Literal["feature"] = "feature"
    feature: str


class LogisticScorer(_BundleModel):
    """Standardise, then ``intercept + x . coef``; the calibrator maps this logit."""

    kind: Literal["logistic"] = "logistic"
    intercept: float
    coef: list[float]
    mean: list[float]
    scale: list[float]
    fill: list[float | None] | None = Field(default=None, exclude_if=lambda value: value is None)


class IsotonicCalibrator(_BundleModel):
    """Piecewise-linear monotone map; inputs outside ``[x[0], x[-1]]`` are clipped."""

    kind: Literal["isotonic"] = "isotonic"
    x: list[float] = Field(min_length=2)
    y: list[float] = Field(min_length=2)

    @model_validator(mode="after")
    def _monotone(self) -> IsotonicCalibrator:
        if len(self.x) != len(self.y):
            raise ValueError("x and y must have the same length")
        if any(b <= a for a, b in zip(self.x, self.x[1:], strict=False)):
            raise ValueError("x must be strictly increasing")
        if any(b < a for a, b in zip(self.y, self.y[1:], strict=False)):
            raise ValueError("y must be non-decreasing")
        if min(self.y) < 0.0 or max(self.y) > 1.0:
            raise ValueError("y must lie in [0, 1]")
        return self


class BundleMember(_BundleModel):
    scorer: FeatureScorer | LogisticScorer = Field(discriminator="kind")
    calibrator: IsotonicCalibrator


class BundlePolicy(_BundleModel):
    min_poses_required: int = Field(default=N_POSES, ge=1, le=N_POSES)
    withhold_out_of_range: bool = Field(
        default=False,
        description="If true, pairs whose raw score falls outside the calibrated range are withheld.",
    )


class Bundle(_BundleModel):
    """A model bundle: everything needed to turn pair features into ``p_contact``.

    Stored as plain JSON so that it can be inspected and hashed; no pickles.
    """

    schema_version: Literal["ringpepcert.bundle.v1", "ringpepcert.bundle.v2"] = SCHEMA_BUNDLE
    bundle_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,80}$")
    bundle_kind: BundleKind
    label_basis: LabelBasis
    label_basis_detail: dict[str, str | int | float] = Field(default_factory=dict)
    notice: str = Field(
        description="Shown on screen, in logs and in reports whenever this bundle is used."
    )
    engines: list[str] = Field(min_length=1)
    conditions: list[str] = Field(
        default_factory=lambda: ["*"], description='"*" accepts any condition.'
    )
    n_poses: int = N_POSES
    candidate_radius_A: float = CANDIDATE_RADIUS_A
    c_star_A: float = Field(gt=0, le=CANDIDATE_RADIUS_A)
    # Existing builders omit this field. New models must explicitly opt in to v2.
    feature_schema: Literal["ringpepcert.pairs.v1", "ringpepcert.pairs.v2"] = SCHEMA_PAIRS_V1
    features: list[str] = Field(
        min_length=1, description="Feature columns, in the order the scorers expect."
    )
    required_inputs: list[RequiredInput] = Field(default_factory=lambda: ["poses"])
    members: list[BundleMember] = Field(min_length=1)
    policy: BundlePolicy = Field(default_factory=BundlePolicy)
    training: dict[str, str | int | float | list[str]] = Field(default_factory=dict)
    created: str

    @model_validator(mode="after")
    def _consistent(self) -> Bundle:
        if self.n_poses != N_POSES or self.candidate_radius_A != CANDIDATE_RADIUS_A:
            raise ValueError("n_poses and candidate_radius_A are fixed by the preregistration")
        if self.c_star_A != C_STAR_A:
            raise ValueError(f"c_star_A is fixed at {C_STAR_A} by the preregistration")
        v2 = self.schema_version == "ringpepcert.bundle.v2"
        if v2 != (self.feature_schema == "ringpepcert.pairs.v2"):
            raise ValueError("Bundle and feature schema versions must agree")
        columns = FEATURE_COLUMNS_V1 if self.feature_schema == SCHEMA_PAIRS_V1 else FEATURE_COLUMNS
        unknown = [name for name in self.features if name not in columns]
        if unknown:
            raise ValueError(f"features not defined by {self.feature_schema}: {unknown}")
        if len(set(self.features)) != len(self.features):
            raise ValueError("a feature is listed twice")
        for m in self.members:
            s = m.scorer
            if isinstance(s, FeatureScorer):
                if s.feature not in self.features:
                    raise ValueError(f"scorer feature {s.feature!r} is not in features")
            else:
                n = len(self.features)
                if not (len(s.coef) == len(s.mean) == len(s.scale) == n):
                    raise ValueError("logistic scorer arrays must match the number of features")
                if v2:
                    allowed = {"ring_seq_dist", "ring_len_median_A", "ring_len_range_A"}
                    if (
                        s.fill is None
                        or len(s.fill) != n
                        or any(
                            (value is not None) != (name in allowed)
                            for name, value in zip(self.features, s.fill, strict=True)
                        )
                    ):
                        raise ValueError(
                            "v2 fill must match features and only impute ring measurements"
                        )
                elif s.fill is not None:
                    raise ValueError("v1 does not support imputation")
                if any(v <= 0 for v in s.scale):
                    raise ValueError("scale must be positive")
        return self


class BundleRef(_Model):
    """What a caller needs to know to choose a bundle."""

    bundle_id: str
    bundle_kind: BundleKind
    label_basis: LabelBasis
    engines: list[str]
    compatible: bool
    why_not: str | None = None
    notice: str


# --------------------------------------------------------------------------- tool results


class ChainInfo(_Model):
    chain_id: str
    kind: Literal["polymer", "non_polymer"]
    n_residues: int
    n_heavy_atoms: int
    sequence_preview: str
    role: Literal["peptide", "receptor", "unassigned"]


class Question(_Model):
    id: Literal["choose_case", "declare_roles", "declare_condition"]
    text: str
    options: list[str] = Field(default_factory=list)
    how_to_answer: str = Field(description="Which argument to pass on the next validate_case call.")


class ValidationResult(_Model):
    status: ValidationStatus
    case_handle: str | None = Field(
        default=None, description="Pass to analyze_case. Bound to the input file hashes."
    )
    case_id: str | None = None
    case_dir: str | None = None
    engine: str | None = None
    engine_version: str | None = None
    condition: str | None = None
    n_poses: int = 0
    chains: list[ChainInfo] = Field(default_factory=list)
    roles: Roles | None = None
    bundles: list[BundleRef] = Field(default_factory=list)
    default_bundle: str | None = Field(
        default=None, description="Used by analyze_case when bundle_id is omitted."
    )
    errors: list[ErrorItem] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    next_step: str = ""


class RunStatus(_Model):
    status: RunState
    run_id: str | None = None
    case_handle: str | None = None
    bundle_id: str | None = None
    bundle_kind: BundleKind | None = None
    label_basis: LabelBasis | None = None
    candidate_count: int = 0
    scored_count: int = 0
    withheld_count: int = 0
    run_dir: str | None = None
    report_path: str | None = None
    files: dict[str, str] = Field(default_factory=dict)
    reused: bool = Field(
        default=False, description="True when a finished run was returned without recomputation."
    )
    errors: list[ErrorItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    next_step: str = ""


class ScoredContact(_Model):
    peptide_residue_id: str
    receptor_residue_id: str
    p_contact: float = Field(
        ge=0.0,
        le=1.0,
        description="Probability given by the model bundle (see bundle_kind). Report as given; never re-estimate.",
    )
    k_label: int = Field(ge=0, le=N_POSES, description="Poses (of 5) within c_star_A.")
    k8: int = Field(ge=0, le=N_POSES, description="Poses (of 5) within 8 A.")
    min_distance_A: float
    median_distance_A: float
    rank1_distance_A: float | None = None
    flags: list[str] = Field(default_factory=list)


class WithheldContact(_Model):
    """A candidate pair without a probability. There is deliberately no ``p_contact`` field."""

    peptide_residue_id: str
    receptor_residue_id: str
    status: WithheldStatus
    reason_codes: list[str] = Field(min_length=1)
    k_label: int | None = None
    k8: int | None = None
    median_distance_A: float | None = None


class PoseAgreement(_Model):
    """Case-level warning indicator (exploratory, not a registered metric)."""

    jaccard_median: float | None = Field(
        default=None, description="Median pairwise Jaccard of the five poses' c_star contact sets."
    )
    n_pose_pairs: int = 0
    note: str = ""


class ResultHeader(_Model):
    schema_version: Literal["ringpepcert.result.v1", "ringpepcert.result.v2"] = SCHEMA_RESULT
    run_id: str
    tool_version: str
    created: str
    case_id: str
    case_handle: str
    engine: str
    engine_version: str | None = None
    condition: str
    n_poses: int
    peptide_chains: list[str]
    receptor_chains: list[str]
    roles_source: RolesSource
    candidate_radius_A: float
    c_star_A: float
    bundle_id: str | None
    bundle_kind: BundleKind | None
    bundle_sha256: str | None
    bundle_notice: str | None
    bundle_engines: list[str] = Field(default_factory=list)
    bundle_conditions: list[str] = Field(default_factory=list)
    bundle_training: dict[str, str | int | float | list[str]] = Field(default_factory=dict)
    label_basis: LabelBasis | None
    label_basis_detail: dict[str, str | int | float] = Field(default_factory=dict)
    candidate_count: int
    scored_count: int
    withheld_count: int
    withheld_by_reason: dict[str, int] = Field(default_factory=dict)
    unmapped_residues: list[str] = Field(default_factory=list)
    pose_agreement: PoseAgreement = Field(default_factory=PoseAgreement)
    input_sha256: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class CaseResult(_Model):
    """The full stored result of one run (``result.json``)."""

    header: ResultHeader
    scored: list[ScoredContact]
    withheld: list[WithheldContact]


class ReportSummary(_Model):
    """What ``get_report`` returns: the header plus the top of each list."""

    header: ResultHeader
    scored: list[ScoredContact]
    scored_truncated: bool
    withheld: list[WithheldContact]
    withheld_truncated: bool
    files: dict[str, str] = Field(default_factory=dict)
    report_path: str | None = None
    interpretation: list[str] = Field(
        default_factory=list, description="What the numbers mean and do not mean."
    )
    errors: list[ErrorItem] = Field(default_factory=list)
