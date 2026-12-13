"""POST / against a real PostGIS. Data is put in with SQL, the way the import scripts do it."""
import csv
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pyproj import Geod, Transformer
from sqlalchemy import create_engine, text
from testcontainers.community.postgres import PostgresContainer

from app.main import app
from tests.images import POSTGIS_IMAGE

ROOT = Path(__file__).parents[2]
ZENSUS = Path(__file__).parent / "resources" / "Test_Zensus.csv"  # 99 cells, 21008 people, EPSG:3035
LONDON_CELLS = [(530500, 180500, 100), (531500, 180500, 50)]       # British National Grid, EPSG:27700


@pytest.fixture(scope="module")
def client(monkeypatch_module):
    with PostgresContainer(POSTGIS_IMAGE, driver="psycopg") as pg:
        monkeypatch_module.setenv("DBURL", pg.get_connection_url())
        monkeypatch_module.chdir(ROOT)
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        engine = create_engine(pg.get_connection_url())
        with engine.begin() as conn, ZENSUS.open(encoding="utf-8") as file:
            conn.execute(text("INSERT INTO grid (id, name, cell_size_m, srid) VALUES "
                              "(1, 'Zensus', 1000, 3035), (2, 'UK', 1000, 27700)"))
            conn.execute(
                text("INSERT INTO location (grid_id, geom, population) "
                     "VALUES (1, ST_SetSRID(ST_MakePoint(:x, :y), 3035), :p)"),
                [{"x": float(r["x_mp_1km"]), "y": float(r["y_mp_1km"]), "p": int(r["Einwohner"])}
                 for r in csv.DictReader(file, delimiter=";")],
            )
            # a grid in another CRS: the import moves its cells to EPSG:3035
            conn.execute(
                text("INSERT INTO location (grid_id, geom, population) "
                     "VALUES (2, ST_Transform(ST_SetSRID(ST_MakePoint(:x, :y), 27700), 3035), :p)"),
                [{"x": x, "y": y, "p": p} for x, y, p in LONDON_CELLS],
            )
        engine.dispose()
        yield TestClient(app)


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as mp:
        yield mp


def count(client, polygon, srid=3035):
    response = client.post("/", json={"polygon_srid": srid, "polygon": polygon})
    assert response.status_code == 200
    return response.json()


AROUND_ZENSUS = ("POLYGON ((3989527 3589065, 4676576 3588708, "
                 "4715425 2693702, 3961852 2673737, 3989527 3589065))")
# the cell 4337000-4338000 / 2689000-2690000 (EPSG:3035) has 4 people and no neighbours
HALF_CELL = ("POLYGON ((4337000 2689000, 4337000 2690000, "
             "4337500 2690000, 4337500 2689000, 4337000 2689000))")


def cell_sum(cells):
    return sum(c["population"] for c in cells)


def test_whole_cells_count_fully(client):
    result = count(client, AROUND_ZENSUS)
    assert result["population"] == 21008
    assert len(result["cells"]) == 99
    assert cell_sum(result["cells"]) == 21008


def test_half_a_cell_counts_half_and_is_drawn_as_half(client):
    result = count(client, HALF_CELL)
    assert result["population"] == 2
    [cell] = result["cells"]
    assert cell["population"] == pytest.approx(2)
    to_wgs84 = Transformer.from_crs(3035, 4326)
    expected = sorted(to_wgs84.transform(y, x) for x, y in [
        (4337000, 2689000), (4337000, 2690000), (4337500, 2690000), (4337500, 2689000)])
    assert len(cell["polygon"]) == 4
    for got, want in zip(sorted(cell["polygon"]), expected):
        assert got == pytest.approx(want, abs=1e-6)


def test_share_is_the_real_area_not_the_bounding_box(client):
    triangle = "POLYGON ((4337000 2689000, 4338000 2689000, 4338000 2690000, 4337000 2689000))"
    [cell] = count(client, triangle)["cells"]
    assert cell["population"] == pytest.approx(2)


def test_small_polygon_counts_its_share(client):
    result = count(client, "POLYGON ((4337600 2689600, 4337600 2689900, "
                           "4337900 2689900, 4337900 2689600, 4337600 2689600))")
    [cell] = result["cells"]
    assert cell["population"] == pytest.approx(4 * 0.09)
    assert result["population"] == 0


def test_neighbours_touching_only_the_edge_do_not_count(client):
    cell = ("POLYGON ((4340000 2698000, 4341000 2698000, "
            "4341000 2699000, 4340000 2699000, 4340000 2698000))")
    result = count(client, cell)
    assert len(result["cells"]) == 1
    assert result["cells"][0]["population"] == result["population"]


def test_split_polygon_adds_up_to_the_whole(client):
    a, b, c, d = "4337700 2697300", "4343800 2697100", "4344200 2704600", "4337400 2704300"
    whole = count(client, f"POLYGON (({a}, {b}, {c}, {d}, {a}))")
    part1 = count(client, f"POLYGON (({a}, {b}, {c}, {a}))")
    part2 = count(client, f"POLYGON (({a}, {c}, {d}, {a}))")
    assert any(not float(cell["population"]).is_integer() for cell in part1["cells"])  # the diagonal cuts cells
    assert cell_sum(part1["cells"]) + cell_sum(part2["cells"]) == pytest.approx(cell_sum(whole["cells"]))


def test_total_matches_the_cells(client):
    a, b, c = "4337700 2697300", "4343800 2697100", "4344200 2704600"
    result = count(client, f"POLYGON (({a}, {b}, {c}, {a}))")
    assert result["population"] == round(cell_sum(result["cells"]))


def test_cell_cut_into_two_pieces_gives_two_entries_with_their_people(client):
    u_shape = ("POLYGON ((4337100 2689200, 4337300 2689200, 4337300 2690300, 4337700 2690300, "
               "4337700 2689200, 4337900 2689200, 4337900 2690500, 4337100 2690500, 4337100 2689200))")
    left, right = count(client, u_shape)["cells"]
    # each leg is 200 x 800 m of the cell, 16 % of its 4 people
    assert left["population"] == pytest.approx(4 * 0.16)
    assert right["population"] == pytest.approx(4 * 0.16)


def test_grid_from_another_crs_is_found_with_wgs84_polygon(client):
    london = "POLYGON ((-0.2 51.45, 0 51.45, 0 51.55, -0.2 51.55, -0.2 51.45))"
    result = count(client, london, srid=4326)
    assert result["population"] == 150
    assert len(result["cells"]) == 2
    (lat1, lng1), (lat2, lng2) = result["cells"][0]["polygon"][:2]
    _, _, side = Geod(ellps="WGS84").inv(lng1, lat1, lng2, lat2)
    assert side == pytest.approx(1000, abs=20)  # drawn in the size of its grid


def test_one_query_sums_all_grids(client):
    europe = "POLYGON ((-5 44, 20 44, 20 58, -5 58, -5 44))"
    assert count(client, europe, srid=4326)["population"] == 21008 + 150
