"""Periodic XY range queries for slab geometries, including oblique cells."""

from itertools import product

import numpy as np
from scipy.spatial import cKDTree


class PeriodicIndex:
    """Wrap once and pad only the strips needed for a Cartesian query radius."""

    def __init__(self, xyz, lattice, radius, ids=None):
        self.radius = radius
        xy = np.asarray(lattice)[:2, :2]
        inverse = np.linalg.inv(xy)
        frac = (xyz[:, :2] @ inverse) % 1.0
        self.origin = np.column_stack((frac @ xy, xyz[:, 2]))
        if ids is None:
            ids = np.arange(len(xyz))
        else:
            ids = np.asarray(ids, dtype=int)
        # |delta_f[k]| <= |delta_r| times the norm of reciprocal column k.
        pad = radius * np.linalg.norm(inverse, axis=0) + 1e-12
        images, indices = [], []
        ranges = [range(-m, m + 1) for m in np.ceil(pad).astype(int)]
        for shift in product(*ranges):
            f = frac[ids] + shift
            sel = ids[np.all((f >= -pad) & (f <= 1 + pad), axis=1)]
            image = self.origin[sel].copy()
            image[:, :2] += shift @ xy
            indices.append(sel)
            images.append(image)
        self.xyz = np.concatenate(images)
        self.ids = np.concatenate(indices)
        self.tree = cKDTree(self.xyz)

    def near(self, i, radius=None):
        radius = self.radius if radius is None else radius
        if radius > self.radius:
            raise ValueError("Query exceeds periodic padding")
        here = self.origin[i]
        hits = self.tree.query_ball_point(here, radius)
        return self.ids[hits], self.xyz[hits] - here
