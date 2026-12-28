"""GHS-POP cache validation, orphan parts and blocked weight accumulation."""

from pathlib import Path

import numpy as np
import pytest

from worker.cache_files import clean_orphan_parts, part_path, write_manifest
from worker.weights import accumulate, peru_population


def _write_pop(path: Path, data: np.ndarray):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.transform import from_origin

    transform = from_origin(-81.6, 0.0, 0.05, 0.05)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=data.shape[0],
        width=data.shape[1],
        count=1,
        dtype="float32",
        transform=transform,
        crs="EPSG:4326",
    ) as dst:
        dst.write(data.astype("float32"), 1)
    write_manifest(path, width=data.shape[1], height=data.shape[0], dtype="float32")


def test_block_weights_match_full_window(tmp_path):
    gpd = pytest.importorskip("geopandas")
    pytest.importorskip("shapely")
    from shapely.geometry import box

    from worker.weights import era5_axes

    pop_path = tmp_path / "pop.tif"
    data = np.zeros((24, 24), dtype="float32")
    data[3:10, 4:12] = 5
    data[12:18, 8:16] = 2
    _write_pop(pop_path, data)
    districts = gpd.GeoDataFrame(
        {"ubigeo": ["010101", "010102"]},
        geometry=[box(-81.5, -0.55, -81.2, -0.15), box(-81.25, -0.95, -80.9, -0.55)],
        crs="EPSG:4326",
    )
    lats, lons = era5_axes()
    blocked, _ = accumulate(districts, pop_path, lats, lons, 0.1, block_rows=5)
    full, _ = accumulate(districts, pop_path, lats, lons, 0.1, block_rows=24)
    def keyed(rows):
        return {(r["ubigeo"], r["i"], r["j"]): round(r["w_pop_reassigned"], 10) for r in rows}

    assert keyed(blocked) == keyed(full)


def test_truncated_mosaic_is_discarded_and_regenerated(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    mosaic = cache / "ghspop_e2020_3ss_peru.tif"
    data = np.ones((8, 8), dtype="float32")
    _write_pop(mosaic, data)
    raw = mosaic.read_bytes()
    mosaic.write_bytes(raw[: max(64, len(raw) // 3)])

    rebuilt = {"called": False}

    def fake_write(src, dest):
        rebuilt["called"] = True
        _write_pop(dest, np.full((4, 4), 3, dtype="float32"))

    class Dummy:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    rasterio = pytest.importorskip("rasterio")
    real_open = rasterio.open

    def opener(path, *args, **kwargs):
        if isinstance(path, str) and str(path).startswith("/vsicurl/"):
            return Dummy()
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("worker.weights._write_mosaic", fake_write)
    monkeypatch.setattr("rasterio.open", opener)
    monkeypatch.setattr("rasterio.Env", lambda **k: Dummy())
    path = peru_population(cache)
    assert rebuilt["called"] is True
    assert path == mosaic
    assert mosaic.is_file()


def test_orphan_part_files_are_removed_at_startup(tmp_path):
    cache = tmp_path / "national-cache"
    cache.mkdir()
    orphan = part_path(cache / "ghspop_e2020_3ss_peru.tif")
    orphan.write_bytes(b"partial")
    removed = clean_orphan_parts(cache)
    assert str(orphan) in removed
    assert not orphan.exists()
