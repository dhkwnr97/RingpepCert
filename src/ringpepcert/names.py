"""The one place where the tool's names and schema identifiers are defined.

Every other module imports from here, so a rename touches this file only.
"""

from __future__ import annotations

TOOL_NAME = "RingpepCert"
PACKAGE_NAME = "ringpepcert"
CLI_NAME = "ringpepcert"
MCP_SERVER_NAME = "RingpepCert"
ENV_PREFIX = "RINGPEPCERT_"

# Environment variables read by the settings loader.
ENV_ALLOWED_DIRS = ENV_PREFIX + "ALLOWED_DIRS"  # os.pathsep-separated list of folders
ENV_STATE_DIR = ENV_PREFIX + "STATE_DIR"
ENV_BUNDLE_DIRS = ENV_PREFIX + "BUNDLE_DIRS"  # extra folders that hold model bundles
ENV_LANG = ENV_PREFIX + "LANG"
ENV_OUTPUT_DIR = ENV_PREFIX + "OUTPUT_DIR"  # run folders go here instead of next to the input

# Versioned schema identifiers. Bump the suffix when a contract changes shape.
SCHEMA_CASE = "ringpepcert.case.v1"
SCHEMA_ROLES = "ringpepcert.roles.v1"
SCHEMA_BUNDLE = "ringpepcert.bundle.v1"
SCHEMA_PAIRS_V1 = "ringpepcert.pairs.v1"
SCHEMA_PAIRS = "ringpepcert.pairs.v2"
SCHEMA_RESULT = "ringpepcert.result.v2"

# Folder created under the input folder when the caller does not choose an output folder.
DEFAULT_OUTPUT_DIRNAME = "ringpepcert_out"

# Fixed by the preregistration; a model bundle must carry the same values.
N_POSES = 5
CANDIDATE_RADIUS_A = 8.0

# The label cutoff c*: a residue pair is "in contact" when its minimum heavy-atom distance
# is at most this value. Selected by gate G5 and frozen in amendment A5, so it is a
# constant of the tool and not a setting. A model bundle states the cutoff it was fitted
# with, and a bundle that states another value is refused: its probabilities would answer
# a different question from the one the k_label column and the report text describe.
C_STAR_A = 4.5
EVIDENCE_ONLY_C_STAR_A = C_STAR_A  # run without a bundle: same cutoff, no probability

# Feature columns of ``ringpepcert.pairs.v1``. A bundle lists the subset it uses.
#
# The three closure columns are defined on the declared closures (``Roles.closures``) only;
# see ``geometry/closure.py``. For a peptide that the engine writes as several chains they
# depend on that segmentation: a bond through a linker chain counts as a closure, a segment
# attached only by a link that closes no ring has no value (NaN), and when two closures are
# equally near the lengths come from the first one declared.
FEATURE_COLUMNS_V1: tuple[str, ...] = (
    "k_label_frac",  # k_label / n_poses  (B2 raw score)
    "k8_frac",  # k8 / n_poses
    "min_distance_A",
    "median_distance_A",
    "max_distance_A",
    "range_distance_A",  # max - min over the five poses
    "rank1_distance_A",  # distance in the top-ranked pose (NaN without ranking scores)
    "n_atom_pairs_cstar_median",  # median over poses of heavy-atom pairs within c_star_A
    "seq_dist_to_closure",  # graph distance of the peptide residue to its nearest declared closure
    "closure_len_median_A",  # median over poses of that closure's atom-atom distance
    "closure_len_range_A",  # max - min over poses of that closure's atom-atom distance
)

# v2 preserves the original closure columns. The model-specific ring block is masked
# on segmented peptides because their graph distance depends on chain segmentation.
FEATURE_COLUMNS = FEATURE_COLUMNS_V1 + (
    "n_heavy_pep",
    "n_heavy_rec",
    "ring_seq_dist",
    "ring_len_median_A",
    "ring_len_range_A",
    "ring_feature_missing",
    "near_closure_x_range",
)
