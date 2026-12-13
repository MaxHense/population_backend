"""
Domain Abfrage: how many people live inside a polygon.

The counting rule (areal weighting: a cell counts with the share of its area inside the polygon)
is computed where the geometry is, in PostGIS (app.repositories.location). Here: the whole number.
"""
from math import floor


def total(weighted_sum: float | None) -> int | None:
    """whole people, rounded half up, once at the end; None if no cell overlaps the polygon"""
    return None if weighted_sum is None else floor(weighted_sum + 0.5)
