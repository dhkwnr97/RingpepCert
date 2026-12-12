# B2 baseline for Protenix-v2

**PROVISIONAL** · `b2-dev-protenix-v2-v1` · SHA-256
`be3f2eefe9b2bccb37062bd4cf8ab60cd8d31b3582af799d067a1376ded33418`

## 1. Intended use

This legacy baseline converts the fraction of five poses supporting a contact into
an estimated probability. Use it only for Protenix-v2 predictions generated with an
experimental structure of the bound receptor as a template. The calibration data
used the receptor from the same experimental entry. Other templates require extrapolation.

## 2. Outcome

A candidate has a minimum heavy-atom separation of at most 8 Å in at least one pose.
The event is an experimental separation of at most 4.5 Å in the asymmetric unit.
The probability is conditional on both residues being observable and the label
being determinable. A prediction alone cannot establish either condition.

## 3. Calibration population

The DEV comparison set included 41,775 pairs from 142 cases, including 1,856 rows
for attached components in 75 cases. The tool normally excludes these components.
Dropping them changed the observed rate at each support level by at most 0.0024.
The tool produced 44,479 candidates on these cases. Of these, 4,560 had no
determinate label, including 2,965 unobserved receptor residues at the pair level
and 1,595 ambiguous labels. Extrapolation reached 83% in two cases.

## 4. Validation

Group-held-out DEV Brier score was 0.0681 (95% interval 0.0581–0.0787).
The stored isotonic curve uses the entire legacy development set. This artifact
was never scored on TEST. The comparator in the [RING study](ring-v1.md)
was refitted on the current candidate population with hierarchical weights.

## 5. Calibration table

| Supporting poses | Pairs | Contacts | Probability |
|---|---|---|---|
| 0 | 30,952 | 873 | 0.0282 |
| 1 | 4,261 | 321 | 0.0753 |
| 2 | 1,420 | 152 | 0.1070 |
| 3 | 748 | 171 | 0.2286 |
| 4 | 662 | 210 | 0.3172 |
| 5 | 3,732 | 2,821 | 0.7559 |

## 6. Label reliability

After a search-key correction, agreement rose from κ = 0.678 to 0.7048 for the
provisional 27-entry pool. Agreement was 0.7605 for the 18 confirmed entries,
below the required sample size of 20. The provisional interval [0.436, 0.855]
includes the 0.70 threshold. The project added the pose-level threshold during
the gate analysis and saw the aggregate TEST recall median before model evaluation.
