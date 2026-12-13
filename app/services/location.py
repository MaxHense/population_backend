"""
module holds the service for locations
"""
import json

from app.domain.query import total
from app.repositories.location import LocationRepository


MAX_CELLS = 2000  # more cells are not sent to the browser, the total is still returned


def _ring(geojson: str) -> list[list[float]]:
    """outer ring of a GeoJSON polygon as [[lat, lng], ...], without the closing point"""
    return [[lat, lng] for lng, lat in json.loads(geojson)["coordinates"][0][:-1]]


class LocationService:
    """
    this class is the service for locations
    """
    @staticmethod
    def get_population_by_polygon(polygon: str, polygon_srid: int):
        """
        returns the whole people inside the polygon, over all grids; None if no cell overlaps
        """
        return total(LocationRepository.get_population_by_polygon(polygon, polygon_srid))

    @staticmethod
    def get_cells_by_polygon(polygon: str, polygon_srid: int):
        """
        counted pieces of cells of all grids as
        {population: people inside the polygon (not rounded),
         polygon: the piece of the cell inside the polygon as [[lat, lng], ...]},
        None if more than MAX_CELLS
        """
        rows = LocationRepository.get_cells_by_polygon(polygon, polygon_srid, MAX_CELLS + 1)
        if len(rows) > MAX_CELLS:
            return None
        return [{"population": people, "polygon": _ring(shape)} for people, shape in rows]
