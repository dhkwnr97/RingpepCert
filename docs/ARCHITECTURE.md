# Architecture

## Execution flow

The command-line interface and the local MCP server both call the same functions in
`core.py`. The MCP server restricts paths to allowed directories. The CLI can opt in
to the same restriction. A case handle binds the selected inputs, their hashes,
the declared condition and the role assignment. Revalidate after changing the files.

| Component | Responsibility |
|---|---|
| `settings.py`, `io/paths.py` | Resolve paths, configuration and allowed roots |
| `io/case.py`, `io/roles.py` | Identify a case, pair poses and summaries, validate chain roles |
| `geometry/` | Map residues across poses, compute distances, support and ring features |
| `predict/` | Validate bundles and checksums, enforce scope, calibrate and apply withholding rules |
| `report/` | Write English HTML, JSON and CSV outputs |
| `runs.py` | Store handles, run metadata and request IDs |
| `contracts.py` | Define the validated request, bundle and response schemas |

### Validation

`validate_case` accepts a manifest or a folder. A response with `needs_input`
includes the missing decision and any supported options. A known condition must be
declared by the caller. If a valid input has no compatible model, the tool can still
report geometric evidence. Duplicate pose files generate a warning and can inflate
support. Repeated files do not provide independent evidence.

### Geometry

The tool matches residues across five poses and uses heavy-atom distances within
each pose. It never compares raw coordinates across unaligned poses. A minimum
distance of 8 Å or less in any pose creates a candidate. A pose supports a contact
at 4.5 Å or less. Thresholds apply before display rounding. Features include the
ranked pose distance, support fractions, atom counts and distances to a declared
closure. Multi-chain peptides may lack a unique ring path.

The case-level agreement statistic is the median pairwise Jaccard index of contact
sets. Pose pairs with an empty union are omitted. No probability is withheld solely
because of this exploratory statistic.

### Scoring

A model is a JSON file accompanied by a SHA-256 manifest. Version 1 bundles use the
original feature schema. Version 2 bundles use the extended schema. A logistic member
uses its own training medians for missing continuous ring features, standardizes the
inputs and evaluates a linear score. Each member maps its score through its own
monotone calibration curve. The final probability is the arithmetic mean of the
calibrated probabilities. An input outside a calibration range is clipped and flagged.

Missing required features, failed mappings and policy decisions have separate
reason codes. Withheld rows have no probability field. The baseline maps the support
fraction directly through a single calibration curve.

### Output contract

| File | Contents |
|---|---|
| `result.json` | Full header, scored rows and withheld rows |
| `summary.json` | Header, including bundle identity, training summary, scope, hashes and warnings |
| `contacts_scored.csv` | Scored pairs with contact probabilities |
| `contacts_withheld.csv` | Unscored candidates with status and reason codes |
| `pair_features.csv` | Pose distances, support counts, features and row status |
| `report.html` | Human-readable local report |
| `run.json` | Run metadata and request identity |

The reader accepts v1 headers. New runs use v2 and reuse only compatible results.
Spreadsheet-sensitive CSV cells receive a leading apostrophe and line endings are
normalized. Use JSON for original identifiers. Stored reports remain unchanged when
a request reuses a result.

## Research boundary

The inference package loads numerical coefficients and calibration knots without
importing training libraries. The research modules use grouped cross-validation and
group-level resampling. Private split files, raw inputs and evaluation exports stay
outside the distribution. Release archives omit the research package.
See the [model card](model-cards/ring-v1.md) for eligibility, data limitations and results.
