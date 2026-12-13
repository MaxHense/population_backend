"""LocationService with the repository mocked: rounding and the shape of the answer, no database."""
import json
from unittest import mock

from app.repositories.location import LocationRepository
from app.services.location import MAX_CELLS, LocationService

POLYGON = "POLYGON ((0 0, 1 0, 1 1, 0 0))"
TRIANGLE = [[10, 50], [11, 50], [11, 51], [10, 50]]  # GeoJSON: [lng, lat], closed
TRIANGLE_LAT_LNG = [[50, 10], [50, 11], [51, 11]]


def repository(method, result):
    return mock.patch.object(LocationRepository, method, return_value=result)


def test_total_is_the_rounded_weighted_sum():
    with repository("get_population_by_polygon", 20.5):
        assert LocationService.get_population_by_polygon(POLYGON, 3035) == 21


def test_no_cell_touched_gives_none():
    with repository("get_population_by_polygon", None):
        assert LocationService.get_population_by_polygon(POLYGON, 3035) is None


def test_piece_carries_its_people_and_its_shape():
    shape = json.dumps({"type": "Polygon", "coordinates": [TRIANGLE]})
    with repository("get_cells_by_polygon", [(2.0, shape)]):
        assert LocationService.get_cells_by_polygon(POLYGON, 3035) == [
            {"population": 2.0, "polygon": TRIANGLE_LAT_LNG},
        ]


def test_too_many_cells_are_not_sent():
    shape = json.dumps({"type": "Polygon", "coordinates": [TRIANGLE]})
    with repository("get_cells_by_polygon", [(1.0, shape)] * (MAX_CELLS + 1)):
        assert LocationService.get_cells_by_polygon(POLYGON, 3035) is None
