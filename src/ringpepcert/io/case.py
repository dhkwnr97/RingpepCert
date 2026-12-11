"""Load one case: check the files a manifest names, hash them, read the five poses.

``load_case`` refuses what cannot be analysed. ``input_notes`` and ``summaries_usable``
describe input that can be analysed but does not mean what five ranked poses usually mean.
"""

from __future__ import annotations

import math
from pathlib import Path

from ..contracts import CaseManifest, ChainInfo, Roles
from ..errors import RingpepCertError
from ..names import N_POSES
from ..types import LoadedCase
from .hashing import sha256_file
from .manifest import load_roles, normalize_reference, resolve_reference
from .poses import read_pose, read_ranking_score

PREVIEW_RESIDUES = 8


def _existing(base_dir: Path, ref: str, *, field: str, what: str) -> Path:
    """Resolve a manifest reference and require it to be a file."""
    path = resolve_reference(base_dir, ref, field=field)
    if not path.is_file():
        raise RingpepCertError(
            "path_not_found",
            f"the {what} {ref!r} named by the case does not exist in {base_dir}",
            hint=f"Put {path.name} back into the case folder, or correct its name in case.json.",
            path=str(path),
        )
    return path


def load_case(
    manifest: CaseManifest, base_dir: Path, *, roles_override: Roles | None = None
) -> LoadedCase:
    """Check, hash and read the files of one case.

    Steps, in this order so that the cheapest check fails first:

    1. exactly five poses are listed, else ``pose_count``;
    2. every reference stays inside ``base_dir`` (``manifest_invalid``) and no pose is
       listed twice;
    3. poses, summaries, a referenced roles file and ``full_data_sample_0`` exist
       (``path_not_found``); ``config`` is only checked lexically, nothing reads it;
    4. ``input_sha256``: normalised relative posix path -> SHA-256 for the poses, the
       summaries and a referenced roles file. ``full_data_sample_0`` is neither hashed
       nor opened (it can be 186 MB). The roles file is hashed even when
       ``roles_override`` is given, so the map is the same at validation and at analysis;
    5. poses are read with ``sample`` = position in the list; with summaries listed, each
       pose gets the ``ranking_score`` of the summary at the same position;
    6. roles: ``roles_override``, else the roles the manifest declares, else ``None``.
    """
    base_dir = Path(base_dir)
    n_listed = len(manifest.poses)
    if n_listed != N_POSES:
        raise RingpepCertError(
            "pose_count",
            f"case {manifest.case_id!r} lists {n_listed} pose file(s); "
            f"exactly {N_POSES} are required",
            hint=(
                f"The tool needs the five poses of one prediction run and found {n_listed}. "
                "Put exactly those five mmCIF files (for Protenix: *_sample_0.cif ... "
                "*_sample_4.cif) in one folder."
            ),
            path=str(base_dir),
        )

    pose_keys = [
        normalize_reference(ref, field=f"poses[{i}]").as_posix()
        for i, ref in enumerate(manifest.poses)
    ]
    if len(set(pose_keys)) != len(pose_keys):
        repeated = sorted({key for key in pose_keys if pose_keys.count(key) > 1})
        raise RingpepCertError(
            "manifest_invalid",
            f"the same pose file is listed more than once: {', '.join(repeated)}",
            hint="List five different pose files, one per pose of the prediction run.",
            path=str(base_dir),
        )

    pose_paths = [
        _existing(base_dir, ref, field=f"poses[{i}]", what="pose file")
        for i, ref in enumerate(manifest.poses)
    ]
    summary_paths: list[Path] | None = None
    summary_keys: list[str] = []
    if manifest.summaries is not None:
        summary_keys = [
            normalize_reference(ref, field=f"summaries[{i}]").as_posix()
            for i, ref in enumerate(manifest.summaries)
        ]
        summary_paths = [
            _existing(base_dir, ref, field=f"summaries[{i}]", what="confidence summary")
            for i, ref in enumerate(manifest.summaries)
        ]
    roles_path: Path | None = None
    if isinstance(manifest.roles, str):
        roles_path = _existing(base_dir, manifest.roles, field="roles", what="roles file")
    if manifest.full_data_sample_0 is not None:
        _existing(
            base_dir, manifest.full_data_sample_0, field="full_data_sample_0", what="full_data file"
        )
    if manifest.config is not None:
        normalize_reference(manifest.config, field="config")

    input_sha256: dict[str, str] = {}
    for key, path in zip(pose_keys, pose_paths, strict=True):
        input_sha256[key] = sha256_file(path)
    for key, path in zip(summary_keys, summary_paths or [], strict=True):
        input_sha256[key] = sha256_file(path)
    if roles_path is not None and isinstance(manifest.roles, str):
        input_sha256[normalize_reference(manifest.roles, field="roles").as_posix()] = sha256_file(
            roles_path
        )

    poses = [read_pose(path, sample) for sample, path in enumerate(pose_paths)]
    if summary_paths is not None:
        for pose, path in zip(poses, summary_paths, strict=True):
            pose.ranking_score = read_ranking_score(path)

    roles = roles_override if roles_override is not None else load_roles(manifest, base_dir)
    return LoadedCase(
        manifest=manifest,
        base_dir=base_dir,
        pose_paths=pose_paths,
        summary_paths=summary_paths,
        poses=poses,
        roles=roles,
        input_sha256=input_sha256,
    )


def summaries_usable(case: LoadedCase) -> bool:
    """True when the poses can be ranked: summaries are listed and every pose has a finite score.

    This, and not "the manifest lists summaries", is what a model bundle that requires
    summaries needs. The top-ranked pose is defined only when all five scores exist (one
    missing score could belong to the best pose), so a single summary without a finite
    ``ranking_score`` makes the ranking unusable for the whole case.
    """
    if case.summary_paths is None or not case.poses:
        return False
    return all(
        pose.ranking_score is not None and math.isfinite(pose.ranking_score) for pose in case.poses
    )


def input_notes(case: LoadedCase) -> list[str]:
    """Warnings about input files that do not stop a run but change what its numbers mean.

    Two conditions are reported, each as one sentence group for the user:

    * Pose files with identical content (same SHA-256, taken from ``case.input_sha256``).
      The pose count k of a pair is the number of poses, out of five, in which the pair is
      within the cutoff, and it is read as agreement between five separate samples of the
      engine. A file that occurs m times is one sample entered m times: its m entries agree
      with each other by construction, so k and the spread between poses overstate the
      agreement (with five identical files every pair has k = 0 or k = 5 and a spread of
      zero). One note per group of identical files, in the order of the pose list.
      Limit: only byte-identical files are found. The same coordinates written with
      another data block name or other white space are not.
    * Summaries without a usable ``ranking_score`` (see ``summaries_usable``). The poses
      then cannot be ranked and the distance in the top-ranked pose is empty for all pairs.

    The run is not refused for either: the distances and counts are still what the files
    say. An empty list means neither condition holds.
    """
    notes: list[str] = []
    names_by_digest: dict[str, list[str]] = {}
    for i, ref in enumerate(case.manifest.poses):
        key = normalize_reference(ref, field=f"poses[{i}]").as_posix()
        digest = case.input_sha256.get(key)
        if digest is not None:
            names_by_digest.setdefault(digest, []).append(key)
    for names in names_by_digest.values():
        if len(names) > 1:
            notes.append(
                f"Pose files with identical content: {', '.join(names)}. Identical files are "
                f"one pose counted {len(names)} times, so the pose counts (k of "
                f"{len(case.manifest.poses)}) and the spread between poses overstate how far "
                "separate poses agree."
            )
    if case.summary_paths is not None and not summaries_usable(case):
        unusable = [
            path.name
            for pose, path in zip(case.poses, case.summary_paths, strict=False)
            if pose.ranking_score is None or not math.isfinite(pose.ranking_score)
        ]
        notes.append(
            f"No usable ranking_score (a finite number) in: {', '.join(unusable)}. The poses "
            "cannot be ranked, so the distance in the top-ranked pose (rank1_distance_A) is "
            "empty for every pair."
        )
    return notes


def sequence_preview(components: list[str], *, limit: int = PREVIEW_RESIDUES) -> str:
    """First ``limit`` component ids joined by ``-``, then ``...(+N)`` for the N left out.

    Three-letter (CCD) ids are shown as they are. One-letter codes would turn every
    non-standard residue into X, and those residues are what a user needs to see to
    recognise the peptide.
    """
    shown = "-".join(components[:limit])
    rest = len(components) - limit
    return f"{shown}...(+{rest})" if rest > 0 else shown


def chain_table(case: LoadedCase) -> list[ChainInfo]:
    """One row per chain of the first pose, in file order. Roles are set by the caller."""
    pose = case.poses[0]
    components: dict[str, list[str]] = {}
    for key in pose.residues:
        components.setdefault(key.chain, []).append(key.comp)
    heavy: dict[str, int] = dict.fromkeys(components, 0)
    for index in pose.res_index.tolist():
        heavy[pose.residues[index].chain] += 1
    return [
        ChainInfo(
            chain_id=chain_id,
            kind="polymer" if pose.chain_kinds.get(chain_id) == "polymer" else "non_polymer",
            n_residues=len(comps),
            n_heavy_atoms=heavy[chain_id],
            sequence_preview=sequence_preview(comps),
            role="unassigned",
        )
        for chain_id, comps in components.items()
    ]
