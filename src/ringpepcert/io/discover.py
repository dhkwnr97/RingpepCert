"""Find the case(s) under a path without writing anything.

Order: a JSON file is read as a manifest; a folder with ``case.json`` is that case;
otherwise the folder tree is searched for Protenix prediction sets and manifests are
built in memory from the file names. The input folder is only listed.

The engine name of a file-name manifest comes from the first line of its first pose
file. That is the one read this module does on a pose, and it can be postponed:
``discover(path, detect_engines=False)`` opens no pose file at all and marks the engine
as ``ENGINE_PENDING``; ``detect_engine`` then reads the pose of the one case that is
going to be analysed. A caller that lists the cases of a parent folder (so that the user
can choose one) should use that form, because the cases it lists but does not analyse
are then never opened.

Developer note: under ``data/raw`` point the tool at the folder of one DEV case. This
module has no knowledge of the DEV/TEST split, so the only protection against opening
a TEST prediction is where it is pointed and the postponed engine read described above.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from ..contracts import CaseManifest
from ..errors import RingpepCertError
from ..names import DEFAULT_OUTPUT_DIRNAME
from .manifest import load_manifest, resolve_reference

MANIFEST_NAME = "case.json"
MAX_DEPTH = 4  # the folder itself is depth 0
MAX_ENTRIES = 20_000  # directory entries listed before the search stops
MAX_MANIFESTS = 50
_MAX_ID = 120  # CaseManifest.case_id max_length

# <prefix>_sample_<k>.cif ; k is the rank by ranking_score, not a diffusion sample index.
_POSE_RE = re.compile(r"^(?P<prefix>.+)_sample_(?P<k>\d+)(?i:\.cif)$")
_UNRESOLVED_SUFFIX = "_wounresol.cif"  # Protenix side product, never a pose
_PROTENIX_BLOCK_SUFFIX = "_predicted_by_protenix"
ENGINE_PROTENIX = "protenix-v2"
ENGINE_UNKNOWN = "unknown"
# Placeholder written by ``discover(..., detect_engines=False)``: the pose that names the
# engine has not been opened yet. ``detect_engine`` replaces it. No model bundle is made
# for this name, so a caller that forgets ``detect_engine`` gets an evidence-only run and
# not a probability from a bundle chosen for the wrong engine.
ENGINE_PENDING = "not-read-yet"


@dataclass
class Discovery:
    """Result of ``discover``: zero or more ``(manifest, base folder)`` and notes for the user."""

    manifests: list[tuple[CaseManifest, Path]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _data_block_name(path: Path) -> str | None:
    """Name of the first data block: the first line that is neither blank nor a comment."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for _ in range(200):
                line = fh.readline(4096)
                if not line:
                    return None
                text = line.strip()
                if not text or text.startswith("#"):
                    continue
                return text[5:] if text[:5].lower() == "data_" else None
    except OSError:
        return None
    return None


def _engine_from_pose(path: Path) -> str:
    name = _data_block_name(path)
    return (
        ENGINE_PROTENIX
        if name is not None and name.endswith(_PROTENIX_BLOCK_SUFFIX)
        else ENGINE_UNKNOWN
    )


def detect_engine(manifest: CaseManifest, base_dir: Path) -> CaseManifest:
    """Fill in the engine that ``discover(..., detect_engines=False)`` left pending. Never raises.

    A manifest whose engine is not ``ENGINE_PENDING`` is returned unchanged and nothing is
    opened: a ``case.json`` states its engine, and a set without the Protenix file naming
    is ``unknown`` by rule. Otherwise the first line of the first pose file is read (the
    data block name, no coordinates) and a copy of the manifest with ``protenix-v2`` or
    ``unknown`` is returned. A pose that is missing, unreadable or referenced outside
    ``base_dir`` gives ``unknown``; ``load_case`` reports that file properly afterwards.
    """
    if manifest.engine != ENGINE_PENDING:
        return manifest
    engine = ENGINE_UNKNOWN
    if manifest.poses:
        try:
            first = resolve_reference(Path(base_dir), manifest.poses[0], field="poses[0]")
        except RingpepCertError:
            first = None
        if first is not None:
            engine = _engine_from_pose(first)
    return manifest.model_copy(update={"engine": engine})


def _fit_id(text: str) -> str:
    """Shorten an id to the manifest limit; a digest of the full text keeps it distinct."""
    if len(text) <= _MAX_ID:
        return text
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return f"{text[: _MAX_ID - 13]}~{digest}"


def _relative_label(folder: Path, root: Path) -> str:
    try:
        rel = folder.relative_to(root).as_posix()
    except ValueError:
        rel = folder.as_posix()
    return rel or "."


@dataclass
class _Listing:
    files: list[str]
    dirs: list[str]
    complete: bool  # False when the entry budget ran out while listing


def _list_folder(folder: Path, budget: int) -> _Listing | None:
    """Names in ``folder`` (sorted), reading at most ``budget`` entries. ``None`` if unreadable.

    Sub-folders that are symbolic links are not followed, which bounds the walk and
    keeps it inside the folder the caller was allowed to read.
    """
    files: list[str] = []
    dirs: list[str] = []
    complete = True
    try:
        with os.scandir(folder) as it:
            for n, entry in enumerate(it):
                if n >= budget:
                    complete = False
                    break
                try:
                    if entry.is_dir(follow_symlinks=False):
                        dirs.append(entry.name)
                    elif entry.is_file():
                        files.append(entry.name)
                except OSError:
                    continue
    except OSError:
        return None
    return _Listing(files=sorted(files), dirs=sorted(dirs), complete=complete)


def _sets_in_folder(
    folder: Path, files: list[str], root: Path, *, detect_engines: bool
) -> tuple[list[CaseManifest], list[str], bool]:
    """Manifests for the pose sets that ``folder`` holds directly.

    Returns ``(manifests, notes, named_like_protenix)``. One manifest per file-name prefix;
    the number of poses is not judged here (``load_case`` reports a wrong count).
    With ``detect_engines=False`` nothing is opened: the engine of a set with the Protenix
    file naming is left as ``ENGINE_PENDING`` for ``detect_engine``.
    """
    present = set(files)
    cifs = [
        name
        for name in files
        if name.lower().endswith(".cif") and not name.lower().endswith(_UNRESOLVED_SUFFIX)
    ]
    by_prefix: dict[str, list[tuple[int, str, str]]] = {}
    for name in cifs:
        match = _POSE_RE.match(name)
        if match is not None:
            by_prefix.setdefault(match["prefix"], []).append((int(match["k"]), name, match["k"]))

    manifests: list[CaseManifest] = []
    notes: list[str] = []
    for prefix in sorted(by_prefix):
        members = sorted(by_prefix[prefix])
        poses = [name for _, name, _ in members]
        summaries = [f"{prefix}_summary_confidence_sample_{k}.json" for _, _, k in members]
        have_summaries = all(name in present for name in summaries)
        full_data = f"{prefix}_full_data_sample_0.json"
        case_id = _fit_id(prefix)
        manifests.append(
            CaseManifest(
                case_id=case_id,
                engine=(_engine_from_pose(folder / poses[0]) if detect_engines else ENGINE_PENDING),
                condition="unknown",
                poses=poses,
                summaries=summaries if have_summaries else None,
                # Recorded by name only. The file is never opened here: it can be 186 MB.
                full_data_sample_0=full_data if full_data in present else None,
            )
        )
        if not have_summaries:
            notes.append(
                f"{case_id}: no *_summary_confidence_sample_<k>.json for every pose in "
                f"{_relative_label(folder, root)}; ranking scores are not used."
            )
    if manifests:
        return manifests, notes, True

    if len(cifs) == 5:
        case_id = _fit_id(folder.name or "case")
        manifests.append(
            CaseManifest(
                case_id=case_id, engine=ENGINE_UNKNOWN, condition="unknown", poses=sorted(cifs)
            )
        )
        notes.append(
            f"{case_id}: the folder {_relative_label(folder, root)} holds five mmCIF files that "
            "do not follow the Protenix naming (*_sample_<k>.cif). They were taken as the five "
            "poses in name order; the engine is unknown and no ranking scores are read."
        )
    return manifests, notes, False


def _unique_ids(
    found: list[tuple[CaseManifest, Path]], root: Path
) -> list[tuple[CaseManifest, Path]]:
    """Make case ids unique: ids used by several folders get ``@<relative folder>`` appended."""
    counts: dict[str, int] = {}
    for manifest, _ in found:
        counts[manifest.case_id] = counts.get(manifest.case_id, 0) + 1
    out: list[tuple[CaseManifest, Path]] = []
    taken: set[str] = set()
    for manifest, base_dir in found:
        case_id = manifest.case_id
        if counts[case_id] > 1:
            case_id = _fit_id(f"{manifest.case_id}@{_relative_label(base_dir, root)}")
        candidate, n = case_id, 2
        while candidate in taken:  # only reachable after shortening; keeps the guarantee
            candidate = _fit_id(f"{case_id}#{n}")
            n += 1
        taken.add(candidate)
        if candidate != manifest.case_id:
            manifest = manifest.model_copy(update={"case_id": candidate})
        out.append((manifest, base_dir))
    return out


def _search(root: Path, *, max_depth: int, detect_engines: bool) -> Discovery:
    """Breadth-first search of ``root`` for case folders, shallow folders first."""
    found: list[tuple[CaseManifest, Path]] = []
    notes: list[str] = []
    any_protenix_named = False
    budget = MAX_ENTRIES
    stopped_early = False
    too_many = False
    queue: deque[tuple[Path, int]] = deque([(root, 0)])

    while queue:
        folder, depth = queue.popleft()
        if budget <= 0:
            stopped_early = True
            break
        listing = _list_folder(folder, budget)
        if listing is None:
            notes.append(
                f"The folder {_relative_label(folder, root)} could not be listed and was skipped."
            )
            continue
        budget -= len(listing.files) + len(listing.dirs)
        if not listing.complete:
            stopped_early = True

        if depth > 0 and MANIFEST_NAME in listing.files:
            # A sub-folder that declares itself as a case: its manifest wins over file naming.
            try:
                found.append(load_manifest(folder / MANIFEST_NAME))
            except RingpepCertError as exc:
                where = f"{_relative_label(folder, root)}/{MANIFEST_NAME}"
                notes.append(f"{where} was skipped: {exc.item.message}")
            continue

        manifests, set_notes, protenix_named = _sets_in_folder(
            folder, listing.files, root, detect_engines=detect_engines
        )
        any_protenix_named = any_protenix_named or protenix_named
        found.extend((manifest, folder) for manifest in manifests)
        notes.extend(set_notes)
        if len(found) >= MAX_MANIFESTS:
            too_many = len(found) > MAX_MANIFESTS or bool(queue) or bool(listing.dirs)
            break

        if depth < max_depth:
            for name in listing.dirs:
                # Hidden folders, and the folder this tool writes its own runs to. The
                # comparison is by the whole name: "ringpepcert_outputs_of_lab" is a folder
                # of the user and is searched.
                if name.startswith(".") or name == DEFAULT_OUTPUT_DIRNAME:
                    continue
                queue.append((folder / name, depth + 1))

    kept = found[:MAX_MANIFESTS]
    if any_protenix_named and kept:
        notes.insert(
            0,
            "The engine name is taken from the first pose file of a set (data block name "
            f"ending in '{_PROTENIX_BLOCK_SUFFIX}' -> {ENGINE_PROTENIX}, otherwise "
            f"{ENGINE_UNKNOWN}). "
            "The files do not record the engine version or whether a receptor template was "
            "given to the engine.",
        )
    if too_many:
        notes.append(
            f"The search stopped after {MAX_MANIFESTS} cases; point to a more specific folder "
            "to see others."
        )
    if stopped_early:
        notes.append(
            f"The search stopped after listing {MAX_ENTRIES} directory entries; point to a more "
            "specific folder if a case is missing."
        )
    return Discovery(manifests=_unique_ids(kept, root), notes=notes)


def discover(path: Path, *, detect_engines: bool = True) -> Discovery:
    """Find the case(s) under ``path``. Writes nothing; returns no manifests when nothing is found.

    * a ``.json`` file: read as a case manifest (errors raise ``manifest_invalid``);
    * any other file stands for its folder: the ``case.json`` of that folder when there
      is one (the user pointed at one pose of a declared case, and what the case declares
      must not be dropped), else that folder alone is searched, without sub-folders;
    * a folder with ``case.json``: that manifest;
    * any other folder: the folder and its sub-folders down to depth 4 are searched for
      Protenix prediction sets (any ``<prefix>_sample_<k>.cif``, grouped by prefix; the
      number of poses is judged later by ``load_case``), sub-folders with their own
      ``case.json``, and folders that hold exactly five ``*.cif`` files. A ``.gz`` pose
      is only reached through a ``case.json``. Folders whose names start with ``.`` and
      folders named exactly ``ringpepcert_out`` are skipped.

    ``detect_engines=True`` (the default) reads the first line of the first pose of every
    Protenix-named set to name its engine. ``detect_engines=False`` opens no pose file:
    those manifests carry ``engine == ENGINE_PENDING`` until ``detect_engine`` is called
    for the one that is going to be analysed. Use it when several cases may be found and
    only one will be read (see the module docstring).

    The caller decides what an empty result or several manifests mean.
    """
    path = Path(path)
    if path.is_file():
        if path.suffix.lower() == ".json":
            return Discovery(manifests=[load_manifest(path)], notes=[])
        manifest_path = path.parent / MANIFEST_NAME
        if manifest_path.is_file():
            return Discovery(
                manifests=[load_manifest(manifest_path)],
                notes=[
                    f"{path.name} is a single file; the {MANIFEST_NAME} of its folder was used."
                ],
            )
        found = _search(path.parent, max_depth=0, detect_engines=detect_engines)
        found.notes.insert(
            0, f"{path.name} is a single file; its folder was searched for the pose set."
        )
        return found
    if not path.is_dir():
        return Discovery()
    manifest_path = path / MANIFEST_NAME
    if manifest_path.is_file():
        return Discovery(manifests=[load_manifest(manifest_path)], notes=[])
    return _search(path, max_depth=MAX_DEPTH, detect_engines=detect_engines)
