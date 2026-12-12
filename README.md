# RingpepCert

RingpepCert reads five predicted poses of a cyclic peptide–receptor complex and
reports which residue pairs are close, how many poses support each contact and,
for supported inputs, the estimated probability of observing that contact in
an experimental structure.

**Version 1.0.0** runs locally on a CPU. It provides a command-line interface,
a Model Context Protocol (MCP) server and an English HTML report. The model's
label evidence remains **provisional**. See the [RING model card](docs/model-cards/ring-v1.md)
for held-out results, evaluation interruptions and limitations.

[Download a release](https://github.com/dhkwnr97/RingpepCert/releases) ·
[Installation guide](docs/INSTALL.md) · [Model cards](docs/model-cards/README.md)

## Try the synthetic example

From a source checkout with [uv](https://docs.astral.sh/uv/) installed, run

```sh
uv sync --locked
uv run ringpepcert validate examples/synthetic/cyc8_demo
uv run ringpepcert analyze examples/synthetic/cyc8_demo
```

Open the `report.html` path in the response. This example uses fictional coordinates
and hand-written probabilities to demonstrate the interface. The
[second example](examples/synthetic/README.md) demonstrates how the tool handles
a Protenix-style folder with no recorded template condition.

## Analyze a prediction

Supply the prediction folder or a `case.json` manifest. Keep all five pose files and
their matching summary files together. Validation asks for missing chain roles or
the receptor template condition. If you cannot verify that a bound receptor structure
was provided as a template, choose `unknown`.

```sh
uv run ringpepcert validate /path/to/predictions --condition unknown
uv run ringpepcert analyze /path/to/predictions --condition unknown
uv run ringpepcert bundles
```

| Input | Output |
|---|---|
| Protenix-v2, confirmed `holo_receptor_template_given`, five matching summaries | RING probabilities, distances and pose support |
| Same engine and condition, no summaries | Legacy B2 probabilities if compatible |
| Unknown template condition or no compatible bundle | Distances and pose support for readable inputs |
| Synthetic fixture | Illustrative probabilities |

Use `--bundle b2-dev-protenix-v2-v1` to request the legacy baseline explicitly.
The tool asks for missing information before running. Use the case handle returned
by validation to avoid repeating a declaration. Input changes require revalidation.

## Read the report

A candidate has a heavy-atom separation of at most 8 Å in at least one pose.
Pose support counts how many of the five poses bring the pair within 4.5 Å.
The estimated probability concerns a 4.5 Å contact in the experimental asymmetric
unit, conditional on the pair being observable and its label being determinable.

- The supplied poses define the candidate set. A true contact missed by all five
  poses may be absent from the report.
- The five poses can be correlated. Duplicate files trigger a warning.
- A withheld pair has no probability. Review the reason before interpreting it.
- A contact probability does not measure binding affinity, biological activity
  or the probability that the entire pose is correct.

Runs write JSON, CSV and HTML under `ringpepcert_out` by default. Use `--out` to
choose a different location. Run `ringpepcert report <run_id>` to retrieve a summary.
Standard output contains JSON and standard error contains human-readable messages.
Exit codes are 0 for success, 2 for input errors and 1 for internal errors.

## Local MCP server

Start `ringpepcert mcp /absolute/path/to/inputs` in a compatible client. Call
`validate_case`, `analyze_case` and `get_report` in that order. The server reads
local files from allowed directories. Check the client's data handling policy
before sharing results with a remote assistant.

## Development

```sh
uv sync --locked --extra research
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run python scripts/build_dist.py --out dist
```

Private data checks require the original research workspace. Public tests use
synthetic inputs. See [architecture](docs/ARCHITECTURE.md), [release decisions](docs/ROADMAP.md),
[technical notes](docs/research-notes/), and [packaging](packaging/README.md).
The [MIT license](LICENSE) applies to the software. Citation metadata is in
[CITATION.cff](CITATION.cff).
