"""Frozen gate controls. Distances outside the search radius receive the B1 cap."""

from __future__ import annotations

import json

import numpy as np
from scipy.spatial import cKDTree

from .labels import heavy

B1_CAP = 20.0


def pose_dist(ps, pep_items, rec_items, n, m, radius):
    """min heavy-atom distance matrix for one pose, inf beyond radius."""

    def arr(items):
        xyz, idx = [], []
        for i, (mc, j) in enumerate(items):
            lst = ps.get(mc)
            if lst is None or j >= len(lst):
                continue
            for a in heavy(lst[j]):
                xyz.append([a.pos.x, a.pos.y, a.pos.z])
                idx.append(i)
        return np.asarray(xyz, float).reshape(-1, 3), np.asarray(idx, int)

    D = np.full((n, m), np.inf)
    px, pi = arr(pep_items)
    rx, ri = arr(rec_items)
    if len(px) == 0 or len(rx) == 0:
        return D
    for a, lst in enumerate(cKDTree(px).query_ball_tree(cKDTree(rx), radius)):
        if not lst:
            continue
        lst = np.asarray(lst, int)
        d = np.linalg.norm(rx[lst] - px[a], axis=1)
        np.minimum.at(D, (pi[a], ri[lst]), d)
    return D


def rank1_index(summaries):
    best, bi = -np.inf, 0
    for k, p in enumerate(summaries):
        if not p.exists():
            continue
        v = json.loads(p.read_text(encoding="utf-8")).get("ranking_score")
        if v is not None and float(v) > best:
            best, bi = float(v), k
    return bi, (None if best == -np.inf else best)


def residue_tokens(path, pep_items, rec_items, n, m, pose):
    """-> (n,m) max contact_probs, or None when full_data is absent."""
    if not path.exists():
        return None
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        # a truncated full_data file: B3 is simply absent for this case, which
        # gonogo.yaml's comparison_set already provides for. Recorded, not fixed:
        # data/raw is read-only by instruction.
        return None
    cp = np.asarray(d["contact_probs"], float)
    a2t = np.asarray(d["atom_to_token_idx"], int)
    pos = 0
    chain_res = {}
    for name, residues in pose.items():
        chain_res[name] = []
        for r in residues:
            k = len(list(r))
            chain_res[name].append((pos, pos + k))
            pos += k
    if pos != len(a2t):
        return None

    def toks(items):
        out = []
        for mc, j in items:
            rng = chain_res.get(mc)
            if rng is None or j >= len(rng):
                out.append(np.array([], int))
                continue
            a, b = rng[j]
            out.append(np.unique(a2t[a:b]))
        return out

    tp, tr = toks(pep_items), toks(rec_items)
    P = np.full((n, m), np.nan)
    for i, ti in enumerate(tp):
        if ti.size == 0:
            continue
        sub = cp[np.ix_(ti, np.arange(cp.shape[1]))]
        for j, tj in enumerate(tr):
            if tj.size:
                P[i, j] = sub[:, tj].max()
    return P
