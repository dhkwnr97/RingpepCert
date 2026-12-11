"""Write the synthetic example inputs under ``examples/synthetic``.

Everything this script writes is made up: the coordinates come from the closed formulas
below, not from a prediction engine and not from an experimental structure. The files
exist so that the demo path and the tests have an input that can be redistributed and
whose pose-support counts are known by construction. They are not evidence of anything.

Two examples are written.

``cyc8_demo``
    ``case.json`` plus five poses of a head-to-tail cyclic 8-mer (chain H) above a
    30-residue receptor patch (chain A). Roles and the closure are declared in
    ``case.json``; the engine is ``synthetic-fixture``, which the synthetic model bundle
    accepts.

``protenix_layout_demo``
    Five poses in the Protenix output layout, without ``case.json``. It exercises
    auto-discovery, role inference from ``_struct_conn`` and the evidence-only run:
    a 10-residue peptide (chain H, one MLE residue) closed through a three-carbon linker
    (chain B) on two cysteine SG atoms, an NH2 cap (chain C) and a 40-residue receptor
    (chain A).

What the geometry is designed to show
-------------------------------------
For a peptide residue ``i`` and a receptor residue ``j`` the tool uses, in every pose
``p``, the distance ``d_p(i, j)`` = minimum Euclidean distance over all heavy-atom pairs
of the two residues, and the pose-support counts

    k_label(i, j) = #{p : d_p(i, j) <= c_star}       (c_star = 4.5 A)
    k8(i, j)      = #{p : d_p(i, j) <= 8.0 A}

A pair is a candidate when ``k8 >= 1``. The five poses differ by a small rigid motion of
the peptide relative to the receptor. The ring position and the motions were picked by a
grid scan so that over the candidate pairs ``k_label`` takes every value 0..5 at least
three times, at least five pairs have ``k8 == 1``, and no peptide atom comes closer than
3 A to a receptor atom. ``_check_design`` re-measures these properties on the text that
is written and refuses to write files that lost them.

After the peptide motion each whole pose is moved by its own rotation and translation,
because real Protenix poses do not share a frame. A rigid motion of a whole pose leaves
every ``d_p(i, j)`` unchanged, so the counts are a property of the design, while a tool
that compared coordinates across poses would give visibly different numbers.

Rounding and the cutoff margin
------------------------------
Coordinates are written with three decimals, so a written coordinate is off by at most
0.0005 A, an atom by at most ``sqrt(3) * 0.0005`` and a distance by at most
``2 * sqrt(3) * 0.0005 < 0.002`` A. The distances are measured on the written
coordinates, and every ``d_p(i, j)`` must stay at least ``MARGIN_A`` = 0.01 A away from
4.5 A and from 8.0 A. Two consequences: the unrounded design has the same counts, and a
reader that works in single precision (error near 1e-5 A at these coordinate sizes)
still gets the same counts. The examples say nothing about what a tool does at exact
equality with a cutoff; that needs its own unit test.

Determinism
-----------
No library random generator is used: a small SplitMix64 generator with a fixed seed
supplies the cosmetic variation (receptor heights, residue names), and vector arithmetic
is written out element by element. The only platform-dependent operations are
``math.sin`` and ``math.cos`` (last-bit differences), which can change a written digit
only if a coordinate falls within about 1e-13 A of a rounding boundary.

Usage::

    python scripts/make_synthetic_example.py            # write examples/synthetic
    python scripts/make_synthetic_example.py --check    # exit 1 if committed files differ
    python scripts/make_synthetic_example.py --report   # print the measured pose support
    python scripts/make_synthetic_example.py --prune    # write, and delete files of the two
                                                        # example folders that are not written

``--check`` also fails on a file inside ``cyc8_demo`` or ``protenix_layout_demo`` that the
generator does not write (run folders named ``ringpepcert_out`` excepted). Such a file is
not harmless: a pose set left from an earlier layout is a second case for auto-discovery.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ringpepcert.names import (
    C_STAR_A,
    CANDIDATE_RADIUS_A,
    DEFAULT_OUTPUT_DIRNAME,
    N_POSES,
    SCHEMA_CASE,
    SCHEMA_ROLES,
)

# The two cutoffs, the number of poses and the schema names are constants of the tool (the
# first three are fixed by the preregistration). They are imported, not repeated, so that
# the design check below can never verify the example against other values than the ones
# the tool applies.
RADIUS_A = CANDIDATE_RADIUS_A
SEED = 20261207
MARGIN_A = 0.01  # every pair distance stays this far from both cutoffs (see module docstring)
MIN_K_LABEL_PAIRS = 3  # candidate pairs required at each k_label value 0..5
MIN_SINGLE_POSE_PAIRS = 5  # candidate pairs required with k8 == 1
MIN_INTERFACE_DISTANCE_A = 3.0  # closest peptide-receptor heavy-atom distance allowed
MIN_ATOM_SEPARATION_A = 1.2  # closest distance allowed between any two atoms of a pose

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "examples" / "synthetic"

SYNTHETIC_ENGINE = "synthetic-fixture"
FIXTURE_NOTE = (
    "synthetic fixture written by scripts/make_synthetic_example.py; "
    "not a prediction, not a real structure"
)

CYC8_ID = "cyc8_demo"
# The job name is the file-name prefix, and auto-discovery takes that prefix as the case id.
# The data block of these files has to end in "_predicted_by_protenix" (that is the layout
# under test), so the engine is reported as protenix-v2; the case id is then the only place
# where the result header, report.html, result.json, summary.json and run.json can show
# that the input is a fixture. Keep the word SYNTHETIC in it.
PROTENIX_JOB = "SYNTHETIC_FIXTURE_seq_Protenix"
PROTENIX_FOLDER = "protenix_layout_demo"
PROTENIX_DIR = f"{PROTENIX_FOLDER}/{PROTENIX_JOB}/seed_101/predictions"
# Folders this script owns completely; see ``stale_files``.
EXAMPLE_FOLDERS = (CYC8_ID, PROTENIX_FOLDER)

# Idealised bond lengths (angstrom). They only make the models look like peptides in a
# viewer; the tool never derives bonds from distances.
BOND_CA_C = 1.52
BOND_C_N = 1.33
BOND_N_CA = 1.46
BOND_C_O = 1.23
BOND_C_C = 1.53
BOND_C_S = 1.82
CA_STEP = 3.8

Vec = np.ndarray
SideFn = Callable[[Vec, Vec], Vec]


# --------------------------------------------------------------------------- small helpers


class _SplitMix64:
    """Tiny deterministic generator (Steele, Lea and Flood, 2014); integer arithmetic only."""

    _MASK = (1 << 64) - 1

    def __init__(self, seed: int) -> None:
        self._state = seed & self._MASK

    def uniform(self, low: float, high: float) -> float:
        self._state = (self._state + 0x9E3779B97F4A7C15) & self._MASK
        z = self._state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & self._MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & self._MASK
        z ^= z >> 31
        return low + (high - low) * ((z >> 11) / float(1 << 53))


def _v(x: float, y: float, z: float) -> Vec:
    return np.array([x, y, z], dtype=np.float64)


_X = _v(1.0, 0.0, 0.0)
_Y = _v(0.0, 1.0, 0.0)
_Z = _v(0.0, 0.0, 1.0)


def _dot(a: Vec, b: Vec) -> float:
    return float(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def _norm(a: Vec) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Vec) -> Vec:
    return a / _norm(a)


def _cross(a: Vec, b: Vec) -> Vec:
    return _v(a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _orthogonal_unit(v: Vec, axis: Vec) -> Vec:
    """Unit vector along the part of ``v`` that is orthogonal to the unit vector ``axis``."""
    return _unit(v - _dot(v, axis) * axis)


def _apply(rot: Sequence[Sequence[float]], coords: np.ndarray) -> np.ndarray:
    """Rotate ``(n, 3)`` coordinates; written per element so the operation order is fixed."""
    x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
    return np.stack(
        [
            rot[0][0] * x + rot[0][1] * y + rot[0][2] * z,
            rot[1][0] * x + rot[1][1] * y + rot[1][2] * z,
            rot[2][0] * x + rot[2][1] * y + rot[2][2] * z,
        ],
        axis=1,
    )


def _rotation_from_quaternion(w: float, x: float, y: float, z: float) -> list[list[float]]:
    """Rotation matrix of the (not necessarily unit) quaternion ``w + xi + yj + zk``."""
    s = w * w + x * x + y * y + z * z
    return [
        [(w * w + x * x - y * y - z * z) / s, 2 * (x * y - w * z) / s, 2 * (x * z + w * y) / s],
        [2 * (x * y + w * z) / s, (w * w - x * x + y * y - z * z) / s, 2 * (y * z - w * x) / s],
        [2 * (x * z - w * y) / s, 2 * (y * z + w * x) / s, (w * w - x * x - y * y + z * z) / s],
    ]


def _rotation_from_degrees(rx: float, ry: float, rz: float) -> list[list[float]]:
    """Rotation by the vector ``(rx, ry, rz)`` in degrees (axis = direction, angle = length)."""
    angle = math.radians(math.sqrt(rx * rx + ry * ry + rz * rz))
    if angle == 0.0:
        return _rotation_from_quaternion(1.0, 0.0, 0.0, 0.0)
    axis = _unit(_v(rx, ry, rz))
    s = math.sin(angle / 2.0)
    return _rotation_from_quaternion(math.cos(angle / 2.0), s * axis[0], s * axis[1], s * axis[2])


# --------------------------------------------------------------------------- model building


@dataclass(frozen=True)
class _Atom:
    group: str  # "ATOM" | "HETATM"
    name: str
    comp: str
    chain: str
    entity: int
    seq: int

    @property
    def element(self) -> str:
        return self.name[0]  # every atom name used here starts with its one-letter element


@dataclass
class _Chain:
    chain: str
    entity: int
    polymer: bool
    residues: list[tuple[str, dict[str, Vec]]]  # (component id, atom name -> position)


@dataclass(frozen=True)
class _Bond:
    """One ``_struct_conn`` row: ``(chain, comp, seq, atom)`` twice."""

    a: tuple[str, str, int, str]
    b: tuple[str, str, int, str]


@dataclass
class _Model:
    job: str
    chains: list[_Chain]
    bonds: list[_Bond]
    moving_chains: tuple[str, ...]  # chains that move with the peptide between poses
    peptide_chains: tuple[str, ...]
    receptor_chains: tuple[str, ...]


def _link(ca_a: Vec, ca_b: Vec, side: Vec) -> tuple[Vec, Vec]:
    """Place ``C`` of residue a and ``N`` of residue b between two consecutive CA atoms.

    In the plane spanned by the chord direction ``e1`` and the side vector ``e2``::

        C = CA_a + 1.52 (cos(al) e1 + sin(al) e2)
        N = CA_b - 1.46 (cos(be) e1 + sin(be) e2),   be = 0.8 al

    ``al`` is found by bisection so that ``|C - N| = 1.33``. ``|C - N|`` grows with ``al``
    (from ``L - 2.98`` at 0), so the root is unique for a chord length ``L`` below 4.31.
    """
    chord = ca_b - ca_a
    length = _norm(chord)
    e1 = chord / length
    e2 = _orthogonal_unit(side, e1)

    def gap(alpha: float) -> float:
        beta = 0.8 * alpha
        along = length - BOND_CA_C * math.cos(alpha) - BOND_N_CA * math.cos(beta)
        across = BOND_CA_C * math.sin(alpha) + BOND_N_CA * math.sin(beta)
        return math.hypot(along, across)

    low, high = 0.0, math.radians(75.0)
    if not gap(low) < BOND_C_N < gap(high):
        raise ValueError(f"cannot join CA atoms {length:.3f} A apart with a peptide bond")
    for _ in range(60):
        mid = 0.5 * (low + high)
        if gap(mid) < BOND_C_N:
            low = mid
        else:
            high = mid
    alpha = 0.5 * (low + high)
    beta = 0.8 * alpha
    c_atom = ca_a + BOND_CA_C * (math.cos(alpha) * e1 + math.sin(alpha) * e2)
    n_atom = ca_b - BOND_N_CA * (math.cos(beta) * e1 + math.sin(beta) * e2)
    return c_atom, n_atom


def _backbone(
    cas: list[Vec], side_fn: SideFn, ca_before: Vec, ca_after: Vec
) -> tuple[list[dict[str, Vec]], Vec]:
    """``N, CA, C, O`` for a run of residues, plus the N that would follow the last one.

    ``ca_before`` / ``ca_after`` are the neighbouring CA positions: the real neighbours
    for a ring, virtual ones for a free end. The carbonyl O sits opposite the bisector of
    the two other bonds of C.
    """
    points = [ca_before, *cas, ca_after]
    links = [_link(a, b, side_fn(a, b)) for a, b in zip(points[:-1], points[1:], strict=True)]
    residues: list[dict[str, Vec]] = []
    for i, ca in enumerate(cas):
        n_atom = links[i][1]
        c_atom, n_next = links[i + 1]
        o_atom = c_atom + BOND_C_O * _unit(_unit(c_atom - ca) + _unit(c_atom - n_next))
        residues.append({"N": n_atom, "CA": ca, "C": c_atom, "O": o_atom})
    return residues, links[-1][1]


def _beta_direction(backbone: dict[str, Vec], outward: Vec) -> Vec:
    """Unit direction CA -> CB: away from N and C, biased towards ``outward``."""
    ca = backbone["CA"]
    away = -(_unit(backbone["N"] - ca) + _unit(backbone["C"] - ca))
    return _unit(away + outward)


def _residue(comp: str, backbone: dict[str, Vec], outward: Vec) -> tuple[str, dict[str, Vec]]:
    """All heavy atoms of GLY (4) or ALA (5) in the order N, CA, C, O, CB."""
    atoms = dict(backbone)
    if comp != "GLY":
        atoms["CB"] = backbone["CA"] + BOND_C_C * _beta_direction(backbone, outward)
    return comp, atoms


def _cysteine(backbone: dict[str, Vec], towards: Vec, up: Vec) -> tuple[str, dict[str, Vec]]:
    """CYS with the side chain reaching ``towards`` (unit), lifted along ``up`` (unit)."""
    atoms = dict(backbone)
    atoms["CB"] = backbone["CA"] + BOND_C_C * _unit(0.35 * towards + 0.94 * up)
    atoms["SG"] = atoms["CB"] + 1.81 * _unit(0.95 * towards + 0.30 * up)
    return "CYS", atoms


def _n_methyl_leucine(
    backbone: dict[str, Vec], c_before: Vec, outward: Vec, radial: Vec
) -> tuple[str, dict[str, Vec]]:
    """MLE in the atom order Protenix writes (dictionary order, not N-CA-C-O)."""
    n_atom, ca = backbone["N"], backbone["CA"]
    d0 = _beta_direction(backbone, outward)
    q = _orthogonal_unit(radial + 0.5 * _Z, d0)
    r = _cross(d0, q)
    cn = n_atom + BOND_N_CA * _unit(-(_unit(ca - n_atom) + _unit(c_before - n_atom)))
    cb = ca + BOND_C_C * d0
    cg = cb + BOND_C_C * _unit(0.50 * d0 + 0.87 * q)
    cd1 = cg + BOND_C_C * _unit(0.87 * d0 - 0.50 * q)
    cd2 = cg + BOND_C_C * _unit(-0.20 * d0 + 0.50 * q + 0.84 * r)
    atoms = {"N": n_atom, "CN": cn, "CA": ca, "CB": cb, "CG": cg, "CD1": cd1, "CD2": cd2}
    atoms["C"] = backbone["C"]
    atoms["O"] = backbone["O"]
    return "MLE", atoms


def _receptor_side(ca_a: Vec, ca_b: Vec) -> Vec:
    """Side vector of a receptor chord: +y along a row, away from the turn at a turn.

    With this choice every carbonyl O of a row points at the next row and the atoms of
    a turn do not run into each other.
    """
    if abs(float(ca_b[1] - ca_a[1])) < 1.0:
        return _Y
    return _X if float(ca_a[0] + ca_b[0]) > 0.0 else -_X


def _receptor(n_rows: int, n_cols: int, bowl: float, bump: float, rng: _SplitMix64) -> _Chain:
    """A serpentine strand on the shallow bowl ``z = bowl * (x^2 + y^2)`` with small bumps.

    Rows run along x, 4.8 A apart; a turn residue joins consecutive rows and one extra
    residue continues the last row, so the chain has ``n_rows * (n_cols + 1)`` residues.
    Side chains (CB) point up, towards the peptide.
    """
    row_step, turn_out = 4.8, 2.9
    flat: list[tuple[float, float]] = []
    for row in range(n_rows):
        y = (row - (n_rows - 1) / 2.0) * row_step
        xs = [(col - (n_cols - 1) / 2.0) * CA_STEP for col in range(n_cols)]
        if row % 2 == 1:
            xs.reverse()
        flat.extend((x, y) for x in xs)
        direction = 1.0 if xs[-1] > xs[0] else -1.0
        if row < n_rows - 1:
            flat.append((xs[-1] + direction * turn_out, y + row_step / 2.0))
        else:
            flat.append((xs[-1] + direction * CA_STEP, y))
    cas = [_v(x, y, bowl * (x * x + y * y) + rng.uniform(-bump, bump)) for x, y in flat]

    before = cas[0] - (cas[1] - cas[0])
    after = cas[-1] + (cas[-1] - cas[-2])
    backbone, n_after = _backbone(cas, _receptor_side, before, after)
    residues = []
    for atoms in backbone:
        comp = "GLY" if rng.uniform(0.0, 1.0) < 0.25 else "ALA"
        residues.append(_residue(comp, atoms, _Z))
    last = residues[-1][1]
    last["OXT"] = last["C"] + 1.25 * _unit(n_after - last["C"])  # a free C-terminus keeps OXT
    return _Chain(chain="A", entity=2, polymer=True, residues=residues)


def _ring_frame(tilt_deg: float) -> tuple[Vec, Vec, Vec]:
    """Orthonormal frame of a ring plane tilted about the x axis: ``(u, v, normal)``."""
    t = math.radians(tilt_deg)
    return _X, _v(0.0, math.cos(t), math.sin(t)), _v(0.0, -math.sin(t), math.cos(t))


def _ring_cas(n_slots: int, centre: Vec, u: Vec, v: Vec) -> list[Vec]:
    """``n_slots`` equally spaced points of a circle whose neighbours are 3.8 A apart."""
    radius = CA_STEP / (2.0 * math.sin(math.pi / n_slots))
    points = []
    for i in range(n_slots):
        theta = 2.0 * math.pi * i / n_slots
        points.append(centre + radius * (math.cos(theta) * u + math.sin(theta) * v))
    return points


# Design parameters picked by the grid scan described in the module docstring: ring centre
# (x, y, height above the receptor plane), tilt of the ring plane about x, depth of the
# receptor bowl and amplitude of the receptor height bumps.
CYC8_CENTRE = (0.75, -0.35, 6.02)
CYC8_TILT_DEG = 0.0
CYC8_BOWL = 0.02
CYC8_BUMP_A = 0.25
PROTENIX_CENTRE = (0.55, 0.2, 5.93)
PROTENIX_TILT_DEG = -2.0
PROTENIX_BOWL = 0.012
PROTENIX_BUMP_A = 0.12
SIDE_CHAIN_OUT = 1.2  # weight of the radial part in the peptide CB direction (-normal + w * radial)


def build_cyc8_model() -> _Model:
    """Head-to-tail cyclic 8-mer (H) above a 30-residue receptor patch (A)."""
    rng = _SplitMix64(SEED)
    receptor = _receptor(n_rows=5, n_cols=5, bowl=CYC8_BOWL, bump=CYC8_BUMP_A, rng=rng)

    centre = _v(*CYC8_CENTRE)
    u, v, normal = _ring_frame(CYC8_TILT_DEG)
    cas = _ring_cas(8, centre, u, v)

    def side(ca_a: Vec, ca_b: Vec) -> Vec:
        return 0.5 * (ca_a + ca_b) - centre  # radially outward, inside the ring plane

    backbone, _ = _backbone(cas, side, cas[-1], cas[0])
    sequence = ["ALA", "ALA", "GLY", "ALA", "ALA", "ALA", "GLY", "ALA"]
    residues = []
    for comp, atoms in zip(sequence, backbone, strict=True):
        outward = -normal + SIDE_CHAIN_OUT * _unit(atoms["CA"] - centre)  # down and out
        residues.append(_residue(comp, atoms, outward))
    peptide = _Chain(chain="H", entity=1, polymer=True, residues=residues)
    closure = _Bond(("H", sequence[0], 1, "N"), ("H", sequence[-1], len(sequence), "C"))
    return _Model(
        job=CYC8_ID,
        chains=[peptide, receptor],
        bonds=[closure],
        moving_chains=("H",),
        peptide_chains=("H",),
        receptor_chains=("A",),
    )


def build_protenix_model() -> _Model:
    """10-mer (H) stapled by a three-carbon linker (B), NH2 cap (C), 40-residue receptor (A).

    The ten CA atoms take ten of eleven slots of a circle; the empty slot is the virtual
    neighbour of both chain ends, so the cap N is the N a further residue would have.
    """
    rng = _SplitMix64(SEED + 1)
    receptor = _receptor(n_rows=5, n_cols=7, bowl=PROTENIX_BOWL, bump=PROTENIX_BUMP_A, rng=rng)

    centre = _v(*PROTENIX_CENTRE)
    u, v, normal = _ring_frame(PROTENIX_TILT_DEG)
    slots = _ring_cas(11, centre, u, v)
    cas, gap_slot = slots[:10], slots[10]

    def side(ca_a: Vec, ca_b: Vec) -> Vec:
        return 0.5 * (ca_a + ca_b) - centre

    backbone, cap_n = _backbone(cas, side, gap_slot, gap_slot)
    sequence = ["CYS", "ALA", "GLY", "ALA", "MLE", "ALA", "GLY", "ALA", "CYS", "ALA"]
    first_cys, second_cys, mle = 0, 8, 4
    residues: list[tuple[str, dict[str, Vec]]] = []
    for i, (comp, atoms) in enumerate(zip(sequence, backbone, strict=True)):
        radial = _unit(atoms["CA"] - centre)
        if comp == "CYS":
            partner = cas[second_cys] if i == first_cys else cas[first_cys]
            residues.append(_cysteine(atoms, _unit(partner - atoms["CA"]), normal))
        elif comp == "MLE":  # side chain in the ring plane, pointing out
            residues.append(_n_methyl_leucine(atoms, backbone[i - 1]["C"], radial, radial))
        else:
            residues.append(_residue(comp, atoms, -normal + SIDE_CHAIN_OUT * radial))
    peptide = _Chain(chain="H", entity=1, polymer=True, residues=residues)

    # Linker C1-C2-C3 arched over the line SG ... SG, on the side away from the receptor:
    # C1 and C3 sit x1 from the midpoint along the line and y1 above it, C2 sits y2 above it,
    # with y1 and y2 solved from |SG - C1| = 1.82 and |C1 - C2| = 1.53.
    sg_a, sg_b = residues[first_cys][1]["SG"], residues[second_cys][1]["SG"]
    span = _norm(sg_b - sg_a)
    e = (sg_b - sg_a) / span
    n = _orthogonal_unit(normal, e)
    middle = 0.5 * (sg_a + sg_b)
    x1 = 1.27
    y1 = math.sqrt(BOND_C_S**2 - (span / 2.0 - x1) ** 2)
    y2 = y1 + math.sqrt(BOND_C_C**2 - x1**2)
    linker_atoms = {
        "C1": middle - x1 * e + y1 * n,
        "C2": middle + y2 * n,
        "C3": middle + x1 * e + y1 * n,
    }
    linker = _Chain(chain="B", entity=3, polymer=False, residues=[("LIG", linker_atoms)])
    cap = _Chain(chain="C", entity=4, polymer=False, residues=[("NH2", {"N": cap_n})])

    bonds = [
        # Protenix lists the backbone bonds that touch a non-standard residue ...
        _Bond(("H", sequence[mle - 1], mle, "C"), ("H", "MLE", mle + 1, "N")),
        _Bond(("H", "MLE", mle + 1, "C"), ("H", sequence[mle + 1], mle + 2, "N")),
        # ... followed by the bonds declared in the input.
        _Bond(("H", "CYS", first_cys + 1, "SG"), ("B", "LIG", 1, "C1")),
        _Bond(("H", "CYS", second_cys + 1, "SG"), ("B", "LIG", 1, "C3")),
        _Bond(("H", sequence[-1], len(sequence), "C"), ("C", "NH2", 1, "N")),
    ]
    return _Model(
        job=PROTENIX_JOB,
        chains=[peptide, receptor, linker, cap],
        bonds=bonds,
        moving_chains=("H", "B", "C"),
        peptide_chains=("H",),
        receptor_chains=("A",),
    )


# --------------------------------------------------------------------------- poses

# Per pose: rotation vector in degrees and translation in angstrom of the peptide (with its
# linker and cap) about the peptide centroid, relative to the receptor. Pose 0 is the design
# position. The motions point in different directions so that pairs at the rim of the 8 A
# candidate radius are reached by one pose only.
_PEPTIDE_MOVES: tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...] = (
    ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
    ((0.0, 0.0, 0.0), (1.0, 0.0, 0.15)),
    ((0.0, 0.0, 10.0), (-0.8, 0.7, -0.10)),
    ((-5.0, 0.0, 0.0), (0.0, -1.2, 0.25)),
    ((0.0, 4.0, -14.0), (0.4, 1.4, 0.35)),
)

# Per pose: integer quaternion and translation applied to the whole pose about its
# centroid. Integer quaternions give rotation matrices with rational entries.
_POSE_FRAMES: tuple[tuple[tuple[int, int, int, int], tuple[float, float, float]], ...] = (
    ((3, 1, -2, 1), (1.4, -0.8, 0.5)),
    ((1, 4, 2, -2), (-2.1, 1.3, 0.9)),
    ((2, -3, 1, 5), (0.7, 2.2, -1.6)),
    ((-1, 2, 6, 3), (-0.4, -1.9, 2.3)),
    ((5, -2, -3, -4), (2.5, 0.6, -0.7)),
)


def _flatten(model: _Model) -> tuple[list[_Atom], np.ndarray]:
    atoms: list[_Atom] = []
    coords: list[Vec] = []
    for chain in model.chains:
        group = "ATOM" if chain.polymer else "HETATM"
        for seq, (comp, positions) in enumerate(chain.residues, start=1):
            for name, xyz in positions.items():
                atoms.append(_Atom(group, name, comp, chain.chain, chain.entity, seq))
                coords.append(xyz)
    return atoms, np.array(coords, dtype=np.float64)


def _mean(coords: np.ndarray) -> np.ndarray:
    n = coords.shape[0]
    return np.array([math.fsum(coords[:, k].tolist()) / n for k in range(3)])


def _pose_coordinates(
    model: _Model, atoms: list[_Atom], design: np.ndarray, pose: int
) -> np.ndarray:
    """Unrounded coordinates of pose ``pose``: peptide motion, then the pose's own frame."""
    moving = np.array([a.chain in model.moving_chains for a in atoms])
    core = np.array([a.chain in model.peptide_chains for a in atoms])
    coords = design.copy()
    (rx, ry, rz), shift = _PEPTIDE_MOVES[pose]
    pivot = _mean(design[core])
    rotated = _apply(_rotation_from_degrees(rx, ry, rz), design[moving] - pivot)
    coords[moving] = rotated + pivot + _v(*shift)
    quaternion, offset = _POSE_FRAMES[pose]
    frame = _rotation_from_quaternion(*(float(q) for q in quaternion))
    return _apply(frame, coords - _mean(coords)) + _v(*offset)


# --------------------------------------------------------------------------- measuring


@dataclass(frozen=True)
class PoseSupport:
    """Pair distances of one example, measured on pose text as written."""

    peptide_ids: tuple[str, ...]
    receptor_ids: tuple[str, ...]
    distances: np.ndarray  # (n_poses, n_peptide_residues, n_receptor_residues), angstrom
    min_atom_separation_A: float  # closest two atoms of any pose, any chains

    @property
    def k_label(self) -> np.ndarray:
        return (self.distances <= C_STAR_A).sum(axis=0)

    @property
    def k8(self) -> np.ndarray:
        return (self.distances <= RADIUS_A).sum(axis=0)

    @property
    def candidate(self) -> np.ndarray:
        return self.k8 >= 1

    @property
    def k_label_hist(self) -> list[int]:
        """Number of candidate pairs with ``k_label`` = 0, 1, ..., 5."""
        values = self.k_label[self.candidate]
        return [int((values == k).sum()) for k in range(N_POSES + 1)]

    @property
    def k8_hist(self) -> list[int]:
        """Number of candidate pairs with ``k8`` = 0, 1, ..., 5 (index 0 is 0 by definition)."""
        values = self.k8[self.candidate]
        return [int((values == k).sum()) for k in range(N_POSES + 1)]

    @property
    def cutoff_margin_A(self) -> float:
        """Smallest gap between any pair distance (candidate or not) and either cutoff."""
        gaps = np.minimum(np.abs(self.distances - C_STAR_A), np.abs(self.distances - RADIUS_A))
        return float(gaps.min())

    def summary(self) -> dict[str, object]:
        k_label, k8 = self.k_label, self.k8
        pairs = [
            {
                "peptide": self.peptide_ids[i],
                "receptor": self.receptor_ids[j],
                "k_label": int(k_label[i, j]),
                "k8": int(k8[i, j]),
                "distances_A": [round(float(d), 3) for d in self.distances[:, i, j]],
            }
            for i, j in zip(*np.nonzero(self.candidate), strict=True)
        ]
        return {
            "n_peptide_residues": len(self.peptide_ids),
            "n_receptor_residues": len(self.receptor_ids),
            "n_candidates": len(pairs),
            "k_label_hist": self.k_label_hist,
            "k8_hist": self.k8_hist,
            "cutoff_margin_A": round(self.cutoff_margin_A, 4),
            "min_interface_distance_A": round(float(self.distances.min()), 3),
            "min_atom_separation_A": round(self.min_atom_separation_A, 3),
            "pairs": pairs,
        }


def read_atom_rows(text: str) -> tuple[list[tuple[str, str]], np.ndarray]:
    """``(chain, residue id)`` per atom and ``(n, 3)`` coordinates of a pose written here.

    This is a reader for this script's own output only (whitespace-separated atom rows
    without quoted values); the tool reads poses with a real mmCIF parser.
    """
    keys: list[tuple[str, str]] = []
    xyz: list[tuple[float, float, float]] = []
    for line in text.splitlines():
        if line.startswith(("ATOM ", "HETATM ")):
            f = line.split()
            keys.append((f[5], f"{f[5]}:{f[7]}:{f[4]}"))
            xyz.append((float(f[14]), float(f[15]), float(f[16])))
    return keys, np.array(xyz, dtype=np.float64)


def _pairwise(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    diff = a[:, None, :] - b[None, :, :]
    return np.sqrt((diff * diff).sum(axis=2))


def measure_support(
    pose_texts: Sequence[str], peptide_chains: Sequence[str], receptor_chains: Sequence[str]
) -> PoseSupport:
    """Brute-force residue-pair minimum distances in every pose, from the pose text."""
    stack = []
    separation = math.inf
    pep_ids: list[str] = []
    rec_ids: list[str] = []
    for text in pose_texts:
        keys, coords = read_atom_rows(text)
        pep_ids = list(dict.fromkeys(rid for chain, rid in keys if chain in peptide_chains))
        rec_ids = list(dict.fromkeys(rid for chain, rid in keys if chain in receptor_chains))
        rows = {
            rid: [i for i, key in enumerate(keys) if key[1] == rid] for rid in pep_ids + rec_ids
        }
        table = np.empty((len(pep_ids), len(rec_ids)))
        for i, pep in enumerate(pep_ids):
            for j, rec in enumerate(rec_ids):
                table[i, j] = _pairwise(coords[rows[pep]], coords[rows[rec]]).min()
        stack.append(table)
        every = _pairwise(coords, coords)
        every[np.diag_indices_from(every)] = np.inf
        separation = min(separation, float(every.min()))
    return PoseSupport(tuple(pep_ids), tuple(rec_ids), np.stack(stack), separation)


def _check_design(job: str, support: PoseSupport) -> None:
    """Refuse to write an example that lost the properties the tests and the demo rely on."""
    problems = []
    if min(support.k_label_hist) < MIN_K_LABEL_PAIRS:
        problems.append(f"k_label histogram over candidates is too thin: {support.k_label_hist}")
    if support.k8_hist[1] < MIN_SINGLE_POSE_PAIRS:
        problems.append(f"too few pairs within 8 A in exactly one pose: {support.k8_hist}")
    if support.cutoff_margin_A < MARGIN_A:
        problems.append(f"a pair distance is {support.cutoff_margin_A:.4f} A from a cutoff")
    if float(support.distances.min()) < MIN_INTERFACE_DISTANCE_A:
        problems.append(f"peptide and receptor come within {support.distances.min():.3f} A")
    if support.min_atom_separation_A < MIN_ATOM_SEPARATION_A:
        problems.append(f"two atoms are only {support.min_atom_separation_A:.3f} A apart")
    if problems:
        raise RuntimeError(f"{job}: " + "; ".join(problems))


# --------------------------------------------------------------------------- mmCIF text

# id -> (type, mon_nstd_flag, name, formula, formula_weight). Values for real components
# are those Protenix writes from the wwPDB Chemical Component Dictionary. LIG is not a
# dictionary entry: wwPDB reserves the code for user-defined ligands and never assigns it.
_CHEM_COMP: dict[str, tuple[str, str, str, str, str]] = {
    "ALA": ("'L-PEPTIDE LINKING'", "y", "ALANINE", "'C3 H7 N O2'", "89.093"),
    "CYS": ("'L-PEPTIDE LINKING'", "y", "CYSTEINE", "'C3 H7 N O2 S'", "121.158"),
    "GLY": ("'PEPTIDE LINKING'", "y", "GLYCINE", "'C2 H5 N O2'", "75.067"),
    "LIG": ("NON-POLYMER", "n", "'SYNTHETIC THREE-CARBON LINKER'", "?", "?"),
    "MLE": ("'L-PEPTIDE LINKING'", "n", "N-METHYLLEUCINE", "'C7 H15 N O2'", "145.199"),
    "NH2": ("NON-POLYMER", "n", "'AMINO GROUP'", "'H2 N'", "16.023"),
}

_CONN_COLUMNS = [
    "id",
    "conn_type_id",
    "pdbx_value_order",
    "ptnr1_label_asym_id",
    "ptnr2_label_asym_id",
    "ptnr1_label_comp_id",
    "ptnr2_label_comp_id",
    "ptnr1_label_seq_id",
    "ptnr2_label_seq_id",
    "ptnr1_label_atom_id",
    "ptnr2_label_atom_id",
    "pdbx_ptnr1_PDB_ins_code",
    "pdbx_ptnr2_PDB_ins_code",
]

_ATOM_COLUMNS = [
    "group_PDB",
    "type_symbol",
    "label_atom_id",
    "label_alt_id",
    "label_comp_id",
    "label_asym_id",
    "label_entity_id",
    "label_seq_id",
    "pdbx_PDB_ins_code",
    "auth_seq_id",
    "auth_comp_id",
    "auth_asym_id",
    "auth_atom_id",
    "B_iso_or_equiv",
    "Cartn_x",
    "Cartn_y",
    "Cartn_z",
    "pdbx_PDB_model_num",
    "id",
    "occupancy",
]


def _fmt(value: float) -> str:
    text = f"{value:.3f}"
    return "0.000" if text == "-0.000" else text


def _table(rows: list[list[str]]) -> list[str]:
    """Left-align the columns; no trailing blanks."""
    widths = [max(len(row[k]) for row in rows) for k in range(len(rows[0]))]
    return [
        " ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


def _loop(category: str, columns: Sequence[str], rows: list[list[str]]) -> list[str]:
    return ["loop_", *(f"_{category}.{name}" for name in columns), *_table(rows), "#"]


def _confidence(atom: _Atom, pose: int, serial: int) -> float:
    """Made-up values for the B-factor column, where Protenix stores per-atom pLDDT (0-100)."""
    base = 88.0 if atom.chain == "A" else 72.0
    return base - 2.5 * pose + ((serial * 7919) % 13) * 0.5


def render_pose(
    model: _Model, atoms: list[_Atom], coords: np.ndarray, pose: int, data_name: str
) -> str:
    """One pose as mmCIF text in the layout Protenix writes: seven categories, 20 atom columns."""
    lines = [f"data_{data_name}", f"# {FIXTURE_NOTE}", f"_entry.id   {model.job}", "#"]

    comps = sorted({comp for chain in model.chains for comp, _ in chain.residues})
    lines += _loop(
        "chem_comp",
        ["id", "type", "mon_nstd_flag", "name", "pdbx_synonyms", "formula", "formula_weight"],
        [[c, *_CHEM_COMP[c][:3], "?", *_CHEM_COMP[c][3:]] for c in comps],
    )
    lines += _loop(
        "entity",
        ["id", "pdbx_description", "type"],
        [[str(c.entity), ".", "polymer" if c.polymer else "non-polymer"] for c in model.chains],
    )
    polymers = [c for c in model.chains if c.polymer]
    lines += _loop(
        "entity_poly",
        ["entity_id", "pdbx_strand_id", "type"],
        [[str(c.entity), c.chain, "polypeptide(L)"] for c in polymers],
    )
    lines += _loop(
        "entity_poly_seq",
        ["entity_id", "hetero", "mon_id", "num"],
        [
            [str(c.entity), "n", comp, str(seq)]
            for c in polymers
            for seq, (comp, _) in enumerate(c.residues, start=1)
        ],
    )

    conn_rows = [
        [str(i), "covale", "sing", b.a[0], b.b[0], b.a[1], b.b[1]]
        + [str(b.a[2]), str(b.b[2]), b.a[3], b.b[3], ".", "."]
        for i, b in enumerate(model.bonds, start=1)
    ]
    if len(conn_rows) == 1:  # Protenix writes a single bond as key-value pairs, not as a loop
        width = max(len(name) for name in _CONN_COLUMNS) + len("_struct_conn.") + 3
        lines += [
            f"_struct_conn.{name}".ljust(width) + value
            for name, value in zip(_CONN_COLUMNS, conn_rows[0], strict=True)
        ]
        lines.append("#")
    else:
        lines += _loop("struct_conn", _CONN_COLUMNS, conn_rows)

    atom_rows = []
    for serial, (atom, xyz) in enumerate(zip(atoms, coords, strict=True), start=1):
        seq = str(atom.seq)
        label = [atom.group, atom.element, atom.name, ".", atom.comp, atom.chain, str(atom.entity)]
        auth = [seq, ".", seq, atom.comp, atom.chain, atom.name]
        numbers = [f"{_confidence(atom, pose, serial):.2f}", *(_fmt(float(c)) for c in xyz)]
        atom_rows.append([*label, *auth, *numbers, "1", str(serial), "1.0"])
    lines += _loop("atom_site", _ATOM_COLUMNS, atom_rows)
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- JSON side files


def _json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _atom_ref(end: tuple[str, str, int, str]) -> dict[str, object]:
    return {"chain": end[0], "seq": end[2], "atom": end[3], "comp": end[1]}


def _cyc8_case(model: _Model) -> dict[str, object]:
    closure = model.bonds[0]
    return {
        "schema_version": SCHEMA_CASE,
        "case_id": CYC8_ID,
        "engine": SYNTHETIC_ENGINE,
        "engine_version": None,
        "condition": "synthetic",
        "poses": [f"pose_{k}.cif" for k in range(N_POSES)],
        "summaries": [f"summary_{k}.json" for k in range(N_POSES)],
        "roles": {
            "schema_version": SCHEMA_ROLES,
            "peptide_chains": list(model.peptide_chains),
            "receptor_chains": list(model.receptor_chains),
            "closures": [
                {
                    "kind": "head_to_tail",
                    "atom_a": _atom_ref(closure.a),
                    "atom_b": _atom_ref(closure.b),
                }
            ],
            "source": "declared",
        },
    }


def _protenix_summary(model: _Model, atoms: list[_Atom], pose: int) -> dict[str, object]:
    """A reduced Protenix ``summary_confidence`` file with made-up, internally consistent values.

    ``ranking_score = 0.8 * iptm + 0.2 * ptm + 0.5 * disorder - 100 * has_clash`` as in
    Protenix; ``plddt`` (0-100) and ``chain_plddt`` (0-1) are means of the B-factor column.
    Per-chain lists follow the chain order of the pose file.
    """
    values = [_confidence(atom, pose, serial) for serial, atom in enumerate(atoms, start=1)]
    by_chain = [
        [v for v, atom in zip(values, atoms, strict=True) if atom.chain == chain.chain]
        for chain in model.chains
    ]
    iptm = round(0.82 - 0.06 * pose, 4)
    ptm = round(0.78 - 0.03 * pose, 4)
    return {
        "note": FIXTURE_NOTE,
        "plddt": round(math.fsum(values) / len(values), 4),
        "ptm": ptm,
        "iptm": iptm,
        "chain_ptm": [round(ptm - 0.05 * i, 4) for i in range(len(model.chains))],
        "chain_iptm": [iptm] * len(model.chains),
        "chain_plddt": [round(math.fsum(v) / len(v) / 100.0, 4) for v in by_chain],
        "has_clash": False,
        "disorder": 0.0,
        "ranking_score": round(0.8 * iptm + 0.2 * ptm, 4),
        "num_recycles": 10,
    }


_README = """# 합성 예제 입력

이 폴더의 파일은 전부 합성 자료다. `scripts/make_synthetic_example.py`가 수식으로 만든 좌표이며,
예측 엔진의 출력도 실험 구조도 아니다. 실제 구조를 재배포하지 않으려고 만든 것이고,
여기서 나온 숫자는 성능 근거가 아니다.

## 다시 만들기

```
uv run python scripts/make_synthetic_example.py            # 이 폴더를 다시 쓴다
uv run python scripts/make_synthetic_example.py --check    # 저장된 파일과 다르면 종료 코드 1
uv run python scripts/make_synthetic_example.py --report   # 잔기쌍별 포즈 지지수를 출력한다
```

파일을 손으로 고치지 않는다. 고칠 일이 있으면 스크립트를 고치고 다시 만든다.

## 예제 두 개

| 폴더 | 내용 | 쓰임 |
|---|---|---|
| `cyc8_demo/` | `case.json`, 포즈 `pose_0.cif`~`pose_4.cif`, 요약 `summary_0.json`~`summary_4.json`. 머리-꼬리로 닫힌 8잔기 펩타이드(사슬 H)와 30잔기 수용체(사슬 A). 역할과 폐환을 `case.json`에 선언했다 | 시연 경로. 엔진 이름이 `synthetic-fixture`라서 합성 번들 `synthetic-fixture-v1`로 채점된다 |
| `protenix_layout_demo/` | Protenix 출력 배치(`<<JOB>>/seed_101/predictions/`)를 흉내 낸 포즈 다섯 개와 요약 다섯 개. `case.json`이 없다. 10잔기 펩타이드(사슬 H, MLE 1개)가 탄소 3개짜리 링커(사슬 B)로 두 시스테인의 SG에 묶여 있고, NH2 캡(사슬 C)과 40잔기 수용체(사슬 A)가 있다 | 자동 탐색, `_struct_conn`으로 역할 추정, 조건 질문(`declare_condition`). `unknown`으로 답하면 근거 전용 실행이고, `holo_receptor_template_given`으로 답하면 B2 기준선 번들이 지어낸 좌표를 채점한다(그 확률은 어떤 복합체에 대한 근거도 아니다) |

두 예제 모두 다섯 포즈가 서로 다른 좌표계에 있다(실제 Protenix 출력과 같다). 포즈 사이에서 좌표를 직접
비교하면 틀린 값이 나오고, 포즈 안의 거리만 쓰면 아래 설계값이 나온다.

- 후보 잔기쌍(어느 한 포즈에서든 8 Å 이내) 가운데 4.5 Å 이내 포즈 수(`k_label`)가 0부터 5까지 모두 나온다.
- 8 Å 이내인 포즈가 하나뿐인 쌍이 여럿 있다.
- 모든 쌍·포즈 거리가 4.5 Å과 8 Å에서 0.01 Å 이상 떨어져 있어서, 소수 셋째 자리 반올림이나 읽는 쪽의
  부동소수점 정밀도 때문에 지지수가 바뀌지 않는다. 문턱과 정확히 같은 거리의 처리(`<=`)는 이 예제로
  확인할 수 없다.

`protenix_layout_demo`의 링커 성분 이름 `LIG`는 실제 화학 성분 사전 항목이 아니다(wwPDB가 사용자 정의
리간드용으로 비워 둔 이름이다). 요약 JSON의 `ranking_score` 등도 지어낸 값이다.

`protenix_layout_demo`의 파일은 Protenix 출력의 이름 규칙을 따르므로 도구는 엔진을 `protenix-v2`로
적는다. 엔진이 이 입력을 만든 것은 아니다. 그래서 파일 이름 앞부분(도구가 사례 이름으로 쓴다)을
`<<JOB>>`로 지었다. 이 예제의 보고서와 결과 파일에는 사례 이름에 SYNTHETIC이 들어간다.
""".replace("<<JOB>>", PROTENIX_JOB)


# --------------------------------------------------------------------------- assembly


def build_examples() -> tuple[dict[str, str], dict[str, PoseSupport]]:
    """Return ``(files, support)``: relative POSIX path -> text, and the measured pose support."""
    files: dict[str, str] = {"README.md": _README}
    support: dict[str, PoseSupport] = {}

    cyc8 = build_cyc8_model()
    atoms, design = _flatten(cyc8)
    texts = []
    for k in range(N_POSES):
        coords = _pose_coordinates(cyc8, atoms, design, k)
        texts.append(render_pose(cyc8, atoms, coords, k, f"{CYC8_ID}_pose_{k}_synthetic"))
        files[f"{CYC8_ID}/pose_{k}.cif"] = texts[-1]
        summary = {"note": FIXTURE_NOTE, "ranking_score": round(0.9 - 0.05 * k, 4)}
        files[f"{CYC8_ID}/summary_{k}.json"] = _json(summary)
    files[f"{CYC8_ID}/case.json"] = _json(_cyc8_case(cyc8))
    support[CYC8_ID] = measure_support(texts, cyc8.peptide_chains, cyc8.receptor_chains)

    protenix = build_protenix_model()
    atoms, design = _flatten(protenix)
    texts = []
    for k in range(N_POSES):
        coords = _pose_coordinates(protenix, atoms, design, k)
        name = f"{PROTENIX_JOB}_sample_{k}"
        texts.append(render_pose(protenix, atoms, coords, k, f"{name}_predicted_by_protenix"))
        files[f"{PROTENIX_DIR}/{name}.cif"] = texts[-1]
        files[f"{PROTENIX_DIR}/{PROTENIX_JOB}_summary_confidence_sample_{k}.json"] = _json(
            _protenix_summary(protenix, atoms, k)
        )
    support[PROTENIX_JOB] = measure_support(
        texts, protenix.peptide_chains, protenix.receptor_chains
    )

    for job, measured in support.items():
        _check_design(job, measured)
    return files, support


def write_examples(out: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def differing_files(out: Path, files: dict[str, str]) -> list[str]:
    """Generated files that are missing under ``out`` or whose content differs.

    Line endings are normalised before comparing, so a checkout that converted LF to
    CRLF does not count as a difference. Files the generator does not write (for example
    a run folder created by trying the demo in place) are ignored.
    """
    bad = []
    for rel, text in files.items():
        path = out / rel
        if not path.is_file():
            bad.append(f"{rel} (missing)")
        elif path.read_bytes().replace(b"\r\n", b"\n") != text.encode("utf-8"):
            bad.append(f"{rel} (differs)")
    return bad


def stale_files(out: Path, files: dict[str, str]) -> list[str]:
    """Files inside the example folders under ``out`` that the generator does not write.

    Returned as POSIX paths relative to ``out``, sorted. Only ``EXAMPLE_FOLDERS`` are
    looked at, so other content of ``out`` is never reported or deleted. Anything below a
    folder named ``ringpepcert_out`` is ignored: that is a run folder left by trying the
    demo in place, and the tool skips it too.

    Why this matters: auto-discovery makes one case per file-name prefix, so a pose set
    left behind when the job name changes turns ``protenix_layout_demo`` into a folder
    with two cases, and every test that expects one case there gets a question instead.
    """
    stale = []
    for folder in EXAMPLE_FOLDERS:
        base = out / folder
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            relative = path.relative_to(out)
            if DEFAULT_OUTPUT_DIRNAME in relative.parts or not path.is_file():
                continue
            if relative.as_posix() not in files:
                stale.append(relative.as_posix())
    return sorted(stale)


def prune(out: Path, stale: Sequence[str]) -> None:
    """Delete the ``stale`` files and every folder that is empty afterwards."""
    for rel in stale:
        path = out / rel
        path.unlink()
        parent = path.parent
        while parent != out and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic example inputs.")
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="output folder (default: examples/synthetic)"
    )
    parser.add_argument(
        "--check", action="store_true", help="write nothing; exit 1 if the files in --out differ"
    )
    parser.add_argument(
        "--report", action="store_true", help="write nothing; print the measured pose support"
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="after writing, delete files of the example folders that this script does not write",
    )
    args = parser.parse_args(argv)

    files, support = build_examples()
    if args.report:
        print(json.dumps({job: s.summary() for job, s in support.items()}, indent=2))
        return 0
    if args.check:
        bad = differing_files(args.out, files)
        bad += [f"{rel} (not written by the generator)" for rel in stale_files(args.out, files)]
        for entry in bad:
            print(entry, file=sys.stderr)
        if bad:
            print(f"{len(bad)} file(s) differ from the generator output.", file=sys.stderr)
        return 1 if bad else 0
    write_examples(args.out, files)
    print(f"wrote {len(files)} files to {args.out}", file=sys.stderr)
    stale = stale_files(args.out, files)
    if stale and args.prune:
        prune(args.out, stale)
        print(f"deleted {len(stale)} file(s) that are no longer written", file=sys.stderr)
    elif stale:
        for rel in stale:
            print(f"{rel} (not written by the generator)", file=sys.stderr)
        print("Run again with --prune to delete these files.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
