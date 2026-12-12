# P1 — gemmi / scipy / numpy API confirmation and Python-version matrix

Date of check: 2026-12-07. Everything below was read in this run from the cited source.
Nothing is stated from memory. Items that could not be confirmed are tagged **[Unverified]**.

Verification levels used in this report:

- **[DOC]** copied from official documentation source (gemmi `docs/*.rst` at git tag `v0.7.5`, which is the source of gemmi.readthedocs.io; scipy `_ckdtree.pyx` docstrings at tag `v1.18.1`; numpy docs through Context7).
- **[SRC]** read from library source code at the release tag (binding signatures, C++ behaviour).
- **[DISK]** observed in files on this machine (read-only).
- **[RUN]** executed in this run (only scipy/numpy; gemmi is not installed anywhere on this machine and nothing was installed, so **no gemmi snippet was executed**).

---

## 0. Decisions this report supports

| # | Decision | Basis |
|---|---|---|
| D1 | Pin `gemmi>=0.7.5,<0.8`. Latest on PyPI is 0.7.5 (2026-03-02). | §1 |
| D2 | **gemmi has no cp315 wheel** (PyPI and conda-forge). On Python 3.15 `pip/uv` falls back to an sdist build that needs a C++17 compiler + CMake. Every other deploy dependency has cp315 wheels. So the wheel-only range is **3.12 – 3.14**; `requires-python = ">=3.12,<3.16"` is resolvable by metadata but 3.15 is not installable without a compiler. Run the shipped server on 3.14 (or 3.12/3.13). | §1, §10, §11 |
| D3 | Read poses with `gemmi.read_structure(path)` then `st.setup_entities()`; use `Residue.subchain` (label_asym_id), `Residue.label_seq` (label_seq_id, may be `None`), `Chain.name` (auth_asym_id), `Residue.seqid.num/.icode` (auth). | §2, §3 |
| D4 | Heavy-atom filter: `atom.is_hydrogen()` (true for H and D). | §3 |
| D5 | Do the distance work in **numpy + scipy `cKDTree`** on plain coordinate arrays, not with gemmi `NeighborSearch`/`ContactSearch`. A KD-tree built without `boxsize` has no notion of symmetry, so symmetry mates can never be counted. | §6, §9 |
| D6 | If gemmi `NeighborSearch` is ever used on experimental (crystal) structures, pass a non-crystal cell (`gemmi.UnitCell()`), do not rely on `image_idx == 0` alone. | §6 |
| D7 | Covalent closures: read `st.connections` (or the `_struct_conn.` table through `block.find`, never through loop-only access). In Protenix output **every link is `covale`**, including disulfides, so classify by atom names/elements (`SG`–`SG`), not by `ConnectionType.Disulf`. | §4, §5 |
| D8 | In Protenix output the cyclic peptide can be split over several polymer chains **and** several single-residue non-polymer chains that are tied together only by `_struct_conn`. "Peptide residue" must be defined through connectivity, not through one chain id. | §5 |
| D9 | `pdbx_leaving_atom_flag` is not exposed by `gemmi.ChemComp`; read it from the raw CIF table `_chem_comp_atom.`. Build the compact CCD index offline (research path) and ship only a small JSON. | §8 |
| D10 | Residue-pair minimum distance recipe: `sparse_distance_matrix(..., output_type="ndarray")` + sort + `np.minimum.reduceat` (or `np.minimum.at` on a dense residue×residue matrix). Cutoff is inclusive (`<= 8.0`). Executed and checked against brute force. | §9 |
| D11 | Context7's synthesized "APIDOC" blocks for gemmi are partly wrong (see §12). Trust the rst text and the binding source, not those blocks. | §12 |

---

## 1. gemmi version and wheels (PyPI today)

Source: `https://pypi.org/pypi/gemmi/json` (PyPI's own JSON for the project page `https://pypi.org/project/gemmi/`), fetched 2026-12-07.

- Latest release: **0.7.5**, uploaded 2026-03-02. `requires_python: >=3.9`. `requires_dist: []` (no hard dependency, numpy included).
- Release history: 0.7.0 (2024-11-30), 0.7.1 (2025-03-24), 0.7.3 (2025-07-05), 0.7.4 (2025-11-23, first with cp314), 0.7.5 (2026-03-02).
- GitHub latest release tag is also `v0.7.5` (`https://api.github.com/repos/project-gemmi/gemmi/releases/latest`); `master` is `0.7.6-dev` (`include/gemmi/version.hpp` on master), last commits 2026-11-26. No release with 3.15 wheels exists.

Wheel tags of 0.7.5 (from the file list):

| Python tag | win_amd64 | manylinux x86_64 (`manylinux_2_27_x86_64.manylinux_2_28_x86_64`) | manylinux aarch64 | musllinux x86_64/aarch64 | macOS x86_64 / arm64 |
|---|---|---|---|---|---|
| cp39 | yes | yes | yes | no | 10.14 / 11.0 |
| cp310 | yes | yes | yes | no | 10.14 / 11.0 |
| cp311 | yes | yes | yes | yes | 10.14 / 11.0 |
| cp312 | yes | yes | yes | yes | 10.14 / 11.0 |
| cp313 | yes | yes | yes | yes | 10.14 / 11.0 |
| cp314 | yes | yes | yes | yes | 10.15 / 11.0 |
| cp314t (free-threaded) | yes | yes | yes | yes | 10.15 / 11.0 |
| **cp315** | **no** | **no** | **no** | **no** | **no** |

- No `abi3` wheel, no win32, no win_arm64. sdist `gemmi-0.7.5.tar.gz` (1.5 MB) exists.
- Sizes: cp314 win_amd64 wheel 2.33 MB; cp314 manylinux x86_64 wheel 2.98 MB.
- conda-forge (`https://api.anaconda.org/package/conda-forge/gemmi`): latest 0.7.5, builds py310–py314 only (linux-64, linux-aarch64, linux-ppc64le, osx-64, osx-arm64, win-64). No py315.
- Build from source (docs/install.rst at v0.7.5): if no wheel matches, pip compiles from source; this "requires a C++ compiler that supports C++17" (gemmi docs/install.rst). Build backend is `scikit-build-core` with `nanobind >=2.4` (`pyproject.toml` at v0.7.5).
- Python 3.15 status: released 2026-10-09, latest 3.15.2 (`https://endoflife.date/api/python.json`).

**[Unverified]** whether gemmi 0.7.5 actually compiles on CPython 3.15 (nanobind compatibility) — not tried.

---

## 2. Reading an mmCIF model into a `Structure`

### 2.1 Signatures [SRC]
`python/read.cpp` at v0.7.5 (`https://raw.githubusercontent.com/project-gemmi/gemmi/v0.7.5/python/read.cpp`):

```text
gemmi.read_structure(path, merge_chain_parts=True, format=CoorFormat.Unknown, save_doc=None) -> Structure
gemmi.read_structure_string(str|bytes, merge_chain_parts=True, format=CoorFormat.Unknown, save_doc=None)
gemmi.make_structure_from_block(block) -> Structure          # "Takes mmCIF block and returns Structure."
gemmi.read_pdb(filename, max_line_length=0, check_non_ascii=False, ignore_ter=False, split_chain_on_ter=False)
```

Note: `max_line_length` / `split_chain_on_ter` belong to `read_pdb*`, **not** to `read_structure` (Context7 states otherwise; see §12).

### 2.2 Documented usage [DOC] (`docs/mol.rst`, sections "Reading any files", "PDBx/mmCIF format › Reading")

```python
>>> st = gemmi.read_structure(path)
>>> print('Model count:', len(st))
>>> try:
...     st = gemmi.read_structure(path)
... except (RuntimeError, IOError) as e:
...     print(f'Oops. {e}')
>>> st = gemmi.read_structure(path, format=gemmi.CoorFormat.Detect)
>>> cif_block = gemmi.cif.read(mmcif_path)[0]
>>> structure = gemmi.make_structure_from_block(cif_block)
```

Facts from the same section:

- `.gz` files are decompressed on the fly.
- `CoorFormat.Unknown` (default) guesses by file extension; `CoorFormat.Detect` guesses by content; also `Pdb`, `Mmcif`, `Mmjson`, `ChemComp`.
- Python `read_structure()` merges same-named chain parts by default; pass `merge_chain_parts=False` to keep the file order. [SRC] the merge is done only inside the `read_structure*` wrappers, so `make_structure_from_block()` does **not** merge; call `st.merge_chain_parts()` yourself if you use the two-stage path.
- The docs carry a warning to call `st.setup_entities()` after reading, because files that are not fully annotated otherwise behave inconsistently in functions that depend on subchains and entities.

### 2.3 What the mmCIF reader requires [SRC] (`src/mmcif.cpp` at v0.7.5, `read_atom_sites`)

`_atom_site.` table is looked up with these tags; those without `?` are mandatory (if one is missing the table is empty and no atoms are read):

```text
id, ?group_PDB, type_symbol, ?label_atom_id, label_alt_id, ?label_comp_id, label_asym_id,
?label_entity_id, ?label_seq_id, ?pdbx_PDB_ins_code, Cartn_x, Cartn_y, Cartn_z, ?occupancy,
?B_iso_or_equiv, ?pdbx_formal_charge, ?auth_seq_id, ?auth_comp_id, ?auth_asym_id, ?auth_atom_id,
?pdbx_PDB_model_num, ?calc_flag, ?pdbx_tls_group_id, ?ccp4_deuterium_fraction
```

- Chain name = `auth_asym_id` if present, else `label_asym_id`. Residue name and atom name = auth if present, else label. Sequence id = `auth_seq_id` if present, else `label_seq_id`.
- `Residue.subchain` = `label_asym_id`; `Residue.label_seq` = `label_seq_id` when it is not null; `Residue.entity_id` = `label_entity_id`.
- Occupancy stays at its default when the column is absent; `atom.b_iso` comes from `B_iso_or_equiv` (in Protenix files this column carries the per-atom confidence value, see §5).
- Model: a new `Model` per distinct `pdbx_PDB_model_num`; one model if the column is absent.
- After atoms: entities are read from `_entity.`, `_entity_poly.`, `_entity_poly_seq.`, `_struct_asym.` (if `_struct_asym` is absent, entity→subchain links are derived from `label_entity_id` of the atoms), then `fill_residue_entity_type(st)`, `st.setup_cell_images()`, then helices/sheets, `_struct_conn` (§4), cis-peptides, assemblies.
- Cell: `impl::set_cell_from_mmcif(block, st.cell)`; with no `_cell.` category the cell keeps its default `a=b=c=1.0` (`include/gemmi/unitcell.hpp` line 138) and `UnitCell.is_crystal()` is `a != 1.0 && frac.mat[0][0] != 1.0`, i.e. **False**.

### 2.4 Options that matter for predicted models

| Concern | API | Level |
|---|---|---|
| Unknown extension | `format=gemmi.CoorFormat.Detect` or `gemmi.CoorFormat.Mmcif` | DOC |
| Keep the parsed CIF for raw categories without parsing twice | `save_doc=` argument exists (type `cif.Document`) | SRC for the signature; behaviour **[Unverified]**. Safe alternative: `doc = gemmi.cif.read(path); st = gemmi.make_structure_from_block(doc[0])` (DOC). |
| Exceptions | `RuntimeError`, `IOError` | DOC |
| Missing entity info | `st.setup_entities()` | DOC |
| 5-character CCD codes (e.g. `A1C8P`, present in our files) | stored as full strings; `shorten_ccd_codes()` / `restore_full_ccd_codes()` only if a 3-char alias is needed | DOC ("Long monomer names") |
| Drop H / altlocs / waters in memory | `st.remove_hydrogens()`, `st.remove_alternative_conformations()`, `st.remove_waters()`, `st.remove_ligands_and_waters()`, `st.remove_empty_chains()` | SRC (bindings in `python/mol.cpp`) |

---

## 3. Hierarchy and attributes

### 3.1 Iteration [DOC] (`docs/mol.rst`, top example and "Model")

```python
for model in st:
    for chain in model:
        for residue in chain:
            for atom in residue:
                ...
# or, flat, giving chain/residue/atom triples:
for cra in model.all():
    cra.chain, cra.residue, cra.atom
```

`st[0]` is the first model; `len(st)` the model count; `model.num` the model number; `model['A']` a chain by name; `chain[0]` a residue by index; `chain['1']` a `ResidueGroup` by sequence id; `len(chain)`; `residue[0]` atom by index; `residue['CA']` an `AtomGroup`; `'CB' in residue`.

### 3.2 Attribute map

| Quantity | gemmi Python | Source |
|---|---|---|
| auth chain (`auth_asym_id`) | `chain.name` | DOC "Chain" |
| label chain (`label_asym_id`) | `residue.subchain` | DOC "Residue" |
| `label_seq_id` | `residue.label_seq` → `int` or `None` | DOC "Residue"; `None` case from `tests/test_mol.py` lines 163–172 and `python/meta.h` (optional caster) |
| auth seq number | `residue.seqid.num` → `int` or `None` | DOC; same test |
| insertion code | `residue.seqid.icode` → one character, `' '` = none | DOC |
| residue name | `residue.name` | DOC |
| entity id | `residue.entity_id` | SRC `python/mol.cpp` line 458 |
| entity type | `residue.entity_type` ∈ `gemmi.EntityType.{Unknown, Polymer, NonPolymer, Branched, Water}` | DOC lists four; `Branched` from SRC `python/meta.cpp` lines 96–101 |
| ATOM/HETATM | `residue.het_flag` ∈ `'A'`, `'H'`, `'\0'` | DOC |
| water test | `residue.is_water()` (HOH, WAT, H2O, DOD) | DOC |
| polymer type of an entity | `st.get_entity(subchain).polymer_type` ∈ `gemmi.PolymerType.{PeptideL, PeptideD, Dna, Rna, DnaRnaHybrid, SaccharideD, SaccharideL, Pna, CyclicPseudoPeptide, Other, Unknown}` | DOC + SRC `python/meta.cpp` |
| entity sequence | `entity.full_sequence` (list of names; microheterogeneity comma-joined), `entity.subchains`, `entity.entity_type`, `entity.name` | DOC "Entity", "Sequence" |
| chain parts | `chain.get_polymer()`, `chain.get_ligands()`, `chain.get_waters()`, `chain.whole()`, `chain.subchains()`, `model.subchains()`, `model.get_subchain(name)`, `span.subchain_id()` | DOC |
| label↔auth conversion on a span | `ResidueSpan.label_seq_id_to_auth`, `ResidueSpan.auth_seq_id_to_label` exist | SRC only (signatures not read) **[Unverified]** |
| atom name | `atom.name` | DOC "Atom" |
| element | `atom.element` (`gemmi.Element`); `.name`, `.atomic_number`, `.weight`, `.covalent_r`, `.vdw_r`, `.is_metal`, `.is_hydrogen` (property) | DOC "Elements"; SRC `python/elem.cpp` lines 106–117 |
| hydrogen/deuterium test | `atom.is_hydrogen()` (method) — true for both H and D | DOC "Atom"; SRC `include/gemmi/elem.hpp` line 27: `el == El::H || el == El::D` |
| altloc | `atom.altloc` (one char, `'\x00'` when none); `atom.has_altloc()` | DOC |
| occupancy | `atom.occ` | DOC |
| B / confidence column | `atom.b_iso` | DOC |
| serial (`_atom_site.id`) | `atom.serial` | DOC |
| formal charge | `atom.charge` | DOC |
| position | `atom.pos` → `gemmi.Position` with `.x .y .z`, `pos[i]`, `pos.tolist()` → `[x, y, z]`, `pos.dist(other)` | DOC + SRC `python/unitcell.cpp` lines 104–135, 201–206 |

Doctest lines copied from `docs/mol.rst`:

```python
>>> residue.seqid.num, residue.seqid.icode
(2, ' ')
>>> residue.subchain
'B'
>>> residue.label_seq
2
>>> residue.entity_type
EntityType.Polymer
>>> residue.het_flag
'A'
>>> atom.element
gemmi.Element('C')
>>> atom.pos
<gemmi.Position(-9.498, 10.028, 12.461)>
>>> atom.occ
1.0
>>> atom.altloc
'\x00'
>>> atom.has_altloc()
False
>>> atom.is_hydrogen()
False
```

Altloc handling: `residue.first_conformer()` iterates atoms of one conformer; `chain.first_conformer()` / `span.first_conformer()` iterate residues of the main conformer (DOC).

Back-reference caveat (DOC): an `Atom` has no pointer to its residue; build `lookup = {x.atom: x for x in model.all()}` or keep CRA triples.

### 3.3 Coordinates as numpy

No per-atom numpy accessor is documented on `Atom`. Two routes:

1. **Loop** (composed from the verified attributes above; not executed):

```python
import numpy as np
xyz, res_index, meta = [], [], []
for chain in st[0]:
    for ri, res in enumerate(chain):
        for atom in res:
            if atom.is_hydrogen():
                continue
            xyz.append((atom.pos.x, atom.pos.y, atom.pos.z))
            ...
xyz = np.asarray(xyz, dtype=np.float64)        # (N, 3)
```

2. **`gemmi.FlatStructure(st)`** [DOC "Flat Structure Representation"; SRC `python/small.cpp` lines 100–200, `include/gemmi/flat.hpp`]: numpy views `pos` (N,3 float64), `occ` and `b_iso` (float32), `charge`, `model_num`, `serials`, `altlocs`, `het_flags`, `elements` (uint8), `entity_type` (uint8), `resnums`, `icodes`, and string arrays `atom_names`, `residue_names`, `chain_ids`, `subchains`, `entity_ids` (8-byte fields; `strings_as_numbers=False` gives `S8`). `FlatAtom` has **no `label_seq` field** and names are limited to 8 bytes. It is recent API. Recommendation: use the loop; treat FlatStructure as optional. **[Unverified]** FlatStructure behaviour by execution.

### 3.4 `setup_entities()` and `assign_label_seq_id()` [DOC "Entity"]

`st.setup_entities()` runs, in order:

1. `add_entity_types()` — sets `Residue.entity_type` where it is not set, by heuristics (residue kind, ATOM/HETATM, distances between consecutive residues, numbering gaps). `st.add_entity_types(overwrite=True)` discards existing values.
2. `assign_subchains()` — names subchains in chains that lack them: chain name + `x` + part id, e.g. `Axp` (polymer), `Ax0`, `Ax1` (ligands), `Axw` (water). Binding: `assign_subchains(force=False, fail_if_unknown=True)` [SRC].
3. `ensure_entities()` — links every subchain to an `Entity`, creating entities if needed.
4. `deduplicate_entities()` — polymers with identical SEQRES sequence share one entity.

`st.assign_label_seq_id(force=False)` [signature SRC `python/align.cpp` line 101]: aligns model sequence to the entity's full sequence and sets `Residue.label_seq`; the docs state it does nothing if `label_seq` is already set or if the full sequence is unknown. Consequence: for a file with neither `label_seq_id` nor `_entity_poly_seq`, `residue.label_seq` stays `None`, and our code must fall back to a positional index within the polymer span.

When the file has full entity annotation (Protenix output does, §5), entity types come from `_entity.type` through `fill_residue_entity_type` [SRC], and `setup_entities()` only fills gaps. **[Unverified]** by execution that `setup_entities()` leaves Protenix-provided `subchain`/`entity_type` unchanged.

---

## 4. Connections (`_struct_conn`)

[DOC "Connection" in `docs/mol.rst`]

```python
>>> st.connections[0]
<gemmi.Connection disulf1  A/CYS 4/SG - A/CYS 10/SG>
>>> st.connections[0].type
ConnectionType.Disulf
>>> st.connections[0].name
'disulf1'
>>> st.connections[2].partner2
<gemmi.AtomAddress A/ALA 2/N>
>>> st.connections[2].asu
Asu.Same
>>> st.connections[-1].reported_distance
2.22
>>> pos1 = st[0].find_cra(con.partner1).atom.pos
>>> addr1 = gemmi.AtomAddress(chain='B', seqid=gemmi.SeqId('4'), resname='CYS', atom='SG')
>>> st.find_connection(addr1, addr2)
```

- `Structure.connections` corresponds to `_struct_conn` (mmCIF) or LINK/SSBOND (PDB).
- `Connection` fields: `name` (`_struct_conn.id`), `type`, `link_id`, `asu`, `partner1`, `partner2`, `reported_distance`.
- `ConnectionType` values in the binding [SRC `python/meta.cpp` 134–139]: `Covale`, `Disulf`, `Hydrog`, `MetalC`, `Unknown` (the docs text says "None" for the last one; the binding name is `Unknown`). String mapping [SRC `include/gemmi/enumstr.hpp`]: `covale`, `disulf`, `hydrog`, `metalc`; anything else (e.g. `covale_base`) → `Unknown`.
- `AtomAddress` fields: `chain_name`, `res_id` (`.name`, `.seqid.num`, `.seqid.icode`, `.segment`), `atom_name`, `altloc` [SRC `python/meta.cpp` 58–68].
- Reader behaviour [SRC `read_connectivity` in `src/mmcif.cpp`]: required tags are `id`, `conn_type_id`, `ptnr{1,2}_label_comp_id`, `ptnr{1,2}_label_atom_id`. If `ptnrN_auth_asym_id` + `ptnrN_auth_seq_id` are present they are used; otherwise `ptnrN_label_asym_id` + `ptnrN_label_seq_id` are resolved against the first model (subchain name + `label_seq`) to fill the auth chain name and seqid. If neither pair exists the reader throws.
- The reader uses `block.find(...)`, so it handles `_struct_conn` written either as a loop or as key-value pairs.
- `model.find_cra(address)` returns a `CRA`; its `.atom` can be `None` (`CRA` members accept none, SRC). The name of the second boolean parameter of `find_cra` was not read **[Unverified]**.

Do predicted-model CIFs have `_struct_conn`? For the Protenix outputs on disk: **yes, all 1425 files** (§5). For other predictors: not checked **[Unverified]**.

---

## 5. What Protenix output CIFs actually look like [DISK]

Files: `data/raw/PRETZEL/cofold_outputs/protenix/<name>/seed_101/predictions/<name>_sample_{0..4}.cif` (1425 `.cif`, 285 targets × 5 samples). Writer code: `refgitrepos/Protenix-2.0.0/protenix/data/utils.py`, class `CIFWriter` (lines 583–816), which matches the layout seen.

Layout of `10SB_D_seq_Protenix_sample_0.cif`:

```text
data_10SB_D_seq_Protenix_sample_0_predicted_by_protenix
_entry.id   10SB_D_seq_Protenix
loop_ _chem_comp.{id,type,mon_nstd_flag,name,pdbx_synonyms,formula,formula_weight}
loop_ _entity.{id,pdbx_description,type}          # "polymer" / "non-polymer"
loop_ _entity_poly.{entity_id,pdbx_strand_id,type}
loop_ _entity_poly_seq.{entity_id,hetero,mon_id,num}
loop_ _struct_conn.{id,conn_type_id,pdbx_value_order,ptnr1_label_asym_id,ptnr2_label_asym_id,
                    ptnr1_label_comp_id,ptnr2_label_comp_id,ptnr1_label_seq_id,ptnr2_label_seq_id,
                    ptnr1_label_atom_id,ptnr2_label_atom_id,pdbx_ptnr1_PDB_ins_code,pdbx_ptnr2_PDB_ins_code}
loop_ _atom_site.{group_PDB,type_symbol,label_atom_id,label_alt_id,label_comp_id,label_asym_id,
                  label_entity_id,label_seq_id,pdbx_PDB_ins_code,auth_seq_id,auth_comp_id,auth_asym_id,
                  auth_atom_id,B_iso_or_equiv,Cartn_x,Cartn_y,Cartn_z,pdbx_PDB_model_num,id,occupancy}
```

Example rows:

```text
ATOM   N N   . ALA   H 1 1   . 1   ALA   H N   78.54 16.63379      4.0004015    17.8651       1 1    1.0
HETATM C CA  . GOA   F 8 1   . 1   GOA   F CA  68.85 21.311615     1.1059284    6.3059893     1 2404 1.0
1  covale sing H H ALA   2RA   1 2 C   N   . .
4  covale sing H B ALA   SIN   1 1 N   C1  . .
9  covale sing I E FTR   A1C8P 1 1 NE1 C19 . .
```

Counts over all 1425 files / the 285 `sample_0` files:

| Observation | Value |
|---|---|
| files containing `_struct_conn.` | 1425 / 1425 |
| files containing `_cell.` | 0 |
| files containing `_symmetry.` or `_space_group` | 0 |
| `sample_0` files where `_struct_conn` is **key-value pairs, not a loop** (single link) | 45 / 285 |
| `conn_type_id` values (240 loop-form files) | `covale` 1427; **no `disulf`** |
| CYS–CYS `SG`–`SG` links, same chain, non-adjacent | 81 (all typed `covale`) |
| same-chain non-adjacent `N`–`C` links (head-to-tail closure) | 21 (+ `N`–`CE` 10, `CE`–`CE` 10, others) |
| same-chain adjacent `C`–`N` links (ordinary peptide bonds written for non-standard residues) | 768 |
| inter-chain links (peptide chain ↔ single-residue non-polymer chain, e.g. `SG`–`CH3` 38, `N`–`C` 122, `C`–`N` 130) | many |
| `label_alt_id` | always `.` (974 527 atom rows) |
| `pdbx_PDB_ins_code` | always `.` |
| `label_seq_id` equal to `.` | 0 (non-polymers carry `1`) |
| `label_asym_id` ≠ `auth_asym_id` | 0 |
| `label_seq_id` ≠ `auth_seq_id` | 0 |
| elements present | C, N, O, S, F, Cl, P, Fe — **no H** |
| models per file | `pdbx_PDB_model_num` = 1 |
| `B_iso_or_equiv` | per-atom confidence-like value (e.g. 78.54), `occupancy` 1.0 |

Consequences:

1. No unit cell → `st.cell.is_crystal()` is False → gemmi neighbour search runs non-periodic with no images (§6).
2. Disulfides and head-to-tail closures are present in `_struct_conn` but all typed `covale`. Classify by partner atoms: `SG`–`SG` (both sulfur) = disulfide; backbone `N`–`C` between non-adjacent residues = head-to-tail; everything else = side-chain / staple / linker.
3. Ordinary sequential peptide bonds involving non-standard residues also appear in `_struct_conn`; they must be filtered out (same chain, `C`→`N`, `label_seq` differing by 1) before calling something a "closure".
4. A cyclic peptide can be written as several polymer chains (`H`: ALA-2RA; `I`: FTR-PRO-THR-0A1) plus single-residue non-polymer chains (`B` SIN, `C` A1CHA, `D` 3WX, `E` A1C8P, `F` GOA) joined by `_struct_conn`. The receptor is chain `A`. Peptide membership therefore needs a graph walk over `st.connections`, or an explicit chain list from the caller.
5. Single-link files use key-value `_struct_conn`; any raw access must use `block.find(...)` / `find_mmcif_category`, never `find_loop`.

**[Unverified]** which Protenix version produced these PRETZEL outputs, and that the user's own Protenix-v2 runs give the same layout (the 2.0.0 writer code is consistent with it).

---

## 6. `NeighborSearch`, `ContactSearch` and symmetry images

### 6.1 Usage [DOC `docs/analysis.rst`]

```python
>>> ns = gemmi.NeighborSearch(st[0], st.cell, 5).populate(include_h=False)
>>> ns = gemmi.NeighborSearch(st[0], st.cell, 5)
>>> for n_ch, chain in enumerate(st[0]):
...     for n_res, res in enumerate(chain):
...         for n_atom, atom in enumerate(res):
...             if not atom.is_hydrogen():
...                 ns.add_atom(atom, n_ch, n_res, n_atom)
>>> marks = ns.find_neighbors(ref_atom, min_dist=0.1, max_dist=3)
>>> marks = ns.find_atoms(point, '\0', radius=3)
>>> ns.find_nearest_atom(point)
>>> mark.image_idx
>>> mark.chain_idx, mark.residue_idx, mark.atom_idx
>>> cra = mark.to_cra(st[0])

>>> cs = gemmi.ContactSearch(4.0)
>>> cs.ignore = gemmi.ContactSearch.Ignore.AdjacentResidues
>>> cs.min_occupancy = 0.01
>>> cs.twice
False
>>> results = cs.find_contacts(ns)
>>> results[0].partner1        # CRA
>>> results[0].partner2        # CRA
>>> results[0].image_idx
>>> results[0].dist
```

Binding signatures [SRC `python/search.cpp`]: `NeighborSearch(model, cell, max_radius)`, `NeighborSearch(st, max_radius, model_index=0)`, `populate(include_h=True)`, `add_chain(chain, include_h=True)`, `add_atom(atom, n_ch, n_res, n_atom)`, `find_atoms(pos, alt='\0', *, min_dist=0, radius=0)`, `find_neighbors(atom, min_dist=0, max_dist=0)`, `find_nearest_atom(pos, radius=inf)`. `ContactSearch(radius)` with `search_radius`, `ignore`, `twice`, `special_pos_cutoff_sq`, `min_occupancy`, `setup_atomic_radii(a, b)`, `get_radius`, `set_radius`, `find_contacts(ns)`. `Ignore` values: `Nothing`, `SameResidue`, `AdjacentResidues`, `SameChain`, `SameAsu`. `Result`: `partner1`, `partner2`, `image_idx`, `dist`.

Documented behaviour: handles crystallographic symmetry and strict NCS; atoms from different conformers are not neighbours; `find_neighbors` respects the reference atom's altloc; search radius may exceed the constructor radius at a speed cost; radii well below 4 Å or well above 10 Å are inefficient.

### 6.2 Structures with no unit cell [DOC + SRC]

- DOC: the implementation works for crystal and non-crystal systems; when there is no unit cell the model's bounding box is used.
- SRC `include/gemmi/neighbor.hpp` at v0.7.5, `set_bounding_cell`: `use_pbc = cell.is_crystal()`. If false, the grid cell is the bounding box of the model (+0.01 margin) and the only extra images added are **strict-NCS** transforms obtained from `cell.get_ncs_transforms()`. `add_atom` stores the mark at `atom.pos` unchanged for non-crystals, and `for_each_cell` clips to the box instead of wrapping.
- Therefore, for a file with no `_cell` (all Protenix outputs) and no `_struct_ncs_oper`, **no symmetry or periodic image is ever generated**; every `image_idx` is 0.

### 6.3 Structures that do have a cell (experimental references)

- With a crystal cell, `NeighborSearch` returns symmetry images (DOC), with `mark.image_idx` = index of the symmetry operation, 0 for identity.
- SRC caveat: for crystals the identity-operation mark is stored at the position wrapped into the unit cell and distances are evaluated under periodic boundary conditions. So a pure lattice-translation neighbour carries `image_idx == 0`. Filtering on `image_idx == 0` therefore does not by itself exclude translated copies. The docs describe `image_idx` as 0 when both atoms are in the same unit. **[Unverified]** by execution on a P1 or tightly packed crystal whether `image_idx == 0` contacts can include lattice translations.
- Safe pattern, from the source logic: build the search with a non-crystal cell so `use_pbc` is False and no images exist:

```python
ns = gemmi.NeighborSearch(st[0], gemmi.UnitCell(), 8.0).populate(include_h=False)   # not executed
```

  A default-constructed `UnitCell` has `a == 1.0`, so `is_crystal()` is False and it has no NCS images. **[Unverified]** by execution.
- Simplest guarantee: do not use gemmi for distances at all; use §9.

---

## 7. Raw CIF access with `gemmi.cif`

[DOC `docs/cif.rst`]

```python
from gemmi import cif
doc = cif.read_file('components.cif')          # .gz is decompressed on the fly
doc = cif.read('components.cif')               # same, also reads mmJSON
doc = cif.read_string('data_this _is valid _cif content')
block = cif.read("../tests/1pfe.cif.gz").sole_block()
block.name
block.find_pair('_cell.length_a')              # ('_cell.length_a', '39.374') or None
block.find_value('_cell.length_b')             # raw string or None; also finds a single-row loop value
block.find_values('_atom_site.Cartn_x')        # Column over loop or pair; bool() tells if found
block.find('_entity_poly_seq.', ['entity_id', 'num', 'mon_id'])    # Table; nil if a required tag is absent
block.find('_entity_poly_seq.', ['entity_id', '?num', '?bleh'])    # '?' marks optional (not allowed on the first tag)
table.has_column(i); table.width(); len(table); table.loop; table.tags
for row in table: row[0]; row.str(2); row.has(2); row['mon_id']; row.get(2); row.row_index
table.find_row('2'); table.column(0); table.find_column('mon_id')
block.get_mmcif_category_names()
block.find_mmcif_category('_entry.')
block.get_mmcif_category('_software', raw=True)   # dict of lists; without raw, '?' -> None and '.' -> False
```

Value handling (DOC): the DOM stores **raw strings including quotes**. Convert with:

```python
>>> cif.as_number('123')
123.0
>>> cif.as_int('123')
123
>>> cif.quote('two words')
"'two words'"
>>> cif.as_string(_)
'two words'
>>> column[7]
"'H2 O'"
>>> column.str(7)
'H2 O'
```

Also `cif.as_char`, `cif.is_null` (`?` or `.`); `as_number` gives NaN for `?`/`.`. `row[i]` and `column[i]` are raw; `row.str(i)` / `column.str(i)` are unquoted. Atom names such as `O5'` are quoted in files, so always use `.str()` for names and `_chem_comp.type` (which is `"L-PEPTIDE LINKING"` with quotes in the raw value).

Loop vs pair (DOC warning): never assume a category is a loop. `block.find(...)`, `find_values`, `find_mmcif_category` work for both. Our Protenix files prove the point (§5, 45 key-value `_struct_conn`).

Raw `_struct_conn` read that works for both forms (composed; not executed):

```python
t = block.find('_struct_conn.', ['id', 'conn_type_id',
                                 'ptnr1_label_asym_id', 'ptnr1_label_comp_id', 'ptnr1_label_seq_id', 'ptnr1_label_atom_id',
                                 'ptnr2_label_asym_id', 'ptnr2_label_comp_id', 'ptnr2_label_seq_id', 'ptnr2_label_atom_id'])
links = [tuple(row.str(i) for i in range(len(row))) for row in t]
```

---

## 8. Chemical Component Dictionary and `pdbx_leaving_atom_flag`

Local file [DISK]: `data/raw/wwPDB/components.cif.gz`, 121 334 637 bytes. One `data_<ID>` block per component. `data_ALA` shows:

```text
_chem_comp.id                                    ALA
_chem_comp.type                                  "L-PEPTIDE LINKING"
_chem_comp.mon_nstd_parent_comp_id               ?
_chem_comp.one_letter_code                       A
loop_
_chem_comp_atom.comp_id
_chem_comp_atom.atom_id
_chem_comp_atom.alt_atom_id
_chem_comp_atom.type_symbol
_chem_comp_atom.charge
_chem_comp_atom.pdbx_align
_chem_comp_atom.pdbx_aromatic_flag
_chem_comp_atom.pdbx_leaving_atom_flag
_chem_comp_atom.pdbx_stereo_config
_chem_comp_atom.pdbx_backbone_atom_flag
_chem_comp_atom.pdbx_n_terminal_atom_flag
_chem_comp_atom.pdbx_c_terminal_atom_flag
... model_Cartn_{x,y,z}, pdbx_model_Cartn_{x,y,z}_ideal, pdbx_component_atom_id, pdbx_component_comp_id, pdbx_ordinal
ALA N   N   N 0 1 N N N Y Y N ...
ALA OXT OXT O 0 1 N Y N Y N Y ...
ALA H2  HN2 H 0 1 N Y N Y Y N ...
ALA HXT HXT H 0 1 N Y N Y N Y ...
loop_ _chem_comp_bond.{comp_id,atom_id_1,atom_id_2,value_order,pdbx_aromatic_flag,pdbx_stereo_config,pdbx_ordinal}
```

So for ALA the leaving atoms are `OXT`, `H2`, `HXT` (flag `Y`).

gemmi API [DOC `docs/cif.rst` "Chemical Component Dictionary", `docs/chemistry.rst`]:

```python
>>> cif.read('components.cif')
<gemmi.cif.Document with ... blocks (000, 001, 002...)>
>>> _.find_block('MSE')
<gemmi.cif.Block MSE>
>>> _.find('_chem_comp_atom.', ['atom_id', 'type_symbol'])
<gemmi.cif.Table 20 x 2>
>>> [':'.join(a) for a in _ if a[1] != 'H']
['N:N', 'CA:C', 'C:C', 'O:O', 'OXT:O', 'CB:C', 'CG:C', 'SE:SE', 'CE:C']
>>> block = ccd['X12']
>>> so3 = gemmi.make_chemcomp_from_block(block)
```

- `gemmi.ChemComp` (from `make_chemcomp_from_block`) exposes atoms with `id`, `el`, `charge`, `chem_type`, `is_hydrogen()` and bonds, but **no leaving-atom flag**: the string "leaving" does not occur in `include/gemmi/chemcomp.hpp` or `python/chemcomp.cpp` at v0.7.5 [SRC]. Use the raw table.
- The docs call `ChemComp` "not fully documented yet".

Compact index recipe (composed from the verified calls; **not executed**):

```python
from gemmi import cif
import json, gzip

def build_ccd_index(path, wanted=None):
    doc = cif.read(path)                       # whole DOM in memory
    out = {}
    for block in doc:
        if wanted is not None and block.name not in wanted:
            continue
        t = block.find('_chem_comp_atom.', ['atom_id', 'type_symbol', '?pdbx_leaving_atom_flag'])
        has_flag = t.has_column(2)
        heavy, leaving = [], []
        for row in t:
            el = row.str(1).upper()
            if el in ('H', 'D'):
                continue
            name = row.str(0)                  # unquoted, e.g. O5'
            heavy.append(name)
            if has_flag and row[2] == 'Y':
                leaving.append(name)
        ctype = block.find_value('_chem_comp.type')
        parent = block.find_value('_chem_comp.mon_nstd_parent_comp_id')
        out[block.name] = {
            'type': cif.as_string(ctype) if ctype else None,
            'parent': None if (parent is None or cif.is_null(parent)) else cif.as_string(parent),
            'heavy': heavy,
            'leaving': leaving,
        }
    return out
# json.dump(index, gzip.open('ccd_index.json.gz', 'wt'), separators=(',', ':'))
```

Points to respect:

- `_chem_comp_atom` is "usually a table, but not always" (gemmi docs, Column section): single-atom components are key-value pairs. `block.find` handles both.
- Deploy path: ship only the compact JSON (all components, or the subset seen in training plus the 20 standard residues with a documented fallback for unknown components). The 121 MB source stays in `data/raw` untouched.

**[Unverified]** memory and time to load the full `components.cif.gz` DOM with `cif.read`; size of the resulting compact JSON; number of components lacking `pdbx_leaving_atom_flag`.

---

## 9. scipy `cKDTree` and the residue-pair minimum-distance recipe

### 9.1 API facts [DOC: `scipy/spatial/_ckdtree.pyx` at tag v1.18.1, `https://raw.githubusercontent.com/scipy/scipy/v1.18.1/scipy/spatial/_ckdtree.pyx`; also Context7 `/scipy/scipy`]

- Constructor: `cKDTree(data, leafsize=16, compact_nodes=True, copy_data=False, balanced_tree=True, boxsize=None)`. The class docstring notes `cKDTree` is functionally identical to `KDTree` since SciPy 1.6 and recommends `KDTree` for new code. Periodicity exists only when `boxsize` is given; with the default `None` the plain Minkowski distance classes are used (`sparse_distances.cxx`: `self->raw_boxsize_data == NULL` branch). No symmetry concept exists.
- `query(x, k=1, eps=0.0, p=2.0, distance_upper_bound=np.inf, workers=1)` → `(d, i)`. Missing neighbours are reported as infinite distance and index `self.n`.
- `query_ball_tree(other, r, p=2.0, eps=0.0)` → list of lists; `results[i]` holds indices in `other.data` within `r` of `self.data[i]`. No distances returned.
- `sparse_distance_matrix(other, max_distance, p=2.0, output_type='dok_matrix')`; `output_type` options: `'dok_array'`, `'coo_array'`, `'dict'`, `'ndarray'`, legacy `'dok_matrix'`, `'coo_matrix'`. `'ndarray'` returns a record array with fields `i`, `j`, `v` (dtype `intp`, `intp`, `float64`). The docstring warns that the default `output_type` is to be deprecated in 1.19 and switched to `'dok_array'` in 1.21 → **always pass `output_type` explicitly**.
- Inclusive cutoff [SRC `scipy/spatial/ckdtree/src/sparse_distances.cxx` at v1.18.1]: a pair is emitted when `d <= tub`.

### 9.2 Executed checks [RUN]

Environment: existing conda env on this machine, Python 3.13.13, numpy 2.4.3, scipy 1.17.1 (not the newest 2.5.5 / 1.18.1; nothing was installed). Output:

```text
random tests OK; pairs in last trial: 3693 min 0.355 max 7.998
boundary rec: [(0, 0, 8.0), (0, 2, 0.0)]  dtype fields i:<i8 j:<i8 v:<f8 (aligned)
coo nnz: 2 [8.0, 0.0]
dok default type: dok_matrix len 2
query: [inf, 0.5] [3, 0] n = 3
query_ball_tree: [[0, 2]]
kdtree recipe: 7.57 ms/call, pairs=12850          (250 atoms vs 20000 atoms)
numpy-only brute force: 52.97 ms/call
numpy-only agrees: True 2.44e-13
```

Meaning: distance exactly 8.0 is included, 8.0000001 excluded, a zero distance is kept in `'ndarray'` output, `query` with `distance_upper_bound` gives `inf` and index `n` for a miss.

### 9.3 Recipe (executed, equal to brute force on 5 random cases, atol 1e-9, identical pair sets)

```python
import numpy as np
from scipy.spatial import cKDTree

def min_dist_by_residue_pair(xyz_a, res_a, xyz_b, res_b, cutoff=8.0):
    """Minimum heavy-atom distance for every residue pair whose minimum is <= cutoff.

    xyz_a, xyz_b : (N, 3) float arrays of heavy-atom coordinates (set A = peptide, set B = receptor)
    res_a, res_b : (N,) non-negative int residue index of each atom
    Returns ra, rb (int64, sorted by ra then rb) and dmin (float64).
    """
    xyz_a = np.ascontiguousarray(xyz_a, dtype=np.float64)
    xyz_b = np.ascontiguousarray(xyz_b, dtype=np.float64)
    res_a = np.asarray(res_a, dtype=np.int64)
    res_b = np.asarray(res_b, dtype=np.int64)
    empty = (np.empty(0, np.int64), np.empty(0, np.int64), np.empty(0, np.float64))
    if len(xyz_a) == 0 or len(xyz_b) == 0:
        return empty
    rec = cKDTree(xyz_a).sparse_distance_matrix(
        cKDTree(xyz_b), cutoff, p=2.0, output_type="ndarray")
    if rec.size == 0:
        return empty
    nb = int(res_b.max()) + 1
    key = res_a[rec["i"]] * nb + res_b[rec["j"]]
    order = np.argsort(key, kind="stable")
    key_s = key[order]
    d_s = rec["v"][order]
    starts = np.flatnonzero(np.r_[True, key_s[1:] != key_s[:-1]])
    dmin = np.minimum.reduceat(d_s, starts)
    ukey = key_s[starts]
    return ukey // nb, ukey % nb, dmin
```

Dense variant (also executed; convenient when a peptide×receptor matrix is wanted):

```python
D = np.full((n_res_a, n_res_b), np.inf)
np.minimum.at(D, (res_a[rec["i"]], res_b[rec["j"]]), rec["v"])     # inf = no atom pair within cutoff
```

scipy-free fallback (executed; ~7× slower at 250 × 20 000 atoms but still ~50 ms; allocates an N_a × N_b float64 array):

```python
d2 = (xyz_a**2).sum(1)[:, None] + (xyz_b**2).sum(1)[None, :] - 2.0 * xyz_a @ xyz_b.T
i, j = np.nonzero(d2 <= cutoff * cutoff)
D = np.full((n_res_a, n_res_b), np.inf)
np.minimum.at(D, (res_a[i], res_b[j]), np.sqrt(np.maximum(d2[i, j], 0.0)))
```

numpy facts used [DOC, Context7 `/websites/numpy_doc`, pages `numpy.ufunc.reduceat`, `numpy.ufunc.at`, `numpy.lexsort`]:

- `ufunc.reduceat(array, indices)` reduces `array[indices[i]:indices[i+1]]`; the last slice runs to the end. `indices` must be increasing for group semantics — satisfied because `starts` comes from a sorted key.
- `ufunc.at(a, indices, b)` is unbuffered and accumulates for repeated indices (needed for a correct grouped minimum; plain fancy-index assignment would not).
- `np.lexsort(keys)` uses the **last** key as primary (alternative to the combined integer key).

Notes: the expanded-square form in the fallback has ~1e-13 Å rounding differences against the tree; if a contact threshold sits exactly on a boundary, use one method consistently for training and inference. The KD-tree recipe is the reference.

---

## 10. Latest versions and Python support (PyPI JSON, 2026-12-07)

Source for each row: `https://pypi.org/pypi/<name>/json`.

| Package | Latest | Uploaded | `requires_python` | Wheel CPython tags | cp315 win_amd64 | cp315 manylinux x86_64 |
|---|---|---|---|---|---|---|
| gemmi | 0.7.5 | 2026-03-02 | >=3.9 | cp39–cp314, cp314t | **no** | **no** |
| numpy | 2.5.5 | 2026-11-15 | >=3.12 | cp312–cp315, cp314t, cp315t | yes | yes |
| scipy | 1.18.1 | 2026-08-21 | >=3.12 | cp312–cp315, cp314t, cp315t | yes | yes |
| pydantic | 2.14.4 | 2026-11-19 | >=3.10 | py3-none-any | n/a (pure) | n/a |
| pydantic-core | 2.50.5 | 2026-11-19 | >=3.10 | cp310–cp315, cp314t, cp315t, pypy, graalpy | yes | yes |
| typer | 0.29.3 | 2026-11-26 | >=3.11 | py3-none-any | n/a | n/a |
| jinja2 | 3.1.6 | 2025-03-05 | >=3.7 | py3-none-any | n/a | n/a |
| mcp | 2.3.0 | 2026-10-02 | >=3.10 | py3-none-any | n/a | n/a |
| scikit-learn | 1.9.1 | 2026-09-10 | >=3.11 | cp311–cp315, cp314t, cp315t | yes | yes |
| pandas | 3.1.2 | 2026-11-30 | >=3.11 | cp311–cp315, cp314t, cp315t | yes | yes |
| pyarrow | 26.0.1 | 2026-11-03 | >=3.11 | cp311–cp315, cp314t, cp315t | yes | yes |

First release with cp315 wheels: numpy 2.5.2 (2026-08-09), scipy 1.18.1 (2026-08-21), pydantic-core 2.48.0 (2026-08-06), scikit-learn 1.9.1, pandas 3.0.6, pyarrow 26.0.0.

Direct dependencies declared by the deploy set:

- pydantic 2.14.4: `annotated-types>=0.6.0`, `pydantic-core==2.50.5`, `typing-extensions>=4.16.0`, `typing-inspection>=0.4.4`.
- typer 0.29.3: `pydantic>=2.5.3`, `shellingham>=1.3.0`, `rich>=13.8.0`, `annotated-doc>=0.0.2`, `colorama` (Windows).
- jinja2 3.1.6: `MarkupSafe>=2.0`.
- scipy 1.18.1: `numpy<2.8,>=2.0.0`.
- mcp 2.3.0: `anyio`, `httpx2>=2.10.0`, `jsonschema>=4.20.0`, `mcp-types==2.3.0`, `opentelemetry-api>=1.28.0`, `pydantic>=2.12.0`, `pyjwt[crypto]>=2.10.1`, `python-multipart>=0.0.9`, `pywin32>=311` (win32), `sse-starlette>=3.0.0`, `starlette`, `typing-extensions>=4.13.0`, `typing-inspection>=0.4.1`, `uvicorn>=0.31.1`. mcp's trove classifiers stop at 3.14 (no 3.15 classifier), though `requires_python` is only `>=3.10`. The 1.x line is still published in parallel (1.30.0, 2026-09-07).

Compiled transitive dependencies of the deploy set, latest versions:

| Package | Latest | cp315 win_amd64 | cp315 manylinux x86_64 | Note |
|---|---|---|---|---|
| pywin32 | 312 | yes | n/a | mcp on Windows |
| cryptography | 51.0.1 | yes (`cp315-abi3.abi3t`) | yes | via `pyjwt[crypto]` |
| cffi | 2.1.1 | yes | yes | requires >=3.10 |
| rpds-py | 2026.9.1 | yes | yes | via jsonschema/referencing; requires >=3.11 |
| markupsafe | 3.0.4 | yes | yes | via jinja2 |

Pure-Python transitive packages with a `requires_python` floor above 3.10: httpx2 2.18.1 (>=3.11), httpcore2 2.18.1 (>=3.11), uvicorn 0.55.0 (>=3.11), starlette 1.10.0 (>=3.11), sse-starlette 3.7.1 (>=3.11), python-multipart 0.0.34 (>=3.11), annotated-doc 0.0.7 (>=3.11), pycparser 3.12 (>=3.11). `truststore` (required by httpx2/httpcore2) was not looked up **[Unverified]**.

---

## 11. Satisfiable `requires-python` for the deploy set {gemmi, numpy, scipy, pydantic, mcp, typer, jinja2}

Floor:

- With the latest numpy 2.5.x and scipy 1.18.x the floor is **3.12**.
- 3.11 is reachable only by letting the resolver pick numpy 2.4.x and scipy 1.17.x (both `>=3.11`); typer 0.29.3 and httpx2 need >=3.11. 3.10 is not reachable with current mcp 2.3.0 (httpx2 >=3.11).

Ceiling:

- No package in the set excludes 3.15 through `requires_python`, so `>=3.12,<3.16` resolves on metadata.
- Every compiled package has cp315 wheels for win_amd64 and manylinux x86_64 **except gemmi**. On 3.15 an installer must build gemmi 0.7.5 from sdist (C++17 compiler, CMake, scikit-build-core, nanobind). That is acceptable on the developer's WSL2 box if a toolchain is present, and not acceptable on an end user's machine running a `.mcpb` or plugin.

Result:

| Range | Status |
|---|---|
| `>=3.12,<3.15` (3.12, 3.13, 3.14) | Fully wheel-installable on win_amd64, manylinux x86_64/aarch64, macOS x86_64/arm64 for all seven packages and their compiled transitive dependencies. |
| 3.15 | Installable only with a source build of gemmi. Not wheel-installable today. |

Options for the user's request to include 3.15 (decision for the orchestrator):

1. Declare `requires-python = ">=3.12,<3.16"` as asked, and pin the interpreter that the shipped server uses to 3.14 (bundle-side `.python-version` or `uv run --python 3.14`). Document that 3.15 needs a compiler until gemmi publishes cp315 wheels. CI on 3.15 as allowed-to-fail.
2. Declare `>=3.12,<3.15` now and widen when gemmi ships cp315.
3. Make gemmi optional on 3.15 (`gemmi>=0.7.5; python_version < "3.15"`) and add a small pure-Python reader for the fixed Protenix layout (§5: `_atom_site`, `_struct_conn`, `_entity*`). This removes the only blocker but adds a second parser to test.

**[Unverified]** how uv (and Claude Desktop's bundled uv runtime for `.mcpb`) chooses the interpreter when `requires-python` admits 3.15, and whether it would attempt the sdist build. Not checked in this run.
**[Unverified]** local tooling: the WSL2 development account has uv 0.6.17 in a local miniconda installation (only on PATH in an interactive shell), system Python 3.10.12; whether uv 0.6.17 can fetch a managed 3.14/3.15 was not checked.

---

## 12. Context7 reliability note

Context7 `/project-gemmi/gemmi` returns the rst text correctly, but its generated "APIDOC" blocks contradict the binding source:

- It lists `gemmi.read_structure(path, max_line_length=0, split_chain_on_ter=False)`. The real signature is `read_structure(path, merge_chain_parts=True, format=CoorFormat.Unknown, save_doc=None)` (`python/read.cpp`).
- It shows `cs.populate(include_h=False)` and `cs.find_contacts()` on `ContactSearch`, and a `distance` property on the result. The real API is `ns.populate(...)` on `NeighborSearch`, `cs.find_contacts(ns)`, and `Result.dist` (`docs/analysis.rst`, `python/search.cpp`).

---

## 13. Sources opened in this run

- Context7: `/project-gemmi/gemmi` (2 queries), `/scipy/scipy` (1), `/websites/numpy_doc` (1).
- gemmi at tag v0.7.5, `https://raw.githubusercontent.com/project-gemmi/gemmi/v0.7.5/…`: `docs/mol.rst`, `docs/analysis.rst`, `docs/cif.rst`, `docs/chemistry.rst`, `docs/install.rst`, `pyproject.toml`, `include/gemmi/version.hpp`, `python/read.cpp`, `python/mol.cpp`, `python/meta.cpp`, `python/meta.h`, `python/elem.cpp`, `python/unitcell.cpp`, `python/search.cpp`, `python/chemcomp.cpp`, `python/small.cpp`, `python/align.cpp`, `src/mmcif.cpp`, `include/gemmi/neighbor.hpp`, `include/gemmi/contact.hpp`, `include/gemmi/unitcell.hpp`, `include/gemmi/elem.hpp`, `include/gemmi/model.hpp`, `include/gemmi/enumstr.hpp`, `include/gemmi/chemcomp.hpp`, `include/gemmi/flat.hpp`, `tests/test_mol.py`.
- `https://gemmi.readthedocs.io/en/latest/mol.html` (HTTP 200; "latest" documents 0.7.6-dev, so the tagged rst was used for content).
- gemmi master: `.github/workflows/wheels2.yml`, `include/gemmi/version.hpp`; GitHub API tags, latest release, recent commits.
- scipy at tag v1.18.1: `scipy/spatial/_ckdtree.pyx`, `scipy/spatial/_kdtree.py`, `scipy/spatial/ckdtree/src/sparse_distances.cxx`.
- PyPI JSON `https://pypi.org/pypi/<name>/json` for: gemmi, numpy, scipy, pydantic, pydantic-core, typer, jinja2, mcp, scikit-learn, pandas, pyarrow, pywin32, cryptography, cffi, rpds-py, markupsafe, mcp-types, httpx2, httpcore2, jsonschema, referencing, uvicorn, starlette, sse-starlette, anyio, pyjwt, python-multipart, opentelemetry-api, typing-extensions, typing-inspection, annotated-types, annotated-doc, shellingham, rich, colorama, h11, idna, certifi, click, pygments, markdown-it-py, mdurl, attrs, jsonschema-specifications, importlib-metadata, zipp, pycparser, sniffio.
- `https://api.anaconda.org/package/conda-forge/gemmi`; `https://endoflife.date/api/python.json`.
- Local files (read-only): `refgitrepos/Protenix-2.0.0/protenix/data/utils.py`; `data/raw/PRETZEL/cofold_outputs/protenix/**/*_sample_*.cif`; `data/raw/wwPDB/components.cif.gz`.

---

## 14. All [Unverified] items

1. No gemmi snippet was executed (gemmi is not installed on this machine and nothing was installed). All gemmi statements are documentation- or source-level. First action in implementation: run §2–§4 on one Protenix `sample_0.cif` and assert chain names, `subchain`, `label_seq`, `entity_type`, `len(st.connections)`.
2. Whether gemmi 0.7.5 builds on CPython 3.15.
3. Behaviour of `read_structure(..., save_doc=...)` (only the signature was read).
4. That `setup_entities()` leaves Protenix-provided subchains and entity types unchanged.
5. `FlatStructure` behaviour, and its lack of `label_seq`.
6. Name of the second parameter of `Model.find_cra`; signatures of `ResidueSpan.label_seq_id_to_auth` / `auth_seq_id_to_label`.
7. For crystal structures: whether `image_idx == 0` contacts can include pure lattice translations (source reading says yes); and that `NeighborSearch(model, gemmi.UnitCell(), r)` gives image-free results.
8. Whether CIFs from predictors other than Protenix carry `_struct_conn`.
9. Which Protenix version wrote the PRETZEL outputs, and that the user's Protenix-v2 runs give the same layout (split peptide chains, all-`covale` links, key-value single links).
10. Memory/time to load the full `components.cif.gz` with `cif.read`; size of the compact CCD JSON; components lacking `pdbx_leaving_atom_flag`.
11. The recipe in §9 was executed on scipy 1.17.1 / numpy 2.4.3 / Python 3.13.13, not on scipy 1.18.1 / numpy 2.5.5.
12. `truststore` (transitive of httpx2) wheel/Python support.
13. How uv and the Claude Desktop `.mcpb` runtime select the interpreter when `requires-python` admits 3.15; whether uv 0.6.17 in WSL can provide managed 3.14/3.15.
