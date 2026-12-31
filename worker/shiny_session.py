"""Headless Shiny helpers for the capture service."""

from __future__ import annotations

import time

UA = "Mozilla/5.0 (compatible; GoberlabDengueCapture/0.1; +https://github.com/Goberlab/dengue-data-pipeline)"
JS_INPUT = "id => Shiny.shinyapp.$inputValues[id]"
JS_SET = """([id, v]) => { const el = document.getElementById(id);
  if (el && el.selectize) el.selectize.setValue(v);
  else if (el) { el.value = v; el.dispatchEvent(new Event('change')); } }"""
JS_SLIDER = """([id, v]) => {
  $('#' + id).data('ionRangeSlider').update({from: v[0], to: v[1]});
  $('#' + id).trigger('change');
}"""


def wait_idle(page, settle: float = 1.5, timeout: float = 180) -> None:
    end = time.monotonic() + timeout
    calm = None
    while time.monotonic() < end:
        if page.evaluate("document.documentElement.classList.contains('shiny-busy')"):
            calm = None
        elif calm is None:
            calm = time.monotonic()
        elif time.monotonic() - calm >= settle:
            return
        time.sleep(0.25)
    raise TimeoutError("Shiny never went idle")


def connect(page, url: str) -> str:
    page.goto(url, wait_until="domcontentloaded", timeout=180000)
    page.wait_for_function(
        "window.Shiny?.shinyapp?.config?.sessionId && Shiny.shinyapp.isConnected()",
        timeout=180000,
    )
    wait_idle(page)
    return page.evaluate("Shiny.shinyapp.config.sessionId")


def set_select(page, element_id: str, value) -> None:
    page.evaluate(JS_SET, [element_id, value])
    wait_idle(page)


def set_inputs(page, wanted: dict, *, rounds: int = 6, settle: float = 2.5) -> dict:
    """Set Shiny inputs and re-check until they hold.

    Observatorio often resets the department after province options load; retry until
    every value in ``wanted`` matches ``Shiny.shinyapp.$inputValues``.
    """
    got = {}
    for _ in range(rounds):
        for element_id, value in wanted.items():
            if page.evaluate(JS_INPUT, element_id) != value:
                if element_id.endswith("sel_ano"):
                    page.evaluate(JS_SLIDER, [element_id, value])
                else:
                    page.evaluate(JS_SET, [element_id, value])
                wait_idle(page)
        wait_idle(page, settle=settle)
        got = {key: page.evaluate(JS_INPUT, key) for key in wanted}
        if all(got[key] == value for key, value in wanted.items()):
            return got
    return got


def download(page, url: str) -> bytes:
    response = page.request.get(url, timeout=180000)
    body = response.body()
    if response.status != 200 or body[:2] != b"PK":
        raise RuntimeError(f"download failed HTTP {response.status} for {url}")
    return body
