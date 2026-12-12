# RING model card for RingpepCert 1.0.0

**The label evidence is provisional.** The prespecified RING model did not
demonstrate superiority over the support-count baseline on held-out data.
The software version describes the release, not the strength of the evidence.

## Intended use

RING estimates the probability that a cyclic peptide residue and a receptor
residue have heavy atoms within 4.5 Å in the experimental asymmetric unit.
The estimate is conditional on the pair coming within 8 Å in at least one of
five Protenix-v2 poses and on the reference contact being observable and
classifiable. Observability is unknown at inference time. An omitted pair or a
withheld probability provides no evidence of absence.

The benchmark used the bound receptor from the same deposition as a template.
Using a different template is an extrapolation. The scores do not measure
binding affinity, hydrogen bonding, efficacy or docking success. No claims
extend to Boltz-2, HighFold3 or AF3. Those evaluations remained sealed.

## Model and deployment

The generic model (GEN) uses nine inputs including pose support, distances
and atom counts. RING adds ring geometry, missingness indicators and contacts
near the closure. Only the three continuous ring features allow imputation
using training-set weighted medians. The model requires five pose summaries.
Review warnings about duplicate poses and calibration limits. Repeated poses
can distort support counts. Values outside the calibration range receive the
nearest endpoint probability and a warning.

The released bundle is the mean of five calibrated predictions for seed
20261205 with regularization parameter 0.01. The model, seed and deployment
rule were chosen before TEST. The bundle retains its original pre-evaluation
notice and its `provisional_dev` status.

- Bundle ID `rp-ring-dev-protenix-v2-s20261205`
- SHA-256 `1ee839de5fde5fc6dee3ec2fb13366ed0df0818f8aea1bda27f76189324ce945`
- Pre-evaluation manifest (FREEZE v5) SHA-256 `1223a5863e2f2a6fd99927ecb438ff66647d061c558751433159e2a0bb5b9056`

## Evaluation

The split follows the source benchmark groups. Unknown labels were excluded
from scoring. Both models used identical rows within each comparison.

| Split | Groups | Cases | Candidates | Classifiable pairs | Positive pairs |
|---|---:|---:|---:|---:|---:|
| DEV | 55 | 143 | 46,108 | 40,763 | 4,323 |
| TEST | 55 | 142 | 44,373 | 41,381 | 3,283 |

Lower Brier scores indicate smaller squared probability errors. We averaged
losses over pairs within each case, cases within each group and groups with
equal weight. We averaged losses across ten seeds (20261205 through 20261214).
The 95% percentile intervals use 10,000 paired group bootstrap samples with
seed 20261205. They condition on fixed predictions and omit refitting
uncertainty. DEV used grouped five-fold outer and inner splits.

| Comparison | B2 | GEN | RING | B2 minus RING (95% interval) |
|---|---:|---:|---:|---:|
| DEV cross-validation | 0.067651 | 0.067717 | 0.066468 | 0.001183 (−0.002147 to 0.004356) |
| TEST primary | 0.059831 | 0.059763 | 0.060934 | −0.001103 (−0.003535 to 0.000992) |

The primary B2 comparator was refitted under the evaluation protocol.
The [legacy B2 bundle](b2-dev-protenix-v2-v1.md) remains available for
compatibility and was not the comparator. On TEST, GEN minus RING was
−0.001171 (95% interval −0.003939 to 0.001117). Neither contrast established
a benefit from adding ring features.

**The shipped bundle alone scored 0.061074 on TEST.** Its weighted average
precision was 0.6070 at a weighted prevalence of 0.1177. Mean precision
among the top five was 0.4695. At a probability threshold of 0.5, recall
was 0.3384 against a candidate-set ceiling of 0.6414. The median case-level
candidate recall fell from 0.9636 on DEV to 0.7276 on TEST. Even good
ranking within the candidate set cannot recover contacts outside it.

### Sensitivity and reference analyses

- Requiring the optional B3 confidence data left 41,031 TEST pairs. Brier
  scores were 0.059810 for B2, 0.060903 for RING and 0.071155 for B3.
- Excluding six TEST pairs with a receptor component mismatch gave a B2
  minus RING difference of −0.001105. Excluding 17 such pairs on DEV
  gave 0.001176.
- After locking the primary results, we randomized all 285 cases into five
  folds using seed 20261205. With equal case weights, B2 scored 0.062260,
  GEN 0.061735 and RING 0.061747. Related cases could cross folds. This
  descriptive analysis cannot serve as independent validation and did
  not affect the released bundle.

## Label reliability and evaluation history

Agreement between deposited and re-refined structures depended on which
entries qualified. The confirmed set contained 18 PDB entries, below the
required 20. The provisional set included nine more entries whose independent
publication status remained unresolved after the final check.

| Evidence set | Entries | Cohen’s κ (95% interval) | κ at resolution ≤ 3 Å |
|---|---:|---:|---:|
| Confirmed | 18 | 0.7605 (0.5372 to 0.8900) | 0.7480 |
| Provisional | 27 | 0.7048 (0.4361 to 0.8548) | 0.6748 |

Both intervals include 0.70. Correcting a lookup key changed the provisional
estimate from 0.678 to 0.7048. The unresolved entries were 7YB8, 7YB9, 7YBB,
7YBC, 8Y9V, 9IFM, 9JPB, 9NCN and 9S3E.

Some TEST depositions contributed to the reference reproducibility study.
An earlier gate exposed a TEST median of 0.715. The split stayed fixed.
The per-pose B2 threshold rule was added during development under amendment
A4. We could not verify the exact upstream checkpoint or exclude temporal
overlap with its training data. These limitations preclude a claim of fully
independent external validation.

Three authorized attempts produced one completed evaluation. The first two
stopped at the receptor component agreement check for `29QJ_D` and
`9RA5_D`, respectively, before scoring. A correspondence audit across all
142 cases checked unique positions, agreement across five poses and peptide
identity. In the two flagged cases, 49 and 46 receptor positions mapped
uniquely, respectively. The only discrepancy in each was ACE versus UNK at
position 1 of chain A. The third attempt retained the positional mapping,
experimental labels and mismatch flags. No model was refitted for the retry.

The public evaluator preserves the original stop rule. Reproduction of the
third attempt requires the two documented exceptions and the private
approval records, manifests and benchmark files. These inputs are excluded
from the distribution.
