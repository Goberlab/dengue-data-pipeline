"""Build cached national climate weights from INEI districts and GHS-POP E2020."""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from dengue_panel.manifest import check, json_bytes

from .weather import sha

DISTRICT_URL = "https://ide.inei.gob.pe/files/Distrito.rar"
DISTRICT_RAR_SHA256 = "ae22428029000d801b3d68afd0914ba94ca40a789a9b56231f6131a75abb9654"
DISTRICT_GPKG_SHA256 = "b4b6485e4161ce4413bf118f39411071f7627d979a4c271acb35103f1d3e2756"
ERA5_WEIGHTS_SHA256 = "546b8ae3e62c76cd294c2276d9d0dd9086eb93a5a7804155e6606df3ac4c79d0"
CHIRPS_WEIGHTS_SHA256 = "c4855c1716a3b3650bf021ac46411ea38df61ba3e7cb4d72c0d50353f385133e"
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


def download(url: str, dest: Path, expected: str | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (expected is None or sha(dest) == expected):
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "Goberlab-dengue-data-pipeline/1"})
    with urllib.request.urlopen(request, timeout=180) as response, tmp.open("wb") as out:
        while chunk := response.read(1024 * 1024):
            out.write(chunk)
    if expected:
        check(sha(tmp) == expected, f"Checksum mismatch for {dest.name}")
    tmp.replace(dest)
    return dest


def load_districts(gpkg: Path):
    import geopandas as gpd

    frame = gpd.read_file(gpkg)
    frame["ubigeo"] = frame["ubigeo"].astype(str).str.zfill(6)
    check(frame["ubigeo"].is_unique, "Duplicate district polygons")
    return frame.sort_values("ubigeo").reset_index(drop=True)


def peru_population(cache: Path):
    """Window-read GHS-POP for Peru. Prefer a local mosaic when present."""
    import rasterio
    from rasterio.windows import from_bounds

    mosaic = cache / "ghspop_e2020_3ss_peru.tif"
    if mosaic.exists():
        return mosaic
    cache.mkdir(parents=True, exist_ok=True)
    west, south, east, north = PERU_BOUNDS
    try:
        with rasterio.open(GHSL_COG) as src:
            window = from_bounds(west, south, east, north, src.transform)
            data = src.read(1, window=window)
            transform = src.window_transform(window)
            profile = src.profile
            profile.update(height=data.shape[0], width=data.shape[1], transform=transform, compress="deflate")
            with rasterio.open(mosaic, "w", **profile) as dst:
                dst.write(data, 1)
        return mosaic
    except (OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError(
            "GHS-POP window read failed. Place official JRC tiles or the Peru mosaic in "
            + str(cache)
        ) from exc


def _cell_index(lat, lon, lats, lons, step):
    i = int(np.argmin(np.abs(lats - lat)))
    j = int(np.argmin(np.abs(lons - lon)))
    if abs(lats[i] - lat) > step and abs(lons[j] - lon) > step:
        return None
    return i, j


def _climate_transform(lats, lons, step):
    from rasterio.transform import from_origin

    return from_origin(float(lons[0] - step / 2), float(lats[0] + step / 2), step, step)


def accumulate(districts, pop_path: Path, lats, lons, step, land_mask=None):
    """Sum GHS-POP into climate cells, then reassign ocean-masked population."""
    import rasterio
    from rasterio.features import rasterize

    with rasterio.open(pop_path) as src:
        transform = src.transform
        nodata = src.nodata
        height, width = src.height, src.width
        labels = rasterize(
            ((geom, idx + 1) for idx, geom in enumerate(districts.geometry)),
            out_shape=(height, width),
            transform=transform,
            fill=0,
            dtype="int32",
        )
        n_cells = len(lats) * len(lons)
        mass = np.zeros((len(districts), n_cells), dtype=np.float64)
        for row0 in range(0, height, 512):
            row1 = min(height, row0 + 512)
            pop = src.read(1, window=((row0, row1), (0, width))).astype("float64")
            if nodata is not None:
                pop = np.where(pop == nodata, 0.0, pop)
            pop = np.where(np.isfinite(pop) & (pop > 0), pop, 0.0)
            block = labels[row0:row1]
            rr, cc = np.nonzero(block)
            if not len(rr):
                continue
            lat = transform.f + (rr + row0 + 0.5) * transform.e
            lon = transform.c + (cc + 0.5) * transform.a
            ii = np.clip(np.rint((lats[0] - lat) / step).astype(int), 0, len(lats) - 1)
            jj = np.clip(np.rint((lon - lons[0]) / step).astype(int), 0, len(lons) - 1)
            district = block[rr, cc] - 1
            np.add.at(mass, (district, ii * len(lons) + jj), pop[rr, cc])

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
    for idx, ubigeo in enumerate(districts["ubigeo"]):
        assigned = mass[idx].copy()
        if ocean.any() and assigned[ocean].sum() > 0:
            for flat in np.flatnonzero(ocean & (assigned > 0)):
                i, j = divmod(int(flat), len(lons))
                dist = (land_xy[:, 0] - lats[i]) ** 2 + (land_xy[:, 1] - lons[j]) ** 2
                ni, nj = land_cells[int(np.argmin(dist))]
                assigned[ni * len(lons) + nj] += assigned[flat]
                assigned[flat] = 0.0
        assigned[ocean] = 0.0
        total = float(assigned.sum())
        if total <= 0:
            centroid = districts.geometry.iloc[idx].centroid
            dist = (land_xy[:, 0] - centroid.y) ** 2 + (land_xy[:, 1] - centroid.x) ** 2
            i, j = land_cells[int(np.argmin(dist))]
            assigned[i * len(lons) + j] = 1.0
            total = 1.0
            missing.append(ubigeo)
        for flat in np.flatnonzero(assigned > 0):
            i, j = divmod(int(flat), len(lons))
            weights.append(
                {
                    "grid": grid,
                    "ubigeo": ubigeo,
                    "i": int(i),
                    "j": int(j),
                    "lat": float(lats[i]),
                    "lon": float(lons[j]),
                    "w_pop_reassigned": float(assigned[flat] / total),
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
