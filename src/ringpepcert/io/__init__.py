"""Input side of the tool: user paths, manifests, discovery of pose sets, pose reading, chain roles.

Nothing in this package writes to the input folder. ``poses`` is the only module that
imports gemmi; import the sub-modules directly (``ringpepcert.io.paths`` and so on) so
that path handling stays usable without loading the mmCIF parser.
"""

from __future__ import annotations
