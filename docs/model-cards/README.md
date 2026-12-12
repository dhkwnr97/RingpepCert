# Model cards

| Bundle | Role | Scope |
|---|---|---|
| [RING](ring-v1.md) | Default when all required inputs are present | Protenix-v2 with five pose summaries and a bound receptor template |
| [Legacy B2](b2-dev-protenix-v2-v1.md) | Support-count baseline | Same engine and template condition, also works without summaries |
| `synthetic-fixture-v1` | Installation and regression tests | Fictional coordinates and hand-written probabilities |

All real-data estimates have provisional label support. A missing probability is
not a negative label. Read the bundle notice, scope and withholding reasons in the
report before interpreting the scores.
