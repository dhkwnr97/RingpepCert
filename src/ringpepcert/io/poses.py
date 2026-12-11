"""Read one pose mmCIF into a ``Pose`` and one confidence summary into a ranking score.

This is the only module of the inference path that imports gemmi.

What a ``Pose`` holds, by construction:

* the first model only;
* heavy atoms only: hydrogen and deuterium are dropped (``Atom.is_hydrogen()`` is true for both);
* no waters;
* with alternate locations, the first conformer only;
* residue address ``(label_asym_id, label_seq_id, insertion code, component id)``; a
  non-polymer residue without ``label_seq_id`` uses the author sequence number;
* the covalent links the file declares in ``_struct_conn``. Bonds are never derived from
  distances: declared closure atoms were found 0.5 to 4.7 A apart in predicted poses, so
  a distance rule would both miss declared bonds and invent undeclared ones. Each link
  end carries the insertion code of its residue (``AtomRef.ins``; ``None`` when the
  residue has none), so residues 5 and 5A of an author-numbered file stay apart.

Limits on the input, checked before the parser sees it: a pose file (and what a ``.gz``
decompresses to) may have at most ``_MAX_POSE_BYTES``, and an empty file is reported as
empty rather than with a parser message.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from pathlib import Path

import gemmi
import numpy as np

from ..contracts import AtomRef
from ..errors import RingpepCertError
from ..types import Pose, ResidueKey

# Protenix writes every bond as "covale", disulfides included; other writers use "disulf".
# Hydrogen bonds and metal coordination are not covalent links and are left out.
_BOND_TYPES = (gemmi.ConnectionType.Covale, gemmi.ConnectionType.Disulf)

# A confidence summary is a few kB (largest seen: 18 kB). The cap stops a mis-listed
# full_data file (up to 186 MB) from being parsed.
_MAX_SUMMARY_BYTES = 8 * 1024 * 1024

# Protenix poses are a few MB (largest seen: under 10 MB). The whole file is read into
# memory and the parser needs several times its size, so a file that cannot be one
# predicted pose (a trajectory, a mis-named archive) is refused before it is read.
_MAX_POSE_BYTES = 200 * 1024 * 1024

# A data block header at the start of a line. Only used to word the message for a file
# without any block; the parser itself decides what is valid mmCIF.
_DATA_BLOCK_RE = re.compile(rb"^[ \t]*data_", re.IGNORECASE | re.MULTILINE)

_AuthorKey = tuple[str, int | None, str, str]  # (auth chain, auth seq number, insertion code, comp)


def _unreadable(path: Path, detail: str) -> RingpepCertError:
    return RingpepCertError(
        "pose_unreadable",
        f"cannot read the pose file {path.name}: {detail}",
        hint=f"Re-export {path.name} as mmCIF (one model, with _atom_site records) and run again.",
        path=str(path),
    )


def _chain_kind(residue: gemmi.Residue) -> str:
    """Chain kind from the entity type; the ATOM/HETATM flag decides when the type is unknown."""
    entity_type = residue.entity_type
    if entity_type == gemmi.EntityType.Polymer:
        return "polymer"
    if entity_type == gemmi.EntityType.Unknown:
        return "polymer" if residue.het_flag == "A" else "non_polymer"
    return "non_polymer"


def _link_end(
    address: gemmi.AtomAddress, by_author: dict[_AuthorKey, ResidueKey]
) -> AtomRef | None:
    """One ``_struct_conn`` partner as an ``AtomRef``, or ``None`` if it is not in the pose.

    gemmi reports partners by author chain name and author sequence id (it fills these
    in from the label columns when the file has only those), so the lookup goes through
    the author address of the residues that were actually read.
    """
    seqid = address.res_id.seqid
    key = by_author.get((address.chain_name, seqid.num, seqid.icode.strip(), address.res_id.name))
    if key is None or not address.atom_name:
        return None
    # ``ins`` is None, not "", for a residue without insertion code: None is what a roles
    # file written without the field holds, so declared and adapter-made closures compare equal.
    return AtomRef(
        chain=key.chain, seq=key.seq, atom=address.atom_name, comp=key.comp, ins=key.ins or None
    )


def _pose_from_structure(structure: gemmi.Structure, path: Path, sample: int) -> Pose:
    if len(structure) == 0:
        raise _unreadable(path, "the file holds no atoms (_atom_site is missing or empty)")
    model = structure[0]

    residues: list[ResidueKey] = []
    addresses: set[tuple[str, int, str]] = set()
    by_author: dict[_AuthorKey, ResidueKey] = {}
    chain_kinds: dict[str, str] = {}
    res_index: list[int] = []
    atom_names: list[str] = []
    elements: list[str] = []
    xyz: list[tuple[float, float, float]] = []

    for chain in model:
        for residue in chain.first_conformer():
            if residue.is_water() or residue.entity_type == gemmi.EntityType.Water:
                continue
            atoms = [atom for atom in residue.first_conformer() if not atom.is_hydrogen()]
            if not atoms:
                continue
            chain_id = residue.subchain or chain.name
            seq = residue.label_seq if residue.label_seq is not None else residue.seqid.num
            if seq is None:
                raise _unreadable(
                    path, f"a {residue.name} residue of chain {chain_id} has no sequence number"
                )
            ins = residue.seqid.icode.strip()
            key = ResidueKey(chain=chain_id, seq=int(seq), ins=ins, comp=residue.name)
            address = (key.chain, key.seq, key.ins)
            if address in addresses:
                raise _unreadable(
                    path, f"residue {key.chain}:{key.seq}{key.ins} occurs more than once"
                )
            addresses.add(address)
            # gemmi merges a second block of rows with the same chain, number and name into
            # the residue it already has, so a duplicated residue shows up as repeated atom names.
            names = [atom.name for atom in atoms]
            if len(set(names)) != len(names):
                repeated = sorted({name for name in names if names.count(name) > 1})
                raise _unreadable(
                    path,
                    f"residue {key.id} is listed more than once (repeated atom {repeated[0]})",
                )

            index = len(residues)
            residues.append(key)
            by_author.setdefault((chain.name, residue.seqid.num, ins, residue.name), key)
            kind = _chain_kind(residue)
            if chain_kinds.get(chain_id) != "polymer":
                chain_kinds[chain_id] = kind
            for atom in atoms:
                res_index.append(index)
                atom_names.append(atom.name)
                elements.append(atom.element.name.upper())
                xyz.append((atom.pos.x, atom.pos.y, atom.pos.z))

    if not xyz:
        raise _unreadable(path, "the file holds no heavy atoms")
    coords = np.asarray(xyz, dtype=np.float64).reshape(-1, 3)
    if not np.isfinite(coords).all():
        raise _unreadable(path, "an atom has a coordinate that is not a finite number")

    links: list[tuple[AtomRef, AtomRef]] = []
    for connection in structure.connections:
        if connection.type not in _BOND_TYPES or connection.asu == gemmi.Asu.Different:
            continue  # not covalent, or a bond to a symmetry copy that is not in the model
        end_a = _link_end(connection.partner1, by_author)
        end_b = _link_end(connection.partner2, by_author)
        if end_a is None or end_b is None or end_a == end_b:
            continue
        links.append((end_a, end_b))

    return Pose(
        sample=sample,
        path=path,
        residues=residues,
        res_index=np.asarray(res_index, dtype=np.int32),
        atom_names=atom_names,
        elements=elements,
        coords=coords,
        chain_kinds=chain_kinds,
        links=links,
    )


def _size_text(n_bytes: int) -> str:
    return f"{n_bytes / 2**20:.0f} MiB" if n_bytes >= 2**20 else f"{n_bytes} bytes"


def _pose_bytes(path: Path) -> bytes:
    """Content of a pose file, decompressed when the name ends in ``.gz``, within the size limit.

    The size on disk is tested before anything is read. A ``.gz`` file is decompressed as
    a stream that stops one byte past the limit, so a small archive that expands to
    gigabytes is refused without holding the expanded data.
    """
    limit = _MAX_POSE_BYTES
    size = path.stat().st_size
    if size > limit:
        raise _unreadable(
            path,
            f"the file has {_size_text(size)}, too large to be one predicted pose "
            f"(limit {_size_text(limit)})",
        )
    if not path.name.lower().endswith(".gz"):
        return path.read_bytes()
    with gzip.open(path, "rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise _unreadable(
            path,
            f"the file decompresses to more than {_size_text(limit)}, too large to be one "
            "predicted pose",
        )
    return data


def read_pose(path: Path, sample: int) -> Pose:
    """Read a pose mmCIF. Any failure raises ``pose_unreadable`` naming the file.

    The file is read through Python and parsed from memory, so folder names with spaces
    or non-ASCII characters behave the same on Windows and Linux. A name ending in
    ``.gz`` is decompressed first. Files over ``_MAX_POSE_BYTES`` (on disk or after
    decompression) and files without content are refused with a message that says so.
    """
    path = Path(path)
    try:
        data = _pose_bytes(path)
        if not data.strip():
            raise _unreadable(path, "the file is empty")
        try:
            structure = gemmi.read_structure_string(data, format=gemmi.CoorFormat.Mmcif)
        except IndexError as exc:
            # The parser answers a document without any data block (comments only) with a
            # bare range-check message; say what is wrong with the file instead.
            if _DATA_BLOCK_RE.search(data) is None:
                raise _unreadable(
                    path, "the file holds no mmCIF data block (no line starting with data_)"
                ) from exc
            raise
        structure.setup_entities()
        return _pose_from_structure(structure, path, sample)
    except RingpepCertError:
        raise
    except Exception as exc:  # gemmi raises RuntimeError, ValueError, IndexError, ... on bad input
        raise _unreadable(path, f"{type(exc).__name__}: {exc}") from exc


def read_ranking_score(path: Path) -> float | None:
    """``ranking_score`` of a confidence summary JSON.

    A file that cannot be read or is not JSON raises ``summary_unreadable``. A summary
    without the key, or with a value that is not a finite number, gives ``None``; no other
    key is required, because the key set differs between engine builds.
    """
    path = Path(path)
    try:
        if path.stat().st_size > _MAX_SUMMARY_BYTES:
            raise ValueError("the file is too large to be a confidence summary")
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        raise RingpepCertError(
            "summary_unreadable",
            f"cannot read the confidence summary {path.name}: {exc}",
            hint=f"Restore {path.name} from the prediction run (the JSON written with the pose).",
            path=str(path),
        ) from exc
    if not isinstance(payload, dict):
        return None
    value = payload.get("ranking_score")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        score = float(value)
    except OverflowError:  # an integer too large for a float
        return None
    return score if math.isfinite(score) else None
