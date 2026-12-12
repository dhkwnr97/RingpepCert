---
name: ringpepcert-contact-report
description: Use RingpepCert to analyze five local poses of a cyclic peptide and its receptor. Validate the input folder or case.json, then report residue contacts, pose support and available probabilities. Use this skill for a contact report on existing predictions. It cannot generate a new structure.
license: MIT
compatibility: Needs the RingpepCert local MCP server (tools validate_case, analyze_case and get_report) running on the user's computer. The server reads pose files from local folders, so the skill does not work in a session that cannot reach that computer.
metadata:
  author: Gerard HAN
  version: "0.0.0"
---

# RingpepCert contact report

RingpepCert computes every number. This skill says which tools to call and how to report
what they return. It never asks you to calculate anything.

## Tools

Call three tools in this order: `validate_case`, then `analyze_case`, then `get_report`.
A host may show them with a prefix (in Claude Code:
`mcp__plugin_ringpepcert_ringpepcert__validate_case`). Match on the short name.

## Steps

1. Take the absolute path of the input folder, or of a `case.json` file, from the user's
   message. If the message has no path, ask for one. Pass the path to the tool unchanged:
   keep the Windows or POSIX form the user wrote, keep spaces and Korean characters, and
   do not shorten or complete it.
2. Call `validate_case` with `path`. Then act on `status`:
   - `supported`: go on with the returned `case_handle`.
   - `needs_input`: ask the user the question in `questions` and show its options. Call
     `validate_case` again with the answer in the argument that `how_to_answer` names.
     Do not guess chain ids, a case name or a condition. A `declare_condition` question
     asks what was given to the prediction engine; only the user can answer it, and
     `unknown` is a valid answer. It comes back for a Protenix folder, because the files
     do not record whether a receptor template was used. Ask the user in plain words, for
     example: "Did the prediction receive an experimentally determined structure of the
     receptor, in a peptide-bound (holo) form, as a template?" Pass
     `holo_receptor_template_given` only when the user says yes. Pass `unknown` when the
     user says no, gave another kind of template or does not know; the result is then
     evidence-only. Never pick the condition yourself and do not infer it from file or
     folder names.
   - `unsupported` with a `case_handle`: tell the user that no probabilities exist for
     this input (the reason is in `warnings`), then continue with `analyze_case` and
     `get_report` and present the result as evidence-only (pose counts and distances).
   - `input_unreadable`, or any entry in `errors`: give the user the message and the hint
     of each error and stop. The hint is the next action. For `path_not_allowed`, the hint
     names the allowed folders and the setting that changes them. Do not try other paths
     and do not edit the input files.
   Pass on every entry of `warnings`. When the chain roles were inferred, say which
   chains were taken as the peptide and as the receptor.
3. Call `analyze_case` with the `case_handle` and keep the `run_id`. If `status` is
   `failed`, give the user the errors. For `stale_handle`, call `validate_case` again.
4. Call `get_report` with the `run_id`.

## What to report

Write the report in English. Report these items in this order.

1. The bundle notice, first, when one of these holds:
   - `header.bundle_kind` is `synthetic_fixture`. Open the answer by saying that the model
     bundle is a synthetic example and that its probabilities are not evidence about any
     real complex. Give `header.bundle_notice`.
   - If `header.bundle_kind` is `provisional_dev`, open with the bundle notice. For RING,
     explain that the label evidence remains provisional and that the held-out analysis
     did not establish superiority over the support-count baseline. State the engine and
     template condition. The benchmark used a bound receptor from the same deposition.
   - `header.bundle_kind` is `baseline_b2_dev`. Open the answer by saying that the
     probabilities come from the B2 baseline bundle (`header.bundle_id`): the share of the
     five poses with the pair within 4.5 A, calibrated on the DEV half of the project's
     benchmark only. Say that it was not evaluated on TEST, that its label basis is
     provisional (`header.label_basis`), and that it applies only because the user
     declared the condition `header.condition`. Say also that the benchmark predictions it
     was calibrated on were given the receptor structure from the same experimental entry
     as template, so with a template taken from another structure the probabilities are an
     extrapolation. Give `header.bundle_notice`. It is not a
     synthetic example and not a final or validated model; do not call it either.
   - `header.bundle_id` is null. Open the answer by saying that the run is evidence-only:
     it has pose counts and distances and no probabilities.
   For any other bundle kind, give the bundle id, the bundle kind and the notice after the
   table instead.
2. Where the output files are: `report_path` (the `report.html` file) and the CSV files in
   `files` (`contacts_scored.csv`, `contacts_withheld.csv`, `pair_features.csv`). Give the
   paths as returned.
3. The top contacts as a table, one row per entry of `scored`, in the order returned:

   | Peptide residue | Receptor residue | p_contact | Poses in contact |
   |---|---|---|---|
   | `peptide_residue_id` | `receptor_residue_id` | `p_contact` | `k_label` out of 5 |

   If `scored_truncated` is true, say that the full list is in `contacts_scored.csv`. In
   an evidence-only run `scored` is empty: show no probability column. You may list rows
   of `withheld` with `k_label` and `median_distance_A`, named as pose-support evidence
   and not as predicted contacts.
4. How many pairs were withheld (`header.withheld_count`) and why
   (`header.withheld_by_reason`). A withheld pair has no probability. Never present one as
   a predicted contact.
5. Every line of `interpretation`. These lines state what the numbers mean and where
   their limits are. Translate them if the user writes in another language; do not drop
   or add content.

## Rules

- Never compute, estimate, round, re-rank or infer a contact or a probability yourself,
  and do not read the pose files to do so. Every number in the answer comes from a tool
  result, as returned.
- If the three tools are not available in this conversation, say so and say how to enable
  them. Claude Desktop chat: install the RingpepCert extension (`.mcpb` file) under
  Settings > Extensions. Cowork and Claude Code: enable the RingpepCert plugin and check
  that `uv` is installed. Codex: add the `[mcp_servers.ringpepcert]` entry to
  `config.toml`. Do not attempt the analysis without the tools.
- Do not write, move or delete files. The tools write the run folder.
