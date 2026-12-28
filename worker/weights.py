"""Build cached national climate weights from INEI districts and GHS-POP E2020."""

from __future__ import annotations

import argparse
import json
import os
import time
import traceback
import urllib.request
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from dengue_panel.manifest import check, json_bytes

from .cache_files import (
    clean_orphan_parts,
    discard,
    part_path,
    reusable_raster,
    write_manifest,
)
from .gdal_env import configure_gdal_env, gdal_error_text, rasterio_env_options, vsicurl
from .weather import event, sha

DISTRICT_URL = "https://ide.inei.gob.pe/files/Distrito.rar"
DISTRICT_RAR_SHA256 = "ae22428029000d801b3d68afd0914ba94ca40a789a9b56231f6131a75abb9654"
DISTRICT_GPKG_SHA256 = "b4b6485e4161ce4413bf118f39411071f7627d979a4c271acb35103f1d3e2756"
ERA5_WEIGHTS_SHA256 = "643f934708603acd14651c54f43e0c68912f706ece49a5c52fb250d9efe70787"
CHIRPS_WEIGHTS_SHA256 = "484734e18066bd16cbcea2046e5cc57d7b0a429ab4a823a8ea01012ae56533b9"
# Official JRC tiles are preferred. The JRC FTP was unavailable on 2026-12-28;
# this CC-BY-4.0 COG is the same GHS-POP R2023A E2020 3 arc-second grid.
GHSL_COG = "https://s3-west.nrp-nautilus.io/public-population/ghs-pop-2020-cog.tif"
GHSL_TILES = (
    "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/"
    "GHS_POP_GLOBE_R2023A/GHS_POP_E2020_GLOBE_R2023A_4326_3ss/V1-0/tiles/"
)
PERU_BOUNDS = (-81.6, -18.6, -68.5, 0.1)  # west, south, east, north
ERA5_STEP = 0.1
CHIRPS_STEP = 0.05
WEIGHT_SCHEMA = pa.schema(
    {
        "grid": pa.string(),
        "ubigeo": pa.string(),
        "i": pa.int32(),
        "j": pa.int32(),
        "lat": pa.float64(),
        "lon": pa.float64(),
        "w_pop_reassigned": pa.float64(),
    }
)


def era5_axes():
    lats = np.round(np.arange(0.0, -18.51, -ERA5_STEP), 10)
    lons = np.round(np.arange(-81.6, -68.59, ERA5_STEP), 10)
    return lats, lons


def chirps_axes():
    lats = np.round(np.arange(0.05, -18.56, -CHIRPS_STEP), 10)
    lons = np.round(np.arange(-81.55, -68.54, CHIRPS_STEP), 10)
    return lats, lons


def download(url: str, dest: Path, expected: str | None = None, *, retries: int = 5) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (expected is None or sha(dest) == expected):
        return dest
    tmp = part_path(dest)
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Goberlab-dengue-data-pipeline/1"})
            with urllib.request.urlopen(request, timeout=180) as response, tmp.open("wb") as out:
                while chunk := response.read(1024 * 1024):
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            if expected:
                check(sha(tmp) == expected, f"Checksum mismatch for {dest.name}")
            os.replace(tmp, dest)
            return dest
        except Exception as exc:  # noqa: BLE001 - retry transient HTTP failures
            last_error = exc
            if tmp.exists():
                tmp.unlink()
            event(
                "download-retry",
                url=url,
                attempt=attempt,
                error=type(exc).__name__,
                message=str(exc),
            )
            if attempt < retries:
                time.sleep(min(30, 2 ** attempt))
    raise RuntimeError(f"Download failed for {dest.name}: {last_error}") from last_error


def load_districts(gpkg: Path):
    import geopandas as gpd

    frame = gpd.read_file(gpkg)
    frame["ubigeo"] = frame["ubigeo"].astype(str).str.zfill(6)
    check(frame["ubigeo"].is_unique, "Duplicate district polygons")
    return frame.sort_values("ubigeo").reset_index(drop=True)


BLOCK_ROWS = 256
MOSAIC_NAME = "ghspop_e2020_3ss_peru.tif"
COG_NAME = "ghs-pop-2020-cog.tif"


def _open_cog(path_or_url: str):
    import rasterio

    configure_gdal_env()
    return rasterio.Env(
        GDAL_HTTP_MAX_RETRY=5,
        GDAL_HTTP_RETRY_DELAY=2,
        GDAL_HTTP_TIMEOUT=60,
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
        GDAL_CURL_CA_BUNDLE=os.environ.get("GDAL_CURL_CA_BUNDLE"),
        CURL_CA_BUNDLE=os.environ.get("CURL_CA_BUNDLE"),
    ), rasterio.open(path_or_url)


def _write_mosaic(src, mosaic: Path) -> None:
    import rasterio
    from rasterio.windows import Window, from_bounds

    west, south, east, north = PERU_BOUNDS
    # Keep the same fractional window the original full read used, so the
    # pinned climate weights stay aligned with the GHS-POP mosaic.
    window = from_bounds(west, south, east, north, src.transform)
    height, width = int(round(window.height)), int(round(window.width))
    transform = src.window_transform(window)
    profile = src.profile
    profile.update(
        height=height,
        width=width,
        transform=transform,
        compress="deflate",
        dtype="float32",
        tiled=True,
        blockxsize=256,
        blockysize=256,
    )
    tmp = part_path(mosaic)
    if tmp.exists():
        tmp.unlink()
    with rasterio.open(tmp, "w", **profile) as dst:
        for row0 in range(0, height, BLOCK_ROWS):
            rows = min(BLOCK_ROWS, height - row0)
            src_window = Window(window.col_off, window.row_off + row0, window.width, rows)
            data = src.read(1, window=src_window).astype("float32")
            if data.shape != (rows, width):
                data = src.read(
                    1,
                    window=Window(window.col_off, window.row_off + row0, width, rows),
                    out_shape=(rows, width),
                ).astype("float32")
            dst.write(data, 1, window=Window(0, row0, width, rows))
    os.replace(tmp, mosaic)
    write_manifest(
        mosaic,
        width=int(window.width),
        height=int(window.height),
        dtype="float32",
        source=GHSL_COG,
    )


def peru_population(cache: Path):
    """Window-read GHS-POP for Peru in float32 blocks. Prefer a validated mosaic."""
    import rasterio

    cache.mkdir(parents=True, exist_ok=True)
    clean_orphan_parts(cache)
    mosaic = cache / MOSAIC_NAME
    if reusable_raster(mosaic):
        return mosaic
    if mosaic.exists() or mosaic.with_name(mosaic.name + ".json").exists():
        event("ghspop-cache-invalid", path=str(mosaic))
        discard(mosaic)
    configure_gdal_env()
    errors = []
    try:
        with rasterio.Env(**rasterio_env_options()):
            with rasterio.open(vsicurl(GHSL_COG)) as src:
                _write_mosaic(src, mosaic)
        event("ghspop-mosaic-ready", path=str(mosaic), source="vsicurl")
        return mosaic
    except Exception as exc:  # noqa: BLE001 - fall back to a local COG copy
        errors.append(gdal_error_text(exc))
        event(
            "ghspop-remote-failed",
            error=type(exc).__name__,
            message=str(exc),
            gdal=gdal_error_text(exc),
            traceback=traceback.format_exc(),
        )
        discard(mosaic)
    local_cog = cache / COG_NAME
    try:
        download(GHSL_COG, local_cog)
        with rasterio.open(local_cog) as src:
            _write_mosaic(src, mosaic)
        event("ghspop-mosaic-ready", path=str(mosaic), source="local-cog")
        return mosaic
    except Exception as exc:  # noqa: BLE001
        errors.append(gdal_error_text(exc))
        discard(mosaic)
        raise RuntimeError(
            "GHS-POP window read failed. "
            + " | ".join(errors)
            + f". Place official JRC tiles or the Peru mosaic in {cache}"
        ) from exc


def smoke_cog_window(size: int = 16) -> dict:
    """Open the public COG and read a tiny Peru window. Used by the image smoke test."""
    import rasterio
    from rasterio.windows import from_bounds

    configure_gdal_env()
    west, south, east, north = PERU_BOUNDS
    with rasterio.Env(**rasterio_env_options()):
        with rasterio.open(vsicurl(GHSL_COG)) as src:
            window = from_bounds(west, south, east, north, src.transform)
            data = src.read(
                1,
                window=(
                    (int(window.row_off), int(window.row_off) + size),
                    (int(window.col_off), int(window.col_off) + size),
                ),
            )
    return {
        "width": int(data.shape[1]),
        "height": int(data.shape[0]),
        "dtype": str(data.dtype),
        "source": GHSL_COG,
    }


def _cell_index(lat, lon, lats, lons, step):
    i = int(np.argmin(np.abs(lats - lat)))
    j = int(np.argmin(np.abs(lons - lon)))
    if abs(lats[i] - lat) > step and abs(lons[j] - lon) > step:
        return None
    return i, j


def _climate_transform(lats, lons, step):
    from rasterio.transform import from_origin

    return from_origin(float(lons[0] - step / 2), float(lats[0] + step / 2), step, step)


def accumulate(districts, pop_path: Path, lats, lons, step, land_mask=None, block_rows=BLOCK_ROWS):
    """Sum GHS-POP into climate cells, then reassign ocean-masked population."""
    import gc

    import rasterio
    from rasterio.features import rasterize
    from rasterio.windows import Window

    configure_gdal_env()
    with rasterio.Env(**rasterio_env_options()), rasterio.open(pop_path) as src:
        transform = src.transform
        nodata = src.nodata
        height, width = src.height, src.width
        n_cells = len(lats) * len(lons)
        mass = [dict() for _ in range(len(districts))]
        for row0 in range(0, height, block_rows):
            row1 = min(height, row0 + block_rows)
            window = Window(0, row0, width, row1 - row0)
            pop = src.read(1, window=window).astype("float32")
            if nodata is not None:
                pop = np.where(pop == nodata, 0.0, pop)
            pop = np.where(np.isfinite(pop) & (pop > 0), pop, 0.0)
            block = rasterize(
                ((geom, idx + 1) for idx, geom in enumerate(districts.geometry)),
                out_shape=(row1 - row0, width),
                transform=src.window_transform(window),
                fill=0,
                dtype="int32",
            )
            rr, cc = np.nonzero(block)
            if not len(rr):
                continue
            lat = transform.f + (rr + row0 + 0.5) * transform.e
            lon = transform.c + (cc + 0.5) * transform.a
            ii = np.clip(np.rint((lats[0] - lat) / step).astype(int), 0, len(lats) - 1)
            jj = np.clip(np.rint((lon - lons[0]) / step).astype(int), 0, len(lons) - 1)
            district = block[rr, cc] - 1
            values = pop[rr, cc]
            cells = ii * len(lons) + jj
            for d in np.unique(district):
                mask = district == d
                uniq, inverse = np.unique(cells[mask], return_inverse=True)
                summed = np.bincount(inverse, weights=values[mask].astype("float64"))
                bucket = mass[int(d)]
                for cell, value in zip(uniq, summed, strict=True):
                    if value:
                        bucket[int(cell)] = bucket.get(int(cell), 0.0) + float(value)
            del pop, block, rr, cc
            if row0 and (row0 // block_rows) % 8 == 0:
                gc.collect()

    if land_mask is None:
        climate_labels = rasterize(
            ((geom, 1) for geom in districts.geometry),
            out_shape=(len(lats), len(lons)),
            transform=_climate_transform(lats, lons, step),
            fill=0,
            dtype="uint8",
            all_touched=True,
        )
        land_mask = climate_labels.astype(bool)

    land_cells = np.argwhere(land_mask)
    check(len(land_cells), "No valid climate land cells")
    land_xy = np.column_stack((lats[land_cells[:, 0]], lons[land_cells[:, 1]]))
    ocean = ~land_mask.ravel()

    weights = []
    missing = []
    grid = "era5_land" if step == ERA5_STEP else "chirps_v3"
    ocean_cells = set(np.flatnonzero(ocean).tolist())
    for idx, ubigeo in enumerate(districts["ubigeo"]):
        assigned = dict(mass[idx])
        if ocean_cells and any(cell in ocean_cells and value > 0 for cell, value in assigned.items()):
            for flat, value in list(assigned.items()):
                if flat not in ocean_cells or value <= 0:
                    continue
                i, j = divmod(int(flat), len(lons))
                dist = (land_xy[:, 0] - lats[i]) ** 2 + (land_xy[:, 1] - lons[j]) ** 2
                ni, nj = land_cells[int(np.argmin(dist))]
                dest = int(ni * len(lons) + nj)
                assigned[dest] = assigned.get(dest, 0.0) + value
                assigned[flat] = 0.0
        for flat in list(assigned):
            if flat in ocean_cells:
                assigned[flat] = 0.0
        total = float(sum(assigned.values()))
        if total <= 0:
            centroid = districts.geometry.iloc[idx].centroid
            dist = (land_xy[:, 0] - centroid.y) ** 2 + (land_xy[:, 1] - centroid.x) ** 2
            i, j = land_cells[int(np.argmin(dist))]
            assigned = {int(i * len(lons) + j): 1.0}
            total = 1.0
            missing.append(ubigeo)
        for flat, value in assigned.items():
            if value <= 0:
                continue
            i, j = divmod(int(flat), len(lons))
            weights.append(
                {
                    "grid": grid,
                    "ubigeo": ubigeo,
                    "i": int(i),
                    "j": int(j),
                    "lat": float(lats[i]),
                    "lon": float(lons[j]),
                    "w_pop_reassigned": float(value / total),
                }
            )
    return weights, missing


def write_weights(rows, path: Path):
    table = pa.Table.from_pylist(rows, schema=WEIGHT_SCHEMA)
    pq.write_table(table, path, compression="zstd")
    return sha(path)


def prepare(gpkg: Path, pop_path: Path, directory: Path):
    check(sha(gpkg) == DISTRICT_GPKG_SHA256, "District GeoPackage differs from the pinned IDE edition")
    districts = load_districts(gpkg)
    directory.mkdir(parents=True, exist_ok=True)
    files = {}
    missing = {}
    for name, axes, step in (
        ("weights_era5_land.parquet", era5_axes(), ERA5_STEP),
        ("weights_chirps.parquet", chirps_axes(), CHIRPS_STEP),
    ):
        rows, fallback = accumulate(districts, pop_path, *axes, step)
        files[name] = write_weights(rows, directory / name)
        missing[name] = fallback
    report = {
        "boundaries": DISTRICT_URL,
        "gpkg_sha256": DISTRICT_GPKG_SHA256,
        "population_grid": "GHS-POP R2023A E2020 3 arc-second",
        "districts": int(districts.shape[0]),
        "exports": files,
        "centroid_fallback": missing,
    }
    (directory / "weights.json").write_bytes(json_bytes(report))
    return report


def locate(root: Path, name: str) -> Path | None:
    for candidate in (root / "national" / name, root / name, Path("data/national-reference") / name):
        if candidate.is_file():
            return candidate
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gpkg", type=Path, default=Path("data/raw/inei-ide/extract/DISTRITO.gpkg"))
    parser.add_argument("--cache", type=Path, default=Path("data/raw/ghspop"))
    parser.add_argument("--output", type=Path, default=Path("data/national-reference"))
    args = parser.parse_args()
    pop = peru_population(args.cache)
    print(json.dumps(prepare(args.gpkg, pop, args.output), indent=2))
