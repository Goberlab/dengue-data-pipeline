FROM python:3.12.14-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_NO_CACHE=1 \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    CURL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    GDAL_CURL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    GDAL_HTTP_MAX_RETRY=5 GDAL_HTTP_RETRY_DELAY=2 GDAL_HTTP_TIMEOUT=60 \
    GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR CPL_VSIL_CURL_ALLOWED_EXTENSIONS=.tif \
    GDAL_CACHEMAX=64
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates libexpat1 libarchive-tools unar libgomp1 \
    && rm -rf /var/lib/apt/lists/* && \
    python -m pip install --no-cache-dir uv==0.12.10 && \
    useradd -u 10001 --create-home worker && \
    mkdir -p /data/weather /data/weather/national /data/panel /data/panel/national /data/panel/daily-archive /data/chirps && chown -R worker:worker /data
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --extra worker
COPY src/ src/
COPY worker/ worker/
COPY prototypes/case-file-totals/official_totals.csv prototypes/case-file-totals/official_totals.csv
RUN uv sync --locked --no-dev --no-editable --extra worker && \
    .venv/bin/python -c 'import netCDF4, numpy, duckdb, pyarrow, ecmwf.datastores, rasterio, geopandas, pyogrio, dengue_panel' && \
    (command -v unar >/dev/null || command -v bsdtar >/dev/null)
USER 10001:10001
ENTRYPOINT ["/app/.venv/bin/python", "-m"]
CMD ["worker.weather"]
