# Release history and research decisions

## Version 1.0.0

The first RING release targets one engine and one template condition. The project
selected RING, the deployment seed and the comparison populations before fitting
the new features. The legacy B2 bundle remains available for compatibility.
See the [model card](model-cards/ring-v1.md) for the evaluation history.

| Phase | Deliverable |
|---|---|
| P1 | Local CLI and MCP tools, synthetic inputs and packaging |
| P2 | Baseline calibration, data separation and regression checks |
| P3 | Frozen feature schema, grouped fitting, model comparison and reproducible bundles |
| P4 | Held-out evaluation and a separate case-randomized reference analysis |

### Decisions and limitations

- The primary comparison uses candidates that both B2 and RING can score. A secondary
  comparison also requires the optional confidence data used by B3.
- The deployment bundle has five calibrated members from the first of ten seeds.
  The primary scientific analysis averages losses across seeds.
- Identical pose files trigger a warning. Missing or ambiguous reference labels
  are excluded from scoring in the benchmark.
- Other prediction engines remain outside the evaluated scope. Inputs from these
  engines may still yield distances and support counts.
- The release uses English reports and preserves Unicode filesystem support.
- Priorities for future versions include independent external evaluation, better
  handling of closure annotations across chains and testing additional engines.

## Earlier releases

Version 0.1.0 introduced the local workflow and synthetic demonstration. Development
version 0.2.0.dev0 added the DEV-calibrated B2 bundle. The legacy model card records
its original calibration population and limitations.

## Repository policy

Public materials include inference and research code, tests, synthetic inputs,
model cards, packaging files and selected technical notes. Raw predictions, reference
coordinates, unpublished split manifests, local approval records and per-case results
remain private. Software is distributed under the [MIT license](../LICENSE).
