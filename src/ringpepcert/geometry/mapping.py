"""Line up the five poses residue by residue and atom by atom, without any reference structure.

The poses come from one engine run on one input, so the same monomer must appear in all
of them with the same heavy-atom names. A residue that does not is kept apart as
``PartialResidue``; pairs that involve it are reported as ``unmapped`` and never scored.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import numpy as np

from ..contracts import REASON_ATOM_SET_DIFFERS, REASON_MISSING_POSE_ATOMS, Roles
from ..types import MappedCase, PartialResidue, Pose, ResidueKey, RoleAtoms


def _atoms_by_residue(pose: Pose) -> dict[ResidueKey, np.ndarray]:
    """Residue key -> indices of its atoms in the pose arrays (file order)."""
    order = np.argsort(pose.res_index, kind="stable")
    sorted_res = pose.res_index[order]
    if sorted_res.size == 0:
        return {}
    starts = np.flatnonzero(np.r_[True, sorted_res[1:] != sorted_res[:-1]])
    ends = np.r_[starts[1:], sorted_res.size]
    return {
        pose.residues[int(sorted_res[s])]: order[s:e] for s, e in zip(starts, ends, strict=True)
    }


def _role_residue_order(poses: list[Pose], chains: list[str]) -> list[ResidueKey]:
    """Residues of the declared chains: declared chain order, then first-seen file order.

    This is the ROW order of ``RoleAtoms`` and of the output tables. "First seen" runs over
    ``poses[0]``, ``poses[1]``, ..., so a residue that the first pose lacks comes last in
    its chain. That is harmless for rows (such a residue is never a mapped row) but it is
    not a sequence order: anything that needs chain neighbours must use
    ``residues_in_chain_order`` instead.
    """
    wanted = set(chains)
    seen: dict[ResidueKey, None] = {}
    for pose in poses:
        for key in pose.residues:
            if key.chain in wanted:
                seen.setdefault(key, None)
    rank = {c: i for i, c in enumerate(chains)}
    first_seen = {k: i for i, k in enumerate(seen)}
    return sorted(seen, key=lambda k: (rank[k.chain], first_seen[k]))


def residues_in_chain_order(keys: Iterable[ResidueKey], chains: list[str]) -> list[ResidueKey]:
    """The distinct residues of ``keys`` in chain order: a pure function of the SET of keys.

    Order: position of the chain in ``chains`` (a chain that is not listed comes after the
    listed ones, by chain id), then ``(seq, ins, comp)`` inside the chain. The empty
    insertion code sorts first, so the order inside a chain is 5, 5A, 5B, 6.

    Why this exists. The backbone of a chain is defined as "consecutive residues in
    ``(seq, ins)`` order over the union of the residues of all poses" (the same rule
    ``io/roles.py`` uses for ``closures_from_links``). A set has no order, and the sort key
    is total on distinct keys, so the result cannot depend on the order in which the poses
    were passed or on which pose lacks a residue. ``comp`` is in the key only to make the
    order total when two poses disagree about the component at one address.
    """
    rank = {chain: i for i, chain in enumerate(chains)}
    return sorted(
        set(keys),
        key=lambda k: (rank.get(k.chain, len(chains)), k.chain, k.seq, k.ins, k.comp),
    )


def _map_role(
    poses: list[Pose], per_pose: list[dict[ResidueKey, np.ndarray]], chains: list[str], role: str
) -> tuple[RoleAtoms, list[PartialResidue]]:
    n_poses = len(poses)
    kept: list[ResidueKey] = []
    res_index: list[int] = []
    atom_names: list[str] = []
    coord_chunks: list[list[np.ndarray]] = [[] for _ in range(n_poses)]
    partial: list[PartialResidue] = []

    for key in _role_residue_order(poses, chains):
        idx = [lookup.get(key) for lookup in per_pose]
        present = [i is not None for i in idx]
        names = [
            [poses[p].atom_names[j] for j in idx[p]] if idx[p] is not None else None
            for p in range(n_poses)
        ]
        reason: str | None = None
        if not all(present):
            reason = REASON_MISSING_POSE_ATOMS
        else:
            ref = names[0]
            same_sets = all(len(set(n)) == len(n) and set(n) == set(ref) for n in names)
            if not same_sets:
                reason = REASON_ATOM_SET_DIFFERS
        if reason is not None:
            partial.append(
                PartialResidue(
                    key=key,
                    role=role,
                    reason=reason,
                    coords_per_pose=[
                        poses[p].coords[idx[p]] if idx[p] is not None else None
                        for p in range(n_poses)
                    ],
                )
            )
            continue
        ref = names[0]
        r = len(kept)
        kept.append(key)
        res_index.extend([r] * len(ref))
        atom_names.extend(ref)
        for p in range(n_poses):
            position = {name: j for name, j in zip(names[p], idx[p], strict=True)}
            coord_chunks[p].append(poses[p].coords[[position[name] for name in ref]])

    n_atoms = len(atom_names)
    coords = np.zeros((n_poses, n_atoms, 3), dtype=np.float64)
    for p in range(n_poses):
        if coord_chunks[p]:
            coords[p] = np.concatenate(coord_chunks[p], axis=0)
    role_atoms = RoleAtoms(
        residues=kept,
        res_index=np.asarray(res_index, dtype=np.int32),
        atom_names=atom_names,
        coords=coords,
    )
    return role_atoms, partial


def rank1_pose_index(scores: list[float | None], samples: list[int] | None = None) -> int | None:
    """List position of the top-ranked pose, or ``None`` when the poses cannot be ranked.

    The top-ranked pose has the highest ranking score. Ties go to the lowest sample
    index (``samples[i]`` is the sample index of the pose at list position ``i``), so
    the answer does not depend on the order in which the poses are passed. Without
    ``samples`` the list position stands in for the sample index. A missing or
    non-finite score in any pose means there is no ranking: a maximum over a partly
    known set would name a "top" pose that the engine did not rank first.
    """
    if not scores:
        return None
    if any(s is None or not math.isfinite(s) for s in scores):
        return None
    best = max(s for s in scores if s is not None)
    tied = [i for i, s in enumerate(scores) if s == best]
    if samples is None:
        return tied[0]
    return min(tied, key=lambda i: (samples[i], i))


def component_chains(roles: Roles) -> list[str]:
    """Chains named by a declared closure that have neither role (linker or staple chains), first-seen order."""
    assigned = {*roles.peptide_chains, *roles.receptor_chains}
    seen: dict[str, None] = {}
    for closure in roles.closures:
        for ref in (closure.atom_a, closure.atom_b):
            if ref.chain not in assigned:
                seen.setdefault(ref.chain, None)
    return list(seen)


def unmapped_components(mapped: MappedCase) -> list[ResidueKey]:
    """Component residues (linker, staple) that are not identical in every pose, in chain order.

    Closures through such a residue keep their graph distance and lose their length (see
    ``geometry/closure.py``). The list is empty in the normal case; a caller can use it
    to tell the user why ``closure_len_*`` is empty.
    """
    kept = set(mapped.components.residues) if mapped.components is not None else set()
    return [key for key in mapped.component_order if key not in kept]


def build_mapped_case(poses: list[Pose], roles: Roles) -> MappedCase:
    """Map the declared chains across the poses (see the module docstring).

    ``peptide_order`` and ``component_order`` list every residue of the peptide chains
    and of the component chains that occurs in at least one pose, mapped or not, in
    ``residues_in_chain_order``. They are the nodes of the covalent residue graph and do
    not depend on the order of ``poses``. The rows of ``peptide`` / ``receptor`` /
    ``components`` keep the first-seen file order of ``_role_residue_order``.
    """
    per_pose = [_atoms_by_residue(pose) for pose in poses]
    peptide, partial_pep = _map_role(poses, per_pose, roles.peptide_chains, "peptide")
    receptor, partial_rec = _map_role(poses, per_pose, roles.receptor_chains, "receptor")
    # A component residue that is not identical in every pose has no atoms in ``components``,
    # so the closures through it have no measurable length. It stays in ``component_order``
    # and therefore stays a node of the residue graph: the bond is declared whether or not
    # the atoms line up, so the graph distance is still known. It is not listed in
    # ``partial`` because it never forms a candidate pair; ``unmapped_components`` names it.
    chains = component_chains(roles)
    components = _map_role(poses, per_pose, chains, "component")[0] if chains else None
    scores = [pose.ranking_score for pose in poses]
    return MappedCase(
        n_poses=len(poses),
        peptide=peptide,
        receptor=receptor,
        partial=[*partial_pep, *partial_rec],
        ranking_scores=scores,
        rank1_pose=rank1_pose_index(scores, [pose.sample for pose in poses]),
        peptide_order=residues_in_chain_order(
            _role_residue_order(poses, roles.peptide_chains), roles.peptide_chains
        ),
        components=components,
        component_order=residues_in_chain_order(_role_residue_order(poses, chains), chains),
    )
