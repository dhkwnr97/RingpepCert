"""English report templates. Substituted values are never parsed as templates."""

from __future__ import annotations

from ..settings import DEFAULT_LANG, SUPPORTED_LANGS

_EN: dict[str, str] = {
    # ------------------------------------------------------------------ labels of coded values
    "kind_synthetic_fixture": "synthetic example (synthetic_fixture)",
    "kind_baseline_b2_dev": "B2 baseline bundle, calibrated on DEV data (baseline_b2_dev)",
    "kind_provisional_dev": "provisional DEV bundle (provisional_dev)",
    "kind_frozen_release": "frozen release bundle (frozen_release)",
    "label_basis_not_applicable": "not applicable (not_applicable)",
    "label_basis_provisional": "provisional",
    "label_basis_confirmed": "confirmed",
    "label_basis_indeterminate": "indeterminate",
    "status_unmapped": "unmapped",
    "status_unscorable": "unscorable",
    "status_withheld_by_policy": "withheld by policy (withheld_by_policy)",
    "roles_source_declared": "declared in the input files (declared)",
    "roles_source_arguments": "given as call arguments (arguments)",
    "roles_source_inferred": "inferred from the pose files (inferred)",
    "value_missing": "not recorded",
    # ------------------------------------------------------------------ reason codes and flags
    "reason_missing_pose_atoms": "The residue is absent in at least one pose.",
    "reason_atom_set_differs": "The heavy-atom names of the residue differ between poses.",
    "reason_no_compatible_bundle": "No model bundle covers this input, so no probability was computed.",
    "reason_missing_feature": "A feature that the bundle needs has no value.",
    "reason_policy_min_poses": (
        "The distance can be measured in fewer poses than the bundle policy requires."
    ),
    "reason_out_of_calibration_range": (
        "The raw score lies outside the calibration range. On a scored pair it marks that the score was "
        "clipped to the end of the range before the probability was computed; on a withheld pair it is "
        "the reason the bundle policy withheld it."
    ),
    "reason_roles_inferred": (
        "The chain roles were not given by the user; they were inferred from the covalent links and "
        "chain lengths in the pose files."
    ),
    "reason_item": "{code} x {count}: {text}",
    "reason_item_unknown": "{code} x {count}",
    # ------------------------------------------------------------------ chat interpretation
    "interp_p_contact": (
        "p_contact is the probability that a candidate pair is observed as a contact in the experimental "
        "structure. A candidate pair is a peptide residue and a receptor residue whose minimum heavy-atom "
        "distance is {radius} Å or less in at least one of the {n_poses} poses; a contact means that this "
        "distance is {c_star} Å or less in the experimental structure. k_label is the number of poses "
        "that predict the contact by the same criterion."
    ),
    "interp_not_affinity": (
        "p_contact is not a binding affinity and not a quality score of an individual pose."
    ),
    "interp_synthetic": (
        "This run used the synthetic example bundle (synthetic fixture). The probabilities illustrate how "
        "the tool works and carry no performance evidence."
    ),
    "interp_bundle": "The model bundle id is {bundle_id}. The bundle kind is {kind}.",
    "interp_notice": "The notice written in the bundle reads: {notice}",
    "interp_scope": (
        "The prediction engine recorded for this run is {engine} and the condition is {condition}. The "
        "calibration scope is set by the bundle; for an input whose engine or condition differs from that "
        "scope the probabilities cannot be taken as calibrated."
    ),
    "interp_scope_evidence": (
        "The prediction engine recorded for this run is {engine} and the condition is {condition}."
    ),
    "interp_condition_unknown": (
        "The input does not record a condition (unknown), so it cannot be checked against the condition "
        "the bundle was calibrated for."
    ),
    "interp_label_basis": "The label basis recorded in the bundle is {label_basis}.",
    "interp_label_basis_detail": "The recorded details of the label basis are: {detail}",
    "interp_label_provisional": (
        "The label basis is provisional; state this whenever the result is passed on."
    ),
    "interp_evidence_only": (
        "This is an evidence-only run. No model bundle covers this input, so no probability (p_contact) "
        "was computed."
    ),
    "interp_support_counts": (
        "Only pose-support counts and distances are given. k_label is the number of poses, out of "
        "{n_poses}, in which the minimum heavy-atom distance between the two residues is {c_star} Å or "
        "less; k8 is the number in which it is {radius} Å or less. A pose-support count is not a "
        "probability."
    ),
    "interp_roles_inferred": (
        "The chain roles were not given by the user; they were inferred from the covalent links and chain "
        "lengths in the pose files. Peptide chains: {peptide}. Receptor chains: {receptor}. If this is "
        "wrong, run again with the chains stated."
    ),
    "interp_counts_empty": (
        "No peptide-receptor residue pair has a minimum heavy-atom distance of {radius} Å or less in any "
        "pose, so there are 0 candidate pairs."
    ),
    "interp_counts_all_scored": "A probability was computed for all {candidate} candidate pairs.",
    "interp_counts_split": (
        "Of {candidate} candidate pairs, {scored} received a probability and {withheld} were withheld."
    ),
    "interp_counts_evidence": (
        "All {candidate} candidate pairs are in the withheld list, without a probability."
    ),
    "interp_withheld_meaning": (
        "A withheld pair has no probability. Withholding is not a finding of no contact, so such a pair "
        "can be called neither a contact nor a non-contact."
    ),
    "interp_withheld_reasons": (
        "Counts by withholding reason code (one pair can carry more than one code): {reasons}"
    ),
    "interp_unmapped": (
        "{n} residue(s) could not be mapped because they do not have the same atoms in every pose. "
        "Candidate pairs that involve them were withheld."
    ),
    "interp_pose_agreement": (
        "The pose agreement is {value}. It is the median pairwise Jaccard index of the per-pose contact "
        "sets (at {c_star} Å), computed over {n_pairs} pose pairs. It is an exploratory indicator, not a "
        "registered metric; no probability is changed and no pair is withheld because of it."
    ),
    "interp_candidates_limit": (
        "Residue pairs outside the candidate set were not scored. The result is computed without an "
        "experimental structure, so the share of true contacts that was found (recall) is unknown."
    ),
    # ------------------------------------------------------------------ HTML: banner
    "title": "RingpepCert contact probability report",
    "banner_synthetic_title": "Synthetic example result. It carries no performance evidence.",
    "banner_synthetic_body": (
        "This run used the synthetic example bundle. The probabilities in the tables illustrate how the "
        "tool works and cannot be used as a validated result."
    ),
    "banner_evidence_title": "Evidence-only run. There are no probabilities.",
    "banner_evidence_body": (
        "No model bundle covers this input, so no probability was computed. Only pose-support counts and "
        "distances are given for each candidate pair."
    ),
    "banner_bundle_title": "Result computed with a model bundle.",
    "banner_bundle_line": "Bundle id: {bundle_id} / bundle kind: {kind} / label basis: {label_basis}",
    "banner_notice": "Bundle notice: {notice}",
    # ------------------------------------------------------------------ HTML: sections and tables
    "section_case": "Case",
    "section_warnings": "Warnings",
    "section_scored": "Scored contacts",
    "section_withheld": "Withheld contacts",
    "section_legend": "Reason codes and flags",
    "section_howto": "How to read",
    "section_limits": "Limits",
    "section_hashes": "Input and bundle hashes",
    "row_case_id": "Case id",
    "row_supported_engines": "Supported engines",
    "row_supported_conditions": "Supported conditions",
    "row_training": "Development data and cross-validation",
    "row_engine": "Prediction engine",
    "row_condition": "Condition",
    "row_poses": "Poses",
    "row_peptide_chains": "Peptide chains",
    "row_receptor_chains": "Receptor chains",
    "row_roles_source": "How the roles were decided",
    "row_c_star": "Contact cutoff c*",
    "row_radius": "Candidate radius",
    "row_counts": "Candidate pairs",
    "row_unmapped": "Residues not mapped",
    "row_pose_agreement": "Pose agreement (exploratory)",
    "row_tool_version": "Tool version",
    "row_run_id": "Run id",
    "row_created": "Created",
    "value_poses": "{n}",
    "value_angstrom": "{value} Å",
    "value_counts": "{candidate} candidates, {scored} scored, {withheld} withheld",
    "value_unmapped": "{n}: {ids}",
    "value_unmapped_more": "{n}: {ids} and {more} more",
    "value_agreement": "{value} (median Jaccard index over {n_pairs} pose pairs)",
    "value_agreement_none": "not computed ({note})",
    "col_rank": "No.",
    "col_peptide": "Peptide residue",
    "col_receptor": "Receptor residue",
    "col_p": "p_contact",
    "col_k_label": "k_label",
    "col_k8": "k8",
    "col_min": "Min distance (Å)",
    "col_median": "Median distance (Å)",
    "col_rank1": "Top-ranked pose distance (Å)",
    "col_flags": "Flags",
    "col_status": "Status",
    "col_reasons": "Reason codes",
    "col_code": "Code",
    "col_meaning": "Meaning",
    "col_file": "File",
    "col_sha256": "SHA-256",
    "value_k_of_n": "{k}/{n}",
    "none_scored": "There are no scored contacts.",
    "none_withheld": "There are no withheld contacts.",
    "scored_order": "Ordered by p_contact, largest first; ties by larger k_label, then by shorter median distance.",
    "withheld_order": "Ordered by status, then larger k_label, then shorter median distance. Pairs in this table have no probability.",
    "capped_note": "Showing the first {shown} of {total} rows. The full list is in {file}.",
    "withheld_reason_counts": "Counts by reason code (one pair can carry more than one code): {reasons}",
    "legend_none": "This result has no reason codes or flags.",
    # ------------------------------------------------------------------ HTML: how to read
    "howto_rows": (
        "Each row is one peptide residue paired with one receptor residue. A residue id has the form "
        "'chain:number:residue name'."
    ),
    "howto_p": (
        "p_contact is the probability that the pair is observed in the experimental structure with a "
        "minimum heavy-atom distance of {c_star} Å or less. For an input with the same engine and "
        "condition as the calibration data it means: among pairs that receive the same value p, the share "
        "observed as a contact in the experimental structure is close to p. It does not express the "
        "strength or the importance of an individual contact."
    ),
    "howto_p_synthetic": (
        "The p_contact values in this report come from the synthetic example bundle, so the reading "
        "above cannot be applied to a real decision."
    ),
    "howto_p_evidence": (
        "This run has no p_contact. Only the pose-support counts and distances below can be read."
    ),
    "howto_k": (
        "k_label is the number of poses, out of {n_poses}, in which the pair's minimum heavy-atom "
        "distance is {c_star} Å or less; k8 is the number in which it is {radius} Å or less. A distance "
        "equal to the cutoff counts as within; a pose in which the distance cannot be measured is not "
        "counted."
    ),
    "howto_distances": (
        "Min distance and median distance are the minimum and the median, over the {n_poses} poses, of "
        "the pair's minimum heavy-atom distance. The top-ranked pose distance is the value in the pose "
        "with the highest ranking score; it is empty when no ranking scores were given."
    ),
    "howto_rounding": (
        "Distances are shown rounded to three decimals. k_label and k8 are counted on the unrounded "
        "distances, so they can differ from what the shown distance suggests at the cutoff."
    ),
    "howto_withheld": (
        "Pairs in the withheld table have no probability. Status and reason codes say why none was "
        "given; withholding is not a finding of no contact. For a pair whose distance cannot be "
        "measured in some poses, the median distance is taken over the poses where it can."
    ),
    "howto_files": (
        "The full lists are in contacts_scored.csv, contacts_withheld.csv, pair_features.csv and "
        "result.json in the same folder."
    ),
    # ------------------------------------------------------------------ HTML: limits
    "limit_affinity": (
        "p_contact does not express binding affinity, binding free energy, the presence of a hydrogen "
        "bond, or efficacy."
    ),
    "limit_pose": (
        "p_contact is not a quality score of an individual pose. It is computed for one residue pair "
        "from values collected over the {n_poses} poses."
    ),
    "limit_evidence": (
        "This run has no probabilities. k_label and k8 only show how far the poses agree on a pair; they "
        "are not the probability that the contact is observed in the experimental structure."
    ),
    "limit_candidates": (
        "Candidate pairs are limited to residue pairs whose minimum heavy-atom distance is {radius} Å or "
        "less in at least one of the {n_poses} poses. Pairs outside the candidate set were not scored, "
        "which is not a finding of no contact."
    ),
    "limit_recall": (
        "The result is computed without an experimental structure, so the share of true contacts that "
        "was found (recall) cannot be computed in this report."
    ),
    "limit_scope": (
        "The probabilities can be taken as calibrated only for inputs from the prediction engine and "
        "condition the model bundle was calibrated for. The calibration scope is set by the bundle; this "
        "report only copies what the bundle records."
    ),
    "limit_agreement": (
        "Pose agreement is an exploratory indicator, not a registered metric. When the poses point at "
        "different binding modes, per-pair probabilities say little about the case as a whole. No "
        "probability is changed and no pair is withheld because of it."
    ),
    "limit_atoms": "Distances use heavy atoms only. Hydrogens and water molecules are excluded.",
    # ------------------------------------------------------------------ HTML: bottom
    "hash_bundle": "Model bundle SHA-256",
    "hash_bundle_none": "No model bundle was used.",
    "hash_inputs": "Input file SHA-256",
    "hash_inputs_none": "No input file hashes are recorded.",
    "footer": "RingpepCert {tool_version} / run id {run_id}",
}

STRINGS: dict[str, dict[str, str]] = {"en": _EN}


def resolve_lang(lang: str | None) -> str:
    """Return a supported language code; anything else falls back to the default (English)."""
    code = (lang or "").strip().lower()
    return code if code in SUPPORTED_LANGS and code in STRINGS else DEFAULT_LANG


def tr(lang: str, key: str, **values: object) -> str:
    """Format the sentence ``key`` in ``lang``. A missing key is a programming error (KeyError)."""
    return STRINGS[resolve_lang(lang)][key].format(**values)


def coded_label(lang: str, prefix: str, value: str | None) -> str:
    """Readable label of a coded value (bundle kind, label basis, status, roles source).

    An unknown code is returned unchanged and a missing one as the "not recorded" text, so
    a newer contract value is still shown rather than hidden.
    """
    table = STRINGS[resolve_lang(lang)]
    if value is None:
        return table["value_missing"]
    return table.get(f"{prefix}_{value}", value)


def reason_text(code: str, lang: str) -> str:
    """One-line explanation of a reason code or flag; an unknown code is returned as-is."""
    return STRINGS[resolve_lang(lang)].get(f"reason_{code}", code)


def fmt_number(value: float, max_decimals: int, min_decimals: int = 0) -> str:
    """Fixed-point text with trailing zeros removed down to ``min_decimals`` places.

    This only changes how a stored number is written (``0.5`` not ``0.500000``); with
    ``max_decimals`` at least the precision the core stored, no digit is lost.
    """
    text = f"{float(value):.{max_decimals}f}"
    if "." not in text:
        return text
    whole, frac = text.split(".")
    frac = frac.rstrip("0")
    if len(frac) < min_decimals:
        frac = frac.ljust(min_decimals, "0")
    return f"{whole}.{frac}" if frac else whole


def fmt_angstrom(value: float) -> str:
    """A cutoff or radius in angstrom, e.g. ``4.5`` and ``8.0`` (no unit attached)."""
    return fmt_number(value, 3, 1)
