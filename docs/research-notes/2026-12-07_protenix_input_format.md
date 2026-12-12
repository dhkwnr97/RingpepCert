# P1 — Protenix-v2 prediction folder format (PRETZEL layout) for the RingpepCert input adapter

Date: 2026-12-07. Read-only study. All prediction files opened belong to DEV cases of
`configs/split_v1.csv` (columns `pdb,chain,group_id,split,paper`; 143 DEV, 142 TEST).
No TEST prediction file, no `data\raw\RCSB*`, no `PDB-REDO` file was opened.

DEV cases inspected in detail (all `split=DEV` in split_v1.csv):

| case | kind | manifest `category` |
|---|---|---|
| `9CDZ_B` | plain head-to-tail, 16-mer, 1 receptor chain | single chain |
| `9UPJ_C` | head-to-tail, 9 of 11 residues non-standard (DAL, MLE, MVA, YYA, ABA, SAR) | single chain, inline CCD modification |
| `7ZRR_B` | bicyclic via separate linker chain `ZBR` + `NH2` cap chain | single chain, bonded ligand |
| `8DS7_M` | disulfide, two receptor chains (Fab H/L) | single chain |
| `10SB_D` (extra) | peptide split into 2 polymer segments + 5 ligand entities | multi chain |

Aggregate statistics below were computed over **all 143 DEV cases** (715 pose CIFs, 715 summaries, 143 configs) with an
in-memory script (nothing written to disk). TEST is unverified by design.

Source abbreviations:
- **PX-docs** = `refgitrepos/Protenix-2.0.0/docs/infer_json_format.md`
- **PX-dumper** = `...\Protenix-2.0.0\runner\dumper.py`
- **PX-utils** = `...\Protenix-2.0.0\protenix\data\utils.py`
- **PX-j2f** = `...\Protenix-2.0.0\protenix\data\inference\json_to_feature.py`
- **PZ-build** = `...\refgitrepos\PRETZEL-main\config_builders\build_configs_protenix.py`
- **PZ-chainmap** = `...\PRETZEL-main\dataset_curation\build_chain_map.py`
- **PZ-gt** = `...\PRETZEL-main\modules\msa_templates\build_gt_templates.py`
- **PZ-msa** = `...\PRETZEL-main\modules\msa_templates\add_protenix_msa_templates.py`
- **RAW** = `data/raw/PRETZEL`

---

## 1. File naming and pairing sample k CIF with summary k

### 1.1 Observed layout (143/143 DEV folders identical)

```
RAW\cofold_outputs\protenix\<NAME>\seed_101\predictions\
    <NAME>_sample_{0..4}.cif                       (5 files)
    <NAME>_summary_confidence_sample_{0..4}.json   (5 files)
    <NAME>_full_data_sample_0.json                 (1 file; only rank 0 was downloaded locally)
with <NAME> = <PDB>_<CHAIN>_seq_Protenix      e.g. 9CDZ_B_seq_Protenix
```

- Each case folder contains exactly one subfolder `seed_101`, which contains exactly one subfolder `predictions` (143/143).
- `<CHAIN>` is the **author** chain id of the evaluated peptide in the deposition (PZ-chainmap docstring: "Reference chains are emitted as label_asym_id, not author strand"; the `chain` key column is the author chain — e.g. `8DS7,M` has `ref_peptide_chains=C`).
- Matching input config: `RAW\cofold_inputs\protenix\configs\<NAME>.json`, and `config[0]["name"] == <NAME>` (143/143).
- `_entry.id` inside every CIF equals `<NAME>` (715/715); the data block is `data_<NAME>_sample_<k>_predicted_by_protenix` (PX-utils lines 783-787).

### 1.2 Where the names come from (code, not docs)

PX-dumper:
```python
dump_dir = os.path.join(self.base_dir, dataset_name, sample_name, f"seed_{seed}")   # dataset_name == "" at inference
prediction_save_dir = os.path.join(dump_dir, "predictions")
f"{sample_name}_sample_{rank}.cif"
f"{sample_name}_summary_confidence_sample_{rank}.json"
f"{sample_name}_full_data_sample_{rank}.json"      # only if need_atom_confidence
```
`runner/inference.py:487` calls `runner.dumper.dump(dataset_name="", ...)`.

**Docs disagree with code/data.** PX-docs "Format of the model output" shows
`<name>/<seed>/<name>_<seed>_sample_0.cif` and `<name>_<seed>_summary_confidence_sample_0.json`. The on-disk DEV data and
PX-dumper both use `<name>/seed_<seed>/predictions/<name>_sample_<k>.cif` (no seed in the file name). The discovery
routine must accept both. [Unverified: whether any released Protenix version really writes the documented `<name>_<seed>_...` form.]

### 1.3 The index k is a RANK, not a diffusion sample index

PX-dumper `_get_ranker_indices`: with `sorted_by_ranking_score=True` (default in `configs/configs_inference.py`),
`sorted_indices = argsort(argsort(ranking_score, descending=True))`, and both `_save_structure` and `_save_confidence`
write file `..._sample_{rank}`. So:

- `<NAME>_sample_k.cif` and `<NAME>_summary_confidence_sample_k.json` with the **same k** describe the same pose.
- k = 0 is the highest `ranking_score`. Verified: `ranking_score` is non-increasing in k for 143/143 DEV cases.
- The original diffusion sample index is not recoverable. Ranks are per seed directory.
- `ranking_score = 0.8*iptm + 0.2*ptm + 0.5*disorder - 100*has_clash` (`protenix/model/sample_confidence.py:164-169`);
  check on 9CDZ_B sample 0: 0.8*0.95632 + 0.2*0.88909 = 0.94287 = file value 0.9428725.

Pairing rule for the adapter (robust to both naming forms):
```
for each file f matching  ^(?P<prefix>.+)_summary_confidence_sample_(?P<k>\d+)\.json$
    pose  = <prefix>_sample_<k>.cif            (must exist, same directory)
    full  = <prefix>_full_data_sample_<k>.json (optional)
ignore files ending in _wounresol.cif          (PX-utils save_structure_cif; only written when atom_array has is_resolved)
require: one <prefix> per directory, k = 0..N-1 contiguous, N == 5 for the supported condition
cross-check: CIF _entry.id == job name; len(summary.chain_ptm) == number of chains in the CIF
```
There is **no sample/rank id inside the summary JSON**; pairing rests on the file name plus the consistency checks above.

Defaults relevant to a generic user folder (`configs/configs_inference.py`, `configs/configs_base.py`):
`seeds=[101]`, `sample_diffusion.N_sample=5`, `need_atom_confidence=False` (so `full_data_*` normally absent),
`sorted_by_ranking_score=True`, `use_template=False`. Protenix-v2: `N_cycle: 10` (`docs/supported_models.md` §5);
every DEV summary has `"num_recycles": 10`.

### 1.4 summary_confidence JSON (715/715 DEV files have exactly these 18 keys, this order)

```
plddt, gpde, ptm, iptm, chain_gpde, chain_pair_gpde, chain_ptm, chain_iptm, chain_pair_iptm,
chain_pair_iptm_global, chain_plddt, chain_pair_plddt, chain_pair_pae_mean, chain_pair_pae_min,
has_clash, disorder, ranking_score, num_recycles
```
Excerpt (9CDZ_B sample 0):
```json
"plddt": 91.01806640625, "gpde": 0.4902518689632416, "ptm": 0.8890908360481262, "iptm": 0.9563179612159729,
"chain_ptm": [0.23424161970615387, 0.8721747398376465],
"chain_plddt": [0.9424224495887756, 0.9054896831512451],
"has_clash": false, "disorder": 0.0, "ranking_score": 0.9428725838661194, "num_recycles": 10
```
- Ranking score key: `ranking_score`.
- Per-chain keys are plain lists of length N_chain / N_chain x N_chain: `chain_gpde, chain_ptm, chain_iptm, chain_plddt` (1-D);
  `chain_pair_gpde, chain_pair_iptm, chain_pair_iptm_global, chain_pair_plddt, chain_pair_pae_mean, chain_pair_pae_min` (2-D).
  There are no chain-id labels; index i = i-th chain in CIF order (= config order). Verified on the 5 detailed cases:
  `chain_plddt[i]` equals mean `atom_plddt` of chain i (e.g. 8DS7_M: `[0.498, 0.9174, 0.9291]` vs B-factor means 49.80/91.74/92.91).
- **Scale trap**: top-level `plddt` is 0-100; `chain_plddt` / `chain_pair_plddt` are 0-1; CIF `B_iso_or_equiv` is 0-100
  (PX-dumper: `atom_plddt * 100.0`, rounded to 2 decimals); `full_data.atom_plddt` is 0-1.
- `chain_pair_pae_mean` is not symmetric (9CDZ_B: [0][1]=3.76, [1][0]=5.00).
- `chain_gpde, chain_pair_gpde` exist in the local Protenix-2.0.0 source; `chain_pair_pae_mean` / `chain_pair_pae_min`
  do **not** occur anywhere in `refgitrepos\Protenix-2.0.0` (grep, 0 hits) and are not in PX-docs.
  [Unverified: exact Protenix build/commit that produced the PRETZEL outputs.] The adapter should require only
  `ranking_score, iptm, ptm, plddt, has_clash` + per-chain arrays it actually uses, and tolerate extra/missing keys.

### 1.5 full_data_sample_0 JSON (keys and shapes only)

| key | shape | note |
|---|---|---|
| `atom_plddt` | [N_atom] float | 0-1 |
| `token_pair_pde` | [N_tok, N_tok] float | |
| `token_pair_pae` | [N_tok, N_tok] float | |
| `contact_probs` | [N_tok, N_tok] float | diagonal 1.0 |
| `token_has_frame` | [N_tok] int | |
| `token_asym_id` | [N_tok] int | 0..N_chain-1, runs in CIF chain order |
| `atom_to_token_idx` | [N_atom] int | monotonic non-decreasing; atom order = CIF `_atom_site` order |

Examples (N_atom / N_tok): 9CDZ_B 992/124; 9UPJ_C 1435/251; 7ZRR_B 2361/310; 8DS7_M 3402/445; 10SB_D 2406/393.
Tokens are **not residues**: standard residues are 1 token, every atom of a non-standard residue or ligand is its own
token (9UPJ_C peptide: 11 residues, 86 atoms, 76 tokens; 7ZRR_B `ZBR`: 9 tokens). `atom_coordinate` and
`atom_is_polymer` are removed before dumping (PX-dumper `get_clean_full_confidence`).
Local download holds full_data for rank 0 only (`RAW\_meta\protenix_full_data_s0.txt`). `docs/01_data_v3.md` line 12 states
`9N9N_C` lacks it and `9DBN_B`, `9L3Q_T` are truncated (not re-verified here; 143/143 DEV files exist by name).

---

## 2. Pose mmCIF anatomy

### 2.1 Categories (715/715 DEV CIFs: exactly these, this order)

`_entry`, `_chem_comp`, `_entity`, `_entity_poly`, `_entity_poly_seq`, `_struct_conn`, `_atom_site`.
No `_cell`, `_symmetry`, `_struct_asym`, `_pdbx_poly_seq_scheme`, `_pdbx_nonpoly_scheme`, `_chem_comp_bond`, `_atom_type`.

`_atom_site` columns (20, identical in 715/715):
```
group_PDB type_symbol label_atom_id label_alt_id label_comp_id label_asym_id label_entity_id label_seq_id
pdbx_PDB_ins_code auth_seq_id auth_comp_id auth_asym_id auth_atom_id B_iso_or_equiv Cartn_x Cartn_y Cartn_z
pdbx_PDB_model_num id occupancy
```
Excerpt (9CDZ_B sample 0):
```
ATOM N N   . GLY H 1 1   . 1   GLY H N   97.29 5.257073     2.6474063    10.562611     1 1   1.0
ATOM C CA  . GLY H 1 1   . 1   GLY H CA  96.81 5.942539     1.436703     10.994382     1 2   1.0
```
Excerpt (7ZRR_B sample 0, linker chain):
```
HETATM N N   . NH2 B 3 1   . 1   NH2 B N   74.15 4.8883505      -0.47423285  -10.821249    1 2352 1.0
HETATM C C1  . ZBR C 4 1   . 1   ZBR C C1  92.45 -3.2668412     -7.0301895   -12.272706    1 2353 1.0
```

Facts (143/143 DEV unless noted):
- `label_*` == `auth_*` for asym, seq, comp and atom on every row. `label_alt_id`='.', `pdbx_PDB_ins_code`='.', model=1, occupancy=1.0.
- No hydrogens. Elements seen: C, N, O, S, F, ... heavy atoms only.
- `B_iso_or_equiv` = per-atom pLDDT x 100, range within 0-100.
- Atom identity and order are identical across the 5 samples of a case (572/572 comparisons) -> one topology, five coordinate sets.
- Column widths are padded per file; values are whitespace separated; atom names can need quoting (`CG'` occurs) -> use a real CIF parser.
- `_entity.pdbx_description` is `.`; `_entity.type` is `polymer` or `non-polymer`; `_entity_poly.type` is `polypeptide(L)` even for chains with D residues.

### 2.2 Bonds: `_struct_conn` is present and is the only bond record

Present in 143/143 DEV sample_0 CIFs (702 rows). Columns:
```
id conn_type_id pdbx_value_order ptnr1_label_asym_id ptnr2_label_asym_id ptnr1_label_comp_id ptnr2_label_comp_id
ptnr1_label_seq_id ptnr2_label_seq_id ptnr1_label_atom_id ptnr2_label_atom_id pdbx_ptnr1_PDB_ins_code pdbx_ptnr2_PDB_ins_code
```
- **Only `label_*` partner columns; no `ptnr*_auth_*` columns.**
- **Every row is `covale` / `sing`** (702/702) — disulfides too (8DS7_M: `covale sing H H CYS CYS 2 10 SG SG`). `conn_type_id` cannot be used to tell bond kinds apart.
- When there is a single bond the category is written as key-value pairs, not a loop (9CDZ_B):
  ```
  _struct_conn.id                        1
  _struct_conn.conn_type_id              covale
  _struct_conn.ptnr1_label_asym_id       H
  _struct_conn.ptnr2_label_asym_id       H
  _struct_conn.ptnr1_label_comp_id       GLY
  _struct_conn.ptnr2_label_comp_id       ARG
  _struct_conn.ptnr1_label_seq_id        1
  _struct_conn.ptnr2_label_seq_id        16
  _struct_conn.ptnr1_label_atom_id       N
  _struct_conn.ptnr2_label_atom_id       C
  ```
- Content = every `covalent_bonds` entry of the config (143/143 cases: all config bonds present) **plus** adjacent
  same-chain backbone C-N bonds (351 extra rows, all of that type). In the inspected files the extra rows are the peptide
  bonds where at least one partner is a non-standard residue (9UPJ_C rows 1-10: `DAL 1 C - MLE 2 N` ... `MLE 10 C - ALA 11 N`;
  standard-standard neighbours are not listed, e.g. 9CDZ_B has only the closure row).
  [Unverified: the exact biotite rule; PX-utils just calls `pdbx.set_structure(cif, atom_array, include_bonds=False)` after
  `pdbx.convert._filter_bonds(atom_array, "inter")`.]
- A linear, all-standard input with no declared bond will presumably have no `_struct_conn` at all -> treat absence as "no declared bonds", not as an error. [Unverified: not observed, every DEV case has >= 1 bond.]

### 2.3 Geometry caveats measured on DEV poses

- **The five poses are not in a common frame.** Raw receptor CA RMSD between sample 0 and samples 1-4 without superposition:
  9CDZ_B 17.7-32.5 A, 8DS7_M 26.6-42.3 A, 7ZRR_B 21.6-30.4 A. Centroids sit near the origin. Any cross-pose coordinate
  comparison needs superposition; per-pose internal distances do not.
- **Declared bonds are not guaranteed to have bond-like lengths.** Distance per sample 0..4 (A):
  - 9CDZ_B `H.1.N - H.16.C`: 1.27 1.29 1.28 1.28 1.29
  - 8DS7_M `H.2.SG - H.10.SG`: 2.94 2.02 1.49 1.32 1.78
  - 7ZRR_B `H.16.C - B.1.N` (NH2 cap): 0.74 1.25 0.91 0.80 0.53; `H.1.SG - C.1.C9`: 1.32 1.96 1.47 1.68 1.29
  - 10SB_D `I.2.CB - F.1.O2`: 2.37 4.65 3.46 1.45 1.91
  So closures must come from declarations (struct_conn / config), never from a distance cutoff. PX-docs says the same for
  non-supported polymer-polymer bonds: "the specified residues may tend to be positioned in close proximity, though typically
  not close enough to form a covalent bond."

---

## 3. Input config (`RAW\cofold_inputs\protenix\configs\<NAME>.json`)

### 3.1 Documented format (PX-docs)

Top level is a list of jobs: `[{"name": ..., "sequences": [...], "covalent_bonds": [...]}]`.
Entity kinds: `proteinChain`, `dnaSequence`, `rnaSequence`, `ligand`, `ion`.
- `proteinChain`: `sequence` (20 standard letters + X), `count`, optional `id` ("Manually specify the chain IDs of the entity
  using a list of strings. The length of the list must be equal to the value of `count`"), optional `modifications`
  (`ptmType` = `CCD_<code>`, `ptmPosition` 1-based), `pairedMsaPath`, `unpairedMsaPath`, `templatesPath`.
- `ligand`: `ligand` = `CCD_<code>` (multi-CCD `CCD_NAG_BMA_BGC`), a SMILES, or `FILE_<path>`; `count`; optional `id`.
- `covalent_bonds`: `entity1/2` ("order in which the entity appears in the `sequences` list, starting from 1"), optional
  `copy1/2`, `position1/2` (1-based residue index; 1 for single-CCD/SMILES/FILE ligands), `atom1/2` (CCD atom names).
  "Covalent bonds between two polymer residues ... are generally not supported. Exceptions are made for cyclic peptides ...
  a head-to-tail amide bond ... or a disulfide bond between cysteine residues."

### 3.2 What PRETZEL configs actually contain (143/143 DEV)

- list of length 1; job keys exactly `name, sequences, covalent_bonds`. No `constraint`, no `modelSeeds`.
- 360 `proteinChain` + 142 `ligand` entities; no `ion`/DNA/RNA. `count` is always 1; every entity has `id` of one 1-char upper-case string; ids unique per job.
- Every `ligand` is `CCD_<single code>` (no SMILES, no FILE, no multi-CCD).
- `covalent_bonds` entries have exactly `entity1, position1, atom1, entity2, position2, atom2` (ints for entity/position; no `copy*`). 1-9 bonds per case.
- **Entity order is always: peptide segment(s), then receptor chain(s), then ligand entities** (143/143) — PZ-build `_assign_entities`
  writes `segments`, then `target_chains`, then `layout.ligands`.
- **Chain ids** (PZ-build): `PEPTIDE_CHAIN_ID = "H"`, segments take `"HIJKLMNOPQRSTUVWXYZ"[:n_seg]`, everything else takes the
  letters not claimed from `ALL_CHAIN_IDS = "ABC...Zabc...z"` (receptors first, then ligands).
  DEV: peptide ids `('H',)` x127, `('H','I')` x10, `('H','I','J')` x4, `('H','I','J','K')` x2; no lower-case id, no receptor/ligand id in H..Z.
  Lower-case ids are possible by construction for large systems (comment in PZ-build about 9IFM) -> chain ids are case-sensitive.
- **Peptide segments carry the "de-novo marker"**: `pairedMsaPath == unpairedMsaPath == templatesPath == ""` (PZ-msa). Receptor chains have
  all three non-empty (193/193); `templatesPath` ends in `.json`.
- All ligand entities are covalently connected (through `covalent_bonds`) to the peptide (143/143); no receptor is bonded to the peptide; no free cofactor/ligand is included.
- Bond partner types: lig-pep 207, pep-pep 133, lig-lig 11. pep-pep by atoms: `SG-SG` 75; `N(1)-C(last)` same entity 13; `C-N` between two segments 8;
  other side-chain pairs 37 (e.g. `C-NG`, `CE-CE`, `CD-N`, `CE-NH1`, `S2-SG`, `CE-OH`).

Excerpts:
```json
// 9CDZ_B
{"proteinChain": {"sequence": "GLIDGTEGTDFESMWR", "count": 1, "id": ["H"],
                  "pairedMsaPath": "", "unpairedMsaPath": "", "templatesPath": ""}},
{"proteinChain": {"sequence": "QIPASEQETLVRPKPLLLK...<108 aa>", "count": 1, "id": ["A"],
                  "pairedMsaPath": "/mnt/datastore/pretzel_db/cofold_inputs/msas/mmcif_msa/9CDZ_1/pairing.a3m",
                  "unpairedMsaPath": "/mnt/datastore/pretzel_db/cofold_inputs/msas/mmcif_msa/9CDZ_1/non_pairing.a3m",
                  "templatesPath": "/mnt/datastore/pretzel_db/cofold_inputs/gt_templates/9CDZ_A_as_A.json"}}
"covalent_bonds": [{"entity1": 1, "position1": 1, "atom1": "N", "entity2": 1, "position2": 16, "atom2": "C"}]

// 9UPJ_C peptide
{"proteinChain": {"sequence": "ALLVXAGLVLA", "count": 1, "id": ["H"],
  "modifications": [{"ptmType": "CCD_DAL", "ptmPosition": 1}, {"ptmType": "CCD_MLE", "ptmPosition": 2}, ...,
                    {"ptmType": "CCD_YYA", "ptmPosition": 5}, ..., {"ptmType": "CCD_MLE", "ptmPosition": 10}], ...}}

// 7ZRR_B
{"ligand": {"ligand": "CCD_NH2", "count": 1, "id": ["B"]}},
{"ligand": {"ligand": "CCD_ZBR", "count": 1, "id": ["C"]}}
"covalent_bonds": [
  {"entity1": 1, "position1": 1,  "atom1": "SG", "entity2": 4, "position2": 1, "atom2": "C9"},
  {"entity1": 1, "position1": 8,  "atom1": "SG", "entity2": 4, "position2": 1, "atom2": "C7"},
  {"entity1": 1, "position1": 15, "atom1": "SG", "entity2": 4, "position2": 1, "atom2": "C8"},
  {"entity1": 1, "position1": 16, "atom1": "C",  "entity2": 3, "position2": 1, "atom2": "N"}]

// 8DS7_M
"covalent_bonds": [{"entity1": 1, "position1": 2, "atom1": "SG", "entity2": 1, "position2": 10, "atom2": "SG"}]
```
The MSA/template paths are absolute paths on the benchmark authors' server (`/mnt/datastore/pretzel_db/...`); they do not exist locally and must never be dereferenced.

### 3.3 `gt_templates` folder role

`RAW\cofold_inputs\gt_templates\<PDB>_<auth chain>_as_<config chain>.json` (493 files), e.g. `9CDZ_A_as_A.json`, `8DS7_H_as_A.json`, `8DS7_L_as_B.json`.
Each file is a 1-element list `[{"mmcif": "<mmCIF text of one chain>", "queryIndices": [...], "templateIndices": [...]}]`
(9CDZ_A_as_A.json: 94 index pairs for a 108-residue query).
PZ-gt docstring: "Extracts each entry's target chains from its deposited mmCIF, writes them as Protenix JSON templates ...
The peptide is untouched -- only the receptor is handed over." and "**This is a positive control, not a blind prediction.**"
Consequences:
1. These files contain **experimental receptor coordinates of the evaluated entry**. They are label-side material; the
   deployment adapter must not read them, and for TEST cases they fall under the seal.
2. The engine condition of every PRETZEL Protenix pose is "experimental receptor template given" (already recorded in
   `docs/01_data_v3.md` line 28 as `holo_receptor_template_given`). The only trace of this in the prediction artefacts is the
   non-empty `templatesPath` in the config; whether `--use_template true` was actually passed is not recorded in any output file.
3. The file name gives the receptor mapping auth chain -> model chain (PZ-msa: `<templates>/<PDB>_<auth chain>_as_<config chain>.json`).

---

## 4. PRETZEL tables

### 4.1 `RAW\chain_map.csv`

Columns: `pdb,chain,model,config_variant,config_file,ref_peptide_chains,model_peptide_chains,ref_receptor_chains,model_receptor_chains,ref_ligand_chains,model_ligand_chains,ref_all_chains,model_all_chains`
(1140 rows = 285 x {AF3, Boltz2, HighFold3, Protenix}). DEV rows, `model=Protenix`:
```
9CDZ,B,Protenix,seq,/mnt/datastore/pretzel_db/cofold_inputs/protenix/configs/9CDZ_B_seq_Protenix.json,B,H,A,A,,,"B,A","H,A"
7ZRR,B,Protenix,seq,.../7ZRR_B_seq_Protenix.json,B,H,A,A,G,"B,C","B,A,G","H,A,B,C"
8DS7,M,Protenix,seq,.../8DS7_M_seq_Protenix.json,C,H,"A,B","A,B",,,"C,A,B","H,A,B"
10SB,D,Protenix,seq,.../10SB_D_seq_Protenix.json,C,"H,I",B,A,"E,F","B,C,D,E,F","C,B,E,F","H,I,A,B,C,D,E,F"
```
- `chain` = author chain; `ref_*` = `label_asym_id` of the deposition (PZ-chainmap docstring); `model_*` = config `id` values.
- `model_*` lists are derived from the config by counting `build.segments / targets / ligands` (PZ-chainmap `_classify_from_build`).
- `ref_ligand_chains` and `model_ligand_chains` can differ in length (7ZRR_B: ref `G` vs model `B,C`; 10SB_D: ref `E,F` vs model `B..F`) because
  components that are inline in the deposited peptide chain become separate ligand entities in the model. Do not zip the two lists.

### 4.2 `RAW\peptide_manifest.json`

A list of 945 records (all curated chains, not only the 285 benchmark cases; filter by split). Top-level keys (9CDZ_B):
`pdb, chain, category, cyclization_methods, foldable_as_single_chain, n_segments, n_ligand_entities, chosen_among_copies,
bond_requirements, bond_subtypes, declared_bonds, implicit_backbone_bonds, head_to_tail, target_chains, target_chains_excluded,
non_contacting_chains_not_declared, smiles, build, edge_cases` (some keys are optional, e.g. `residues`, `bonds_found_by_geometry`).

`build` block keys: `residues, segments, ligands, inter_bonds, unresolved_bonds, targets, smiles_fragments`.

7ZRR_B `build` (abridged, real values):
```json
"residues": [{"key": ["B","2",""], "label": "CYS2[B]", "comp_id": "CYS", "label_seq_id": 1, "is_polymer": true}, ...,
             {"key": ["G","102",""], "label": "ZBR102[G]", "comp_id": "ZBR", "label_seq_id": null, "is_polymer": false}],
"segments": [{"positions": [1,2,...,16], "sequence": "CSRYEVDCRGRGGPCG", "modifications": []}],
"ligands":  [{"key": ["F","101",""], "comp_id": "NH2", "position": null},
             {"key": ["G","102",""], "comp_id": "ZBR", "position": null}],
"inter_bonds": [{"res1": ["B","2",""], "atom1": "SG", "res2": ["G","102",""], "atom2": "C9", "order": "SING",
                 "subtype": "side-chain", "requirement": "protein-ligand", "implicit": false, "same_chain": null,
                 "mol_type1": "protein", "mol_type2": "ligand", "source": "covale"}, ...,
                {"res1": ["B","17",""], "atom1": "C", "res2": ["F","101",""], "atom2": "N", "order": "SING",
                 "subtype": "chain amide", "requirement": "protein-ligand", "implicit": false, ..., "source": "distance"}],
"targets": [{"chain": "A", "sequence": "DAAQPAGKKPSSPPEELKF...<284 aa>"}]
```
Top-level for the same record: `"cyclization_methods": ["stapled"]`,
`"declared_bonds": ["CYS@1.SG-ZBR.C9 [side-chain; protein-ligand; found by covale]", ..., "GLY@16.C-NH2.N [chain amide; protein-ligand; found by distance]"]`.

Semantics:
- `build.residues[].key` = (chain, author seq id, insertion code) of the deposition; `label_seq_id` = 1-based position used for the model.
  7ZRR_B: deposited residues B 2..17 are model positions 1..16. 8DS7_M: `chain` is `M` but keys are `["C","1",""]`...
- `build.segments[i]` <-> i-th peptide `proteinChain` (ids H, I, ...); `positions` are the label_seq positions placed in that segment;
  `modifications` are `[position_in_segment, CCD]` pairs. 10SB_D: `[{"positions":[2,3],"sequence":"AX","modifications":[[2,"2RA"]]},
  {"positions":[5,6,7,8],"sequence":"WPTY","modifications":[[1,"FTR"],[4,"0A1"]]}]` — positions 1, 4, 9 became ligand entities (SIN, A1CHA, 3WX).
- `build.ligands[j]` <-> j-th `ligand` entity; `position` is the peptide position it replaced, or null for a true external linker/cap.
- `build.targets[].chain` is the **author** chain of the receptor (8DS7_M: `H`, `L`), while `chain_map.ref_receptor_chains` is label (`A,B`).
  (`docs/01_data_v3.md` §"Chain and residue identifiers" documents the same trap.)
- `build.inter_bonds[].subtype` vocabulary (from `...\PRETZEL-main\dataset_curation\cyclization_classes.json`): `side-chain, linker, head-to-tail,
  disulfide, head-to-tail disulfide, macrocycle amide, macrocycle backbone, chain amide, backbone, n-terminal cap, c-terminal cap`.
  Ring-closing ones map to methods `stapled`, `head to tail (backbone amide)`, `inner disulfide`, `head to tail (disulfide)`; the caps,
  `chain amide`, `macrocycle backbone`, `backbone` close nothing.
- `RAW\processed_data\cyclization_classes.csv` (`pdb_id,chain,cyclization_method,cyclization_method_collapsed,agrees,ring_closing_subtypes,why`), DEV rows:
  `7ZRR,B,stapled,stapled,yes,side-chain:3,...`; `8DS7,M,inner disulfide,purely disulfide,yes,disulfide:1,...`;
  `9CDZ,B,head to tail (backbone amide),head-to-tail (backbone amide),yes,head-to-tail:1,...`.

Outcome-bearing tables — never features: `RAW\peptide_merged.csv`, `peptide_rmsd_results.csv`, `RMSD_results\`, `tables\predictions_*`
contain RMSD against experiment for all 285 cases including TEST.

---

## 5. Deliverable 2 — what is needed, and where it can be recovered

Minimal declaration set: (a) peptide polymer chain(s); (b) receptor chain(s); (c) non-polymer chains that are part of the peptide
(linker / cap / residue-as-ligand) vs. anything else; (d) every non-sequential covalent bond among peptide components as two atom
keys `(chain, seqid, comp_id, atom)`; (e) which of those bonds close a ring and their kind; (f) engine/condition.

| information | prediction folder alone | needs input config | only PRETZEL tables |
|---|---|---|---|
| chain list, order, polymer vs non-polymer, sequences incl. modified comp_ids | **yes** (`_atom_site`, `_entity`, `_entity_poly`, `_entity_poly_seq`; ATOM vs HETATM matches proteinChain vs ligand 502/502 chains) | — | — |
| job name, seed, rank k, ranking_score, num_recycles | **yes** (dir `seed_<n>`, file names, `_entry.id`, summary) | — | — |
| which polymer chain is peptide vs receptor | heuristic only: PRETZEL convention "peptide = `H`, further segments `I,J,K`"; or "polymer chains that carry a non-sequential `_struct_conn` bond / are bonded to HETATM chains". Not guaranteed for non-PRETZEL folders (default Protenix ids are `A,B,C...` via `int_to_letters`, PX-j2f) -> ask the user when ambiguous | **yes for PRETZEL configs**: `proteinChain` with `pairedMsaPath==unpairedMsaPath==templatesPath==""` = peptide segment; `proteinChain` with non-empty `templatesPath` = receptor; order pep*, rec*, lig* (143/143) | `chain_map.csv` `model_peptide_chains / model_receptor_chains / model_ligand_chains` (authoritative for the 285 cases) |
| ligand chain is part of the peptide (linker/cap) | **yes**: connected component of the `_struct_conn` graph that contains the peptide chain (143/143 all HETATM chains are in it) | same from `covalent_bonds` | `build.ligands`, `chain_map.model_ligand_chains` |
| the two atoms of each closure | **yes**: `_struct_conn` rows minus adjacent same-chain backbone C-N rows (contains every config bond in 143/143) | `covalent_bonds` (entity -> chain via `id`, position, atom) — the cleanest source | `build.inter_bonds` (deposition numbering; needs residue map) |
| bond kind | not labelled (all `covale`/`sing`). Derivable: `SG-SG` -> disulfide; `N` of residue 1 with `C` of last residue of the same chain -> head-to-tail amide; polymer-HETATM -> linker attachment or cap; other polymer-polymer -> side-chain bridge; `C-N` between segment ends -> backbone continuation across segments | same derivation | exact `subtype`, `cyclization_methods`, `cyclization_classes.csv` |
| ring-closing vs cap | **yes**, by graph: build residue-level graph (sequence adjacency + declared bonds); a declared bond closes a ring iff it is not a bridge of that graph (7ZRR_B: three `SG-ZBR` bonds lie on cycles; `GLY16.C-NH2.N` is a bridge = cap) | same | `subtype` (caps named explicitly) |
| modified residue positions | **yes** (`label_comp_id` on ATOM rows; `_chem_comp.mon_nstd_flag = n`) | `modifications[].ptmType/ptmPosition` | `build.segments[].modifications` |
| engine = Protenix | weak: data block suffix `_predicted_by_protenix` | — | folder name `..._Protenix`, `chain_map.model` |
| engine version / checkpoint / flags | **no** | **no** (config has no version field) | no. [Unverified] |
| condition "receptor template given" | **no** | yes: receptor `templatesPath` non-empty (flag use not recorded) | `docs/01_data_v3.md` audit |
| MSA use | no | yes (`pairedMsaPath` / `unpairedMsaPath`) | — |
| mapping model chain/residue -> experimental chain/residue (research labels only, not needed at inference) | no | no | `chain_map.ref_*` (label_asym_id) + `build.residues[].key -> label_seq_id` + gt_templates file name |
| PDB id / evaluated author chain | from folder name only (`<PDB>_<CHAIN>_seq_Protenix`) | `name` | key columns |

Recommended auto-discovery order: (1) pair files (§1.3); (2) read sample_0 CIF topology, verify the other four have identical atom keys;
(3) if a config is found next to the poses or supplied, take roles from the config rule above and bonds from `covalent_bonds`, and
cross-check every bond against `_struct_conn`; (4) otherwise take bonds from `_struct_conn`, propose roles heuristically and return
`needs_input` unless exactly one polymer chain carries non-sequential bonds / HETATM attachments and all other polymer chains are bond-free;
(5) for the research path only, attach PRETZEL `chain_map`/`build` data as a separate provenance block.

---

## 6. Deliverable 3 — proposed `case.json` + `roles.json` (DEV case 7ZRR_B)

Starting point is the `toolrp.case.v1` example in `docs/04_delivery_v3.md` lines 49-61 (keys `schema_version, case_id, engine, condition, config,
roles, poses, summaries, full_data_sample_0`); renamed for the new project name and extended with fields this study shows are needed.
All field names below are proposals.

`case.json`
```json
{
  "schema_version": "ringpepcert.case.v1",
  "case_id": "7ZRR_B",
  "engine": "protenix-v2",
  "engine_version": null,
  "condition": "holo_receptor_template_given",
  "job_name": "7ZRR_B_seq_Protenix",
  "inference_seed": 101,
  "sample_index_meaning": "rank_by_ranking_score",
  "base_dir": "seed_101/predictions",
  "config": "7ZRR_B_seq_Protenix.json",
  "roles": "roles.json",
  "poses": [
    "7ZRR_B_seq_Protenix_sample_0.cif",
    "7ZRR_B_seq_Protenix_sample_1.cif",
    "7ZRR_B_seq_Protenix_sample_2.cif",
    "7ZRR_B_seq_Protenix_sample_3.cif",
    "7ZRR_B_seq_Protenix_sample_4.cif"
  ],
  "summaries": [
    "7ZRR_B_seq_Protenix_summary_confidence_sample_0.json",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_1.json",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_2.json",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_3.json",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_4.json"
  ],
  "full_data_sample_0": null,
  "sha256": {
    "7ZRR_B_seq_Protenix_sample_0.cif": "43b5a7c847adfe926d7a859dcb95e846499d044025e5b601691deaf6b4376de7",
    "7ZRR_B_seq_Protenix_sample_1.cif": "0a37131af3c4d8dc016bd91dbf8307af4f91f77f4680a692269ca32c017ffcdc",
    "7ZRR_B_seq_Protenix_sample_2.cif": "b55cf6a8ebfbba6f92d0e6e3e09f4a89550dd5b28eb74916970b6c4ceb7b89cf",
    "7ZRR_B_seq_Protenix_sample_3.cif": "abec6698a12bc66b87d08564e383d0de80d87a2a583ddb00730a08da2e9b7e2a",
    "7ZRR_B_seq_Protenix_sample_4.cif": "6989bb5b2827b9635ad6c5128a5c24f7e495578f8380b2e9cfbf3e62bc06b06d",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_0.json": "3dfe9061e6ec07466571e54b151611851fca9424cc76c03ada11a3f4ec7b0341",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_1.json": "42ee8df82ee47c179f469b2b8357a4f21b16f7f0b3ef6dc65932b4132214fbe8",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_2.json": "a4634a33263fd872de4fa89e304074cd2c6d1f0374c4a630aed9ef35060ef49a",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_3.json": "1d2009e1e19943395ba3581262c7203597bb7d7475d7794a2fa2a83ae14e886c",
    "7ZRR_B_seq_Protenix_summary_confidence_sample_4.json": "72c1831c6a66db73fe314039e815a239317a4ff25883ff6af3d810e470cef746",
    "7ZRR_B_seq_Protenix.json": "2069109b70356392fd0d10ee28fc7292d00e014129e4125498fc21f310502351"
  }
}
```
Notes: (i) `data\raw` is read-only, so an auto-built manifest for a raw folder must live elsewhere; either `base_dir`/`config` accept a path outside
the manifest directory (research CLI only) or discovery returns the manifest in memory. For the packaged demo, keep the doc rule "all relative paths
resolve against the manifest's parent". (ii) In the raw PRETZEL tree the config is not next to the poses (`cofold_inputs\protenix\configs\`), so `config`
needs its own base. (iii) `engine_version` stays null: not recoverable from artefacts.

`roles.json`
```json
{
  "schema_version": "ringpepcert.roles.v1",
  "chain_id_field": "label_asym_id",
  "seqid_field": "label_seq_id",
  "peptide": {
    "polymer_chains": [
      {"chain": "H", "entity": 1, "n_residues": 16, "sequence": "CSRYEVDCRGRGGPCG", "modifications": []}
    ],
    "component_chains": [
      {"chain": "B", "entity": 3, "comp_id": "NH2", "role": "cap",    "n_atoms": 1},
      {"chain": "C", "entity": 4, "comp_id": "ZBR", "role": "linker", "n_atoms": 9}
    ]
  },
  "receptor": {
    "chains": [ {"chain": "A", "entity": 2, "n_residues": 284} ]
  },
  "other_chains": [],
  "bonds": [
    {"a": {"chain": "H", "seqid": 1,  "comp_id": "CYS", "atom": "SG"},
     "b": {"chain": "C", "seqid": 1,  "comp_id": "ZBR", "atom": "C9"},
     "kind": "sidechain_to_linker", "ring_closing": true,  "source": "config.covalent_bonds[0]", "in_struct_conn": true},
    {"a": {"chain": "H", "seqid": 8,  "comp_id": "CYS", "atom": "SG"},
     "b": {"chain": "C", "seqid": 1,  "comp_id": "ZBR", "atom": "C7"},
     "kind": "sidechain_to_linker", "ring_closing": true,  "source": "config.covalent_bonds[1]", "in_struct_conn": true},
    {"a": {"chain": "H", "seqid": 15, "comp_id": "CYS", "atom": "SG"},
     "b": {"chain": "C", "seqid": 1,  "comp_id": "ZBR", "atom": "C8"},
     "kind": "sidechain_to_linker", "ring_closing": true,  "source": "config.covalent_bonds[2]", "in_struct_conn": true},
    {"a": {"chain": "H", "seqid": 16, "comp_id": "GLY", "atom": "C"},
     "b": {"chain": "B", "seqid": 1,  "comp_id": "NH2", "atom": "N"},
     "kind": "c_terminal_cap",      "ring_closing": false, "source": "config.covalent_bonds[3]", "in_struct_conn": true}
  ],
  "roles_source": "config_rule_empty_msa_template_paths",
  "provenance": {
    "pretzel": {
      "pdb": "7ZRR", "author_chain": "B", "cyclization_methods": ["stapled"],
      "chain_map": {"ref_peptide_chains": ["B"], "ref_receptor_chains": ["A"], "ref_ligand_chains": ["G"]},
      "note": "research-only block; not read by the deployed core"
    }
  }
}
```
Proposed `kind` enum and its PRETZEL `subtype` counterpart: `head_to_tail_amide` (head-to-tail), `disulfide` (disulfide, head-to-tail disulfide),
`sidechain_bridge` (side-chain between polymer residues, macrocycle amide), `sidechain_to_linker` / `linker_internal` (side-chain or linker with a ligand entity),
`backbone_via_component` (macrocycle backbone, chain amide to an interior residue-as-ligand such as 10SB_D `A1CHA`), `n_terminal_cap`, `c_terminal_cap`.

Simplest case for contrast (9CDZ_B): `peptide.polymer_chains=[H]`, `component_chains=[]`, `receptor.chains=[A]`,
`bonds=[{a: H/1/GLY/N, b: H/16/ARG/C, kind: head_to_tail_amide, ring_closing: true}]`.
8DS7_M: receptor chains `[A, B]`, one bond `H/2/CYS/SG - H/10/CYS/SG`, `kind: disulfide`.

---

## 7. Deliverable 4 — which chain id field matches the config

- In the pose CIF `label_asym_id` and `auth_asym_id` are **identical on every row** (143/143), and both equal the config `id` strings.
  PX-j2f sets `label_asym_id`, `auth_asym_id` and `chain_id` from the same `asym_id_str` (lines 150-154).
- Order of first appearance of chains in `_atom_site` == order of `id` over `sequences` (143/143). `label_entity_id` = 1-based index of the entity in `sequences` (`entity_id = str(idx + 1)`), and runs 1..n in file order (143/143).
- So `covalent_bonds.entityN` -> chain: `sequences[entityN-1].<kind>.id[copy-1]`; with `count == 1` everywhere in PRETZEL this is a 1:1 entity<->chain map.
- Without `id` in the config, Protenix assigns `int_to_letters(n)` = A, B, ..., Z, AA, AB (PX-utils `int_to_letters`, PX-j2f lines 139-147) in entity/copy order. The `H` convention is PRETZEL's (PZ-build), not Protenix's.
- gemmi: per its docs, `Chain.name` corresponds to `_atom_site.auth_asym_id`, `Residue.subchain` is `label_asym_id`, `Residue.seqid.num` vs `Residue.label_seq`,
  `Residue.het_flag` is `A`/`H` from `group_PDB` (https://github.com/project-gemmi/gemmi/blob/master/docs/mol.rst, fetched via Context7 `/project-gemmi/gemmi`).
  Because label == auth in these poses either works; use `subchain`/`label_seq` as the declared key and assert equality with `Chain.name`/`seqid.num`.
  [Unverified: gemmi was not importable in this session (Windows Python 3.13 and WSL system Python both lack it), so nothing was run through gemmi.
  In particular confirm that `Structure.connections` is populated from a `_struct_conn` that has only `ptnr*_label_*` columns and, for single-bond files,
  the non-loop form; safest is to read `_struct_conn` from `gemmi.cif` block directly.]

---

## 8. Deliverable 5 — residue numbering and non-standard components in the pose

- Every chain is numbered **1..n contiguously** (`label_seq_id == auth_seq_id`); true for 360/360 polymer chains and 142/142 ligand chains in DEV.
- Polymer chains: seqid = position in the config `sequence` string. All residues of the config sequence are present (pose residue count == `len(sequence)` in the 5 detailed cases), including receptor residues that are unobserved in the crystal.
  `docs/01_data_v3.md` line 39 records "pose seqid = reference label_seq_id" for receptors.
- Peptide numbering is **model-side**, not deposition-side: 7ZRR_B deposited B 2..17 -> pose H 1..16. For multi-segment peptides each segment restarts at 1:
  10SB_D deposited positions 1-10 -> `B`(SIN,1), `H` 1-2 (ALA, 2RA), `C`(A1CHA,1), `I` 1-4 (FTR, PRO, THR, 0A1), `D`(3WX,1), plus external `E`(A1C8P), `F`(GOA).
- Non-standard residues inside a `proteinChain` (`modifications`): written as **`ATOM`** rows in the polymer chain with the CCD `label_comp_id` at the modified position
  (9UPJ_C chain H: `1/DAL:5 2/MLE:9 3/MLE:9 4/MVA:8 5/YYA:14 6/ABA:6 7/SAR:5 8/MLE:9 9/VAL:7 10/MLE:9 11/ALA:5`, number = heavy atoms). The config letter (`X`, or a parent letter) is irrelevant in the pose.
  `_chem_comp` lists them with type and `mon_nstd_flag n`, e.g. `MLE 'L-PEPTIDE LINKING' n N-METHYLLEUCINE ? 'C7 H15 N O2' 145.199`.
  Atom order inside such residues follows the CCD, not N-CA-C-O (10SB_D `2RA`: `C, N, O, CA, CB, NG`) -> always address atoms by name.
- Separate linker / cap / residue-as-ligand components: each `ligand` entity is its own chain, **`HETATM`**, one residue, seqid 1, `label_comp_id` = CCD code, entity type `non-polymer`
  (7ZRR_B: chain B `NH2` 1 atom, chain C `ZBR` 9 atoms; 10SB_D: chains B-F `SIN 6, A1CHA 13, 3WX 8, A1C8P 17, GOA 4`).
- Leaving atoms are already removed according to the declared bonds: `ZBR` (C9 H9 Br3) appears with 9 carbons and no Br; `NH2` is a single N;
  a head-to-tail last residue has no `OXT` (9CDZ_B ARG16: 11 atoms), a free C-terminus keeps it (8DS7_M CYS10: `..., SG, OXT`; 9CDZ_B receptor ASN108 has `OXT`).
  Expected-atom checks must therefore be bond-aware (`docs/01_data_v3.md` line 42 already excludes CCD leaving atoms on the reference side).
- No insertion codes, no altlocs, no waters, no ions in any DEV pose.

---

## 9. Deliverable 6 — sizes for performance estimates (DEV, n = 143 cases / 715 poses)

| quantity | min | p10 | median | p90 | max | mean |
|---|---|---|---|---|---|---|
| heavy atoms per pose | 862 | 1394 | 3288 | 5585 | 16192 | 3769 |
| pose CIF bytes | 87,841 | 145,621 | 336,875 | 574,134 | 1,712,897 | 387,933 |
| summary JSON bytes | 1,638 | 1,650 | 2,784 | 6,218 | 17,625 | 3,846 |
| full_data_sample_0 bytes | 721,717 | 2,007,900 | 8,702,033 | 25,096,744 | 186,358,756 | 15,962,268 |
| peptide polymer residues | 3 | 6 | 13 | 27 | 49 | 15 |
| chains per pose | 2 | 2 | 3 | 5 | 9 | 4 |

- One case = 5 CIFs ~ 1.7 MB median (max ~ 8.6 MB) + 5 small JSON. Roughly 104 bytes per atom row.
- A naive pure-Python tokenizer parsed all 715 CIFs + 715 summaries + 143 configs in 16.5 s on this machine (~23 ms per pose including checks), so parsing is not the bottleneck even without gemmi.
- `full_data` is O(N_token^2) text (three square float matrices): median 8.7 MB, one DEV case 186 MB. Never load it on the default path; stream or skip, and enforce a size cap.
- Peptide x receptor residue pairs per case are small: median 13 peptide residues x a few hundred receptor residues; candidate filtering at 8 A (`docs/02_gates_statistics_v3.md` line 26) reduces it further.
- Protenix-v2 hard limit: `n_token > 2560` raises (`runner/inference.py:397-399`), which bounds input size for the supported engine.

---

## 10. Deliverable 7 — pitfalls checklist for the adapter

1. **Docs vs reality in file naming** (§1.2). Derive names from the `_summary_confidence_sample_<k>.json` suffix; support both `<name>/seed_<n>/predictions/` and a flat folder.
2. **k is a rank.** `sample_0` = best `ranking_score`. Do not call it "sample index" in outputs; ranks are per seed.
3. **Three pLDDT scales** (0-100 summary `plddt` and CIF B-factor; 0-1 `chain_plddt`, `atom_plddt`).
4. **Poses are not superposed** (15-42 A raw receptor CA RMSD between samples). Compute distances within a pose; superpose before any cross-pose coordinate statistic.
5. **`_struct_conn` is all `covale`/`sing`, label-only partner columns, loop or key-value form.** Never infer disulfide from `conn_type_id`.
6. **Declared closure atoms can be 0.5 A or 4.6 A apart** in a pose. Declaration, not distance, defines the ring; closure length is a feature, not a validity test.
7. **Linker/cap chains are part of the peptide**, not receptor and not "other". If they were treated as receptor, peptide-linker "contacts" would be counted as peptide-receptor contacts.
   Decide explicitly whether a linker chain can be a "peptide residue" row in the pair table (it has no position in the peptide sequence; `build.ligands[].position` is null for external linkers).
8. **A peptide may be several polymer chains** (16/143 DEV cases have 2-4 segments, down to 2-residue segments). The pair key must be `(chain, seqid)`, and "the peptide chain" must be a list.
   A user-facing argument `peptide_chain: str` (`docs/05_interfaces_v3.md` line 164) is too narrow.
9. **Role inference by letter is PRETZEL-specific.** `H` = peptide only because PZ-build says so; generic Protenix output uses A, B, C. Receptor = "everything else" is also PRETZEL-specific (no cofactors/ions were included).
10. **Chain ids are case-sensitive and may be lower-case** (PZ-build pool); never case-fold; keep them out of file names.
11. **Numbering is model-side.** Pose seqids are 1..n per chain; mapping to deposition numbering needs `build.residues` (research path). Do not print pose numbers as if they were PDB residue numbers without saying so.
12. **Atom order and names**: non-standard residues are in CCD order; names may contain `'`; no hydrogens. Use names + a CCD-derived heavy-atom set minus leaving atoms actually removed by declared bonds.
13. **Author vs label in PRETZEL tables**: `chain_map.chain` and `build.targets[].chain` are author ids; `chain_map.ref_*` and `build.residues[].key[0]` are label ids (8DS7_M: `M` vs `C`; `H,L` vs `A,B`).
14. **`ref_ligand_chains` and `model_ligand_chains` are not parallel lists** (7ZRR_B 1 vs 2; 10SB_D 2 vs 5).
15. **gt_templates are experimental coordinates.** Keep them outside anything the deployed core or feature code can read; treat TEST ones as sealed. `templatesPath` also leaks the PDB id into the config.
16. **Config paths are foreign absolute paths** (`/mnt/datastore/...`); only test emptiness / suffix, never open. Reject or neutralise them before echoing into reports.
17. **`covalent_bonds` without `copy1/copy2` applies to all copies** (PX-docs); PRETZEL always has `count: 1`, generic inputs may not -> expand per copy or refuse `count > 1` in v1.
18. **Polymer-polymer bonds other than head-to-tail amide and Cys-Cys disulfide are "not reliably handled"** by Protenix (PX-docs; PZ-build docstring "kept and fed to the model but not reliably formed"). 37 of 133 pep-pep bonds in DEV are of this kind -> worth a per-case flag.
19. **`peptide_manifest.json` has 945 records** (all curated chains) and RMSD tables hold outcomes for TEST; always go through `split_v1.csv`.
20. **Version mismatch**: summary keys `chain_pair_pae_mean/min` are absent from the local Protenix-2.0.0 source; docs describe a different file naming. Do not hard-code the 18-key set; record the observed key set in the run log.
21. **`full_data` exists only for rank 0 locally** and is token-level, with per-atom tokens for non-standard residues/ligands; mapping to residues needs `atom_to_token_idx` + CIF atom order.
22. **Only the `seq` encoding is present locally** (`chain_map.config_variant = seq`). PZ-build also defines a `smiles` encoding where the whole peptide is one ligand entity with id `H`
    (`build_protenix_smiles`); such a pose would have the peptide as a single HETATM residue and must be rejected by v1.
23. **`_entity_poly.type` is always `polypeptide(L)`**, `_entity.pdbx_description` is `.` -> no chemistry can be read from entity metadata; use `_chem_comp.type` (e.g. `D-PEPTIDE LINKING`) or the CCD.

---

## 11. Open items — [Unverified]

1. Exact Protenix build/commit, checkpoint and CLI flags (incl. `--use_template true`, `--need_atom_confidence`) used for the PRETZEL outputs; evidence of a non-2.0.0 build: summary keys `chain_pair_pae_mean/min`.
2. Whether any Protenix release writes the documented `<name>_<seed>_sample_k.cif` naming.
3. gemmi behaviour on these files (nothing executed with gemmi here): `Structure.connections` from label-only / non-loop `_struct_conn`; entity-type assignment for HETATM single-residue chains; handling of quoted atom names.
4. biotite's rule for which inter-residue bonds reach `_struct_conn` (observed: declared bonds + backbone bonds touching non-standard residues); behaviour when there are no such bonds.
5. Code-level guarantee that summary per-chain arrays follow CIF chain order (verified numerically on 5 DEV cases via `chain_plddt`; length check on 143).
6. Everything in §1-§9 for the 142 TEST cases (not opened). The discovery routine must validate, not assume.
7. Lower-case or multi-character chain ids, `count > 1`, `ion`, SMILES/FILE ligands, DNA/RNA: allowed by Protenix/PRETZEL code but absent from DEV data.
8. Truncation of `9DBN_B` full_data (claimed in `docs/01_data_v3.md`; file exists, content not parsed here).
9. Whether a linker/cap chain should produce rows in the peptide-residue x receptor-residue output table (design decision, not a format fact).
