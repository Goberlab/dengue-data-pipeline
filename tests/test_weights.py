"""National climate weights and CHIRPS district aggregation on tiny fixtures."""

import numpy as np
import pytest

from worker.precip import district_day
from worker.weights import accumulate, era5_axes


def test_accumulate_reassigns_and_normalizes(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    gpd = pytest.importorskip("geopandas")
    pytest.importorskip("shapely")
    from rasterio.transform import from_origin
    from shapely.geometry import box

    pop_path = tmp_path / "pop.tif"
    transform = from_origin(-81.6, 0.0, 0.05, 0.05)
    data = np.zeros((20, 20), dtype="float64")
    data[2:6, 2:6] = 4
    with rasterio.open(
        pop_path,
        "w",
        driver="GTiff",
        height=20,
        width=20,
        count=1,
        dtype="float64",
        transform=transform,
        crs="EPSG:4326",
    ) as dst:
        dst.write(data, 1)
    districts = gpd.GeoDataFrame(
        {"ubigeo": ["010101"]},
        geometry=[box(-81.5, -0.3, -81.3, -0.1)],
        crs="EPSG:4326",
    )
    lats, lons = era5_axes()
    rows, missing = accumulate(districts, pop_path, lats, lons, 0.1)
    assert not missing
    assert rows and abs(sum(r["w_pop_reassigned"] for r in rows) - 1) < 1e-6
    assert {r["ubigeo"] for r in rows} == {"010101"}


def test_chirps_district_day_requires_half_the_weight():
    weights = {"010101": ([0, 0], [0, 1], np.array([0.6, 0.4]))}
    grid = np.array([[1.0, np.nan], [0.0, 0.0]])
    assert district_day(grid, weights)["010101"] == 1.0
    empty = np.array([[np.nan, np.nan], [0.0, 0.0]])
    assert district_day(empty, weights)["010101"] is None
