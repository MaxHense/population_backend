"""
module is the repository for location

The counting rule lives here, where the geometry is (EPSG:3035 is equal-area, areas in m²):
- a cell is the square around its centre, in the size of its grid
- a cell counts if its area overlaps the polygon; touching the polygon's edge is not enough
- it counts with population x (area inside the polygon / area of the cell), see _people
"""
from sqlmodel import select
from sqlalchemy import case, func, Float

from app.models.db import Location, Grid, STORAGE_SRID
from app.repositories.db import get_session

HALF_DIAGONAL = 0.7072  # of a square cell, a bit over sqrt(2)/2


def _people(population, cell_size_m, area_m2):
    """people of a cell living on area_m2 of it, spread evenly over the cell"""
    return population * area_m2 / (cell_size_m * cell_size_m).cast(Float)


def _cut(polygon: str, polygon_srid: int):
    """(area of each overlapping cell inside the polygon, that part as geometry, where)"""
    drawn = func.ST_Transform(
        func.ST_SetSRID(func.ST_GeomFromText(polygon), polygon_srid), STORAGE_SRID)
    cell = func.ST_Expand(Location.geom, Grid.cell_size_m / 2.0)
    inside = func.ST_CoveredBy(cell, drawn)
    # a cell fully inside needs no intersection
    cut = func.ST_CollectionExtract(func.ST_Intersection(cell, drawn), 3)
    shape = case((inside, cell), else_=cut)
    cell_m2 = (Grid.cell_size_m * Grid.cell_size_m).cast(Float)
    covered_m2 = case((inside, cell_m2), else_=func.ST_Area(shape))
    where = (
        func.ST_DWithin(Location.geom, drawn, Grid.cell_size_m * HALF_DIAGONAL),  # uses the index
        func.ST_Intersects(cell, drawn),
        ~func.ST_Touches(cell, drawn),
    )
    return covered_m2, shape, where


class LocationRepository:
    """
    class handles all database requests for locations
    """
    @staticmethod
    def get_population_by_polygon(polygon: str, polygon_srid: int):
        """
        return the people inside the polygon, not rounded; None if no cell overlaps
        """
        covered_m2, _, where = _cut(polygon, polygon_srid)
        people = _people(Location.population, Grid.cell_size_m, covered_m2)
        with get_session() as session:
            statement = select(func.sum(people)).join(Grid).where(*where)
            return session.exec(statement).first()

    @staticmethod
    def get_cells_by_polygon(polygon: str, polygon_srid: int, limit: int):
        """
        return (people inside the polygon, GeoJSON polygon in WGS84) of every piece of a cell
        inside the polygon (a cell cut into pieces gives one row per piece), at most limit rows
        """
        _, shape, where = _cut(polygon, polygon_srid)
        pieces = select(
            Location.population, Grid.cell_size_m, func.ST_Dump(shape).geom.label("piece"),
        ).join(Grid).where(*where).limit(limit).subquery()
        statement = select(
            _people(pieces.c.population, pieces.c.cell_size_m, func.ST_Area(pieces.c.piece)),
            func.ST_AsGeoJSON(func.ST_Transform(pieces.c.piece, 4326)),
        )
        with get_session() as session:
            return session.exec(statement).all()
