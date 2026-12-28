"""GDAL / rasterio options for remote Cloud Optimized GeoTIFF reads."""

from __future__ import annotations

import os
from pathlib import Path

SYSTEM_CA_BUNDLE = Path("/etc/ssl/certs/ca-certificates.crt")


def configure_gdal_env() -> dict[str, str]:
    """Point GDAL at the system CA bundle and enable HTTP retries."""
    bundle = str(SYSTEM_CA_BUNDLE) if SYSTEM_CA_BUNDLE.is_file() else os.environ.get("CURL_CA_BUNDLE", "")
    options = {
        "GDAL_HTTP_MAX_RETRY": os.environ.get("GDAL_HTTP_MAX_RETRY", "5"),
        "GDAL_HTTP_RETRY_DELAY": os.environ.get("GDAL_HTTP_RETRY_DELAY", "2"),
        "GDAL_HTTP_TIMEOUT": os.environ.get("GDAL_HTTP_TIMEOUT", "60"),
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
        "GDAL_CACHEMAX": os.environ.get("GDAL_CACHEMAX", "64"),
        "GDAL_HTTP_UNSAFESSL": "NO",
    }
    if bundle:
        options["CURL_CA_BUNDLE"] = bundle
        options["GDAL_CURL_CA_BUNDLE"] = bundle
    for key, value in options.items():
        os.environ.setdefault(key, value)
    return options


def rasterio_env_options() -> dict:
    """Types accepted by rasterio.Env. GDAL_CACHEMAX must be an int."""
    options = configure_gdal_env()
    typed = dict(options)
    typed["GDAL_CACHEMAX"] = int(typed.get("GDAL_CACHEMAX") or 64)
    typed["GDAL_HTTP_MAX_RETRY"] = int(typed.get("GDAL_HTTP_MAX_RETRY") or 5)
    typed["GDAL_HTTP_RETRY_DELAY"] = float(typed.get("GDAL_HTTP_RETRY_DELAY") or 2)
    typed["GDAL_HTTP_TIMEOUT"] = int(typed.get("GDAL_HTTP_TIMEOUT") or 60)
    return typed


def vsicurl(url: str) -> str:
    if url.startswith("/vsi"):
        return url
    return "/vsicurl/" + url


def gdal_error_text(exc: BaseException) -> str:
    parts = [f"{type(exc).__name__}: {exc}"]
    cause = exc.__cause__ or exc.__context__
    if cause is not None:
        parts.append(f"cause {type(cause).__name__}: {cause}")
    try:
        from rasterio._err import CPLE_BaseError
    except ImportError:
        CPLE_BaseError = ()  # noqa: N806
    if CPLE_BaseError and isinstance(exc, CPLE_BaseError):
        parts.append(f"CPLE {exc}")
    return " | ".join(parts)
