"""Internal data carriers passed between io, geometry, predict and report.

These are plain dataclasses holding numpy arrays. They never leave the process; what
leaves is defined in ``contracts.py``. Distances are in angstrom throughout.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .contracts import AtomRef, CaseManifest, Roles
from .names import FEATURE_COLUMNS, SCHEMA_PAIRS

__all__ = [
    "FEATURE_COLUMNS",
    "LoadedCase",
    "MappedCase",
    "PairTable",
    "PartialResidue",
    "Pose",
    "ResidueKey",
    "RoleAtoms",
]


@dataclass(frozen=True, order=True)
class ResidueKey:
    """Stable address of one monomer in a pose.

    ``chain`` is ``label_asym_id``. ``seq`` is ``label_seq_id`` for polymer residues and
    the author sequence number for non-polymer components (which have no label_seq_id).
    """

    chain: str
    seq: int
    ins: str
    comp: str

    @property
    def id(self) -> str:
        """Residue id used in every output file, e.g. ``B:7:MLE``."""
        return f"{self.chain}:{self.seq}{self.ins}:{self.comp}"


@dataclass
class Pose:
    """Heavy atoms of one predicted pose (hydrogens, deuterium and waters are dropped)."""

    sample: int
    path: Path
    residues: list[ResidueKey]  # file order, unique
    res_index: np.ndarray  # (n_atoms,) int32, index into ``residues``
    atom_names: list[str]  # (n_atoms,)
    elements: list[str]  # (n_atoms,) upper-case element symbols
    coords: np.ndarray  # (n_atoms, 3) float64
    chain_kinds: dict[str, str]  # label_asym_id -> "polymer" | "non_polymer"
    ranking_score: float | None = None
    # Covalent links the file declares in _struct_conn, in file order. Used only to propose
    # chain roles and ring closures; bonds are never guessed from distances.
    links: list[tuple[AtomRef, AtomRef]] = field(default_factory=list)

    @property
    def chain_ids(self) -> list[str]:
        seen: dict[str, None] = {}
        for r in self.residues:
            seen.setdefault(r.chain, None)
        return list(seen)


@dataclass
class LoadedCase:
    """A validated case: manifest, resolved files and the five poses."""

    manifest: CaseManifest
    base_dir: Path
    pose_paths: list[Path]
    summary_paths: list[Path] | None
    poses: list[Pose]
    roles: Roles | None
    input_sha256: dict[str, str]  # relative path -> sha256 of file content


@dataclass
class RoleAtoms:
    """Atoms of one role that exist identically (same residues, same heavy-atom names) in every pose."""

    residues: list[ResidueKey]
    res_index: np.ndarray  # (n_atoms,) int32, index into ``residues``
    atom_names: list[str]  # (n_atoms,)
    coords: np.ndarray  # (n_poses, n_atoms, 3) float64


@dataclass
class PartialResidue:
    """A declared-role residue that could not be mapped across all poses."""

    key: ResidueKey
    role: str  # "peptide" | "receptor" ("component" only inside mapping.py, never stored)
    reason: str  # REASON_MISSING_POSE_ATOMS | REASON_ATOM_SET_DIFFERS
    coords_per_pose: list[np.ndarray | None]  # heavy atoms where present, else None


@dataclass
class MappedCase:
    n_poses: int
    peptide: RoleAtoms
    receptor: RoleAtoms
    partial: list[PartialResidue]
    ranking_scores: list[float | None]
    # Highest ranking_score, ties -> lowest sample index; None if any pose has no finite score.
    rank1_pose: int | None
    # Every residue of the peptide chains in chain order, mapped or not. The covalent
    # residue graph is built on this list so that an unmapped residue keeps its place.
    peptide_order: list[ResidueKey] = field(default_factory=list)
    # Non-polymer chains (linker, staple) that a declared closure refers to but that are
    # not peptide rows. Used only for closure geometry; they never form candidate pairs.
    components: RoleAtoms | None = None
    # Every residue of those component chains, mapped in all poses or not, so that a
    # component which differs between poses stays a node of the covalent residue graph.
    component_order: list[ResidueKey] = field(default_factory=list)


@dataclass
class PairTable:
    """One row per candidate pair (any pose with min heavy-atom distance <= candidate radius)."""

    peptide_ids: list[str]
    receptor_ids: list[str]
    distances: np.ndarray  # (n_rows, n_poses) float64, NaN where a pose lacks the atoms
    k_label: np.ndarray  # (n_rows,) int, poses with distance <= c_star_A (NaN counts as not within)
    k8: np.ndarray  # (n_rows,) int, poses with distance <= candidate_radius_A
    features: dict[str, np.ndarray]  # name -> (n_rows,) float64, NaN = not available
    status: list[str]  # "ok" | "unmapped" | "unscorable"
    reason_codes: list[list[str]]
    c_star_A: float
    candidate_radius_A: float
    n_poses: int
    schema: str = SCHEMA_PAIRS
    extra: dict[str, object] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.peptide_ids)
