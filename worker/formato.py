"""Explicit schema-change errors for live surveillance downloads."""

from __future__ import annotations


class FormatoCambiado(ValueError):
    """The source download no longer matches the pinned workbook schema."""

    def __init__(self, source: str, detail: str):
        super().__init__(f"formato cambiado: {source}: {detail}")
        self.source = source
        self.detail = detail
