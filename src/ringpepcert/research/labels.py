"""A2 label protocol. Preserve global altloc configurations and count-based completeness."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from ..io.hashing import sha256_file

LABEL_PROTOCOL = "a2-gate-port-v1"
OCC_MIN = 0.5
MAXC = 6.0


def load_ccd(path: Path, expected_sha256: str):
    if sha256_file(path) != expected_sha256:
        raise ValueError("CCD index digest mismatch")
    return json.loads(path.read_text(encoding="utf-8"))


def heavy(res):
    return [a for a in res if not a.is_hydrogen() and a.element.name not in ("H", "D")]


def complete(res, ccd):
    exp = ccd.get(res.name)
    if not exp:
        return False
    return len({a.name for a in heavy(res)}) >= len(exp)


def altloc_configs(residues):
    ls = {a.altloc for r in residues for a in heavy(r) if a.altloc not in ("", "\x00")}
    return sorted(ls) if ls else [""]


def pair_distances(pep, rec, conf):
    """returns (d_hi, d_all) matrices of shape (len(pep), len(rec))"""

    def arr(residues):
        xyz, idx, occ = [], [], []
        for i, r in enumerate(residues):
            for a in heavy(r):
                if a.altloc not in ("", "\x00") and a.altloc != conf:
                    continue
                xyz.append([a.pos.x, a.pos.y, a.pos.z])
                idx.append(i)
                occ.append(a.occ)
        return (np.asarray(xyz, float).reshape(-1, 3), np.asarray(idx, int), np.asarray(occ, float))

    px, pi, po = arr(pep)
    rx, ri, ro = arr(rec)
    n, m = len(pep), len(rec)
    d_hi = np.full((n, m), np.inf)
    d_all = np.full((n, m), np.inf)
    if len(px) == 0 or len(rx) == 0:
        return d_hi, d_all
    tp, tr = cKDTree(px), cKDTree(rx)
    pairs = tp.query_ball_tree(tr, MAXC)
    for a, lst in enumerate(pairs):
        if not lst:
            continue
        lst = np.asarray(lst, int)
        d = np.linalg.norm(rx[lst] - px[a], axis=1)
        ia, jb = pi[a], ri[lst]
        np.minimum.at(d_all, (ia, jb), d)
        ok = (po[a] >= OCC_MIN) & (ro[lst] >= OCC_MIN)
        if ok.any():
            np.minimum.at(d_hi, (ia, jb[ok]), d[ok])
    return d_hi, d_all


def labels_for(pep, rec, cutoffs, ccd):
    """-> dict cutoff -> int array (1 positive, 0 negative, -1 undetermined)"""
    if len(cutoffs) == 0 or any(not 0 < c <= MAXC for c in cutoffs):
        raise ValueError("Cutoffs must be inside the label search radius")
    n, m = len(pep), len(rec)
    comp_p = np.array([complete(r, ccd) for r in pep], bool)
    comp_r = np.array([complete(r, ccd) for r in rec], bool)
    comp = comp_p[:, None] & comp_r[None, :]
    confs = altloc_configs(list(pep) + list(rec))
    per_conf = []
    for c in confs:
        d_hi, d_all = pair_distances(pep, rec, c)
        per_conf.append((d_hi, d_all))
    out = {}
    for c in cutoffs:
        vals = []
        for d_hi, d_all in per_conf:
            v = np.full((n, m), -1, np.int8)
            v[d_hi <= c] = 1
            neg = (d_all > c) & comp
            v[neg & (v != 1)] = 0
            vals.append(v)
        if len(vals) == 1:
            out[c] = vals[0]
        else:
            stack = np.stack(vals)
            agree = (stack == stack[0]).all(0) & (stack[0] != -1)
            v = np.where(agree, stack[0], -1).astype(np.int8)
            out[c] = v
    return out
