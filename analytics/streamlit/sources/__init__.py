"""Adaptadores de origen de la capa Streamlit, uno por caso.

Cada adaptador implementa :class:`analytics.common.CaseSource`: alcanza su
motor, emite la lectura paginada que declara el contrato y devuelve
diccionarios cuyas claves coinciden con él. La redacción, el tipado y la
escritura ocurren después, en código compartido.
"""

from __future__ import annotations

from analytics.common import CaseSource
from analytics.streamlit.sources.case04 import Case04SQLiteSource
from analytics.streamlit.sources.case12 import Case12PgvectorSource

# Clase de adaptador por identificador de caso soportado.
SOURCES: dict[str, type[CaseSource]] = {
    "04": Case04SQLiteSource,
    "12": Case12PgvectorSource,
}


def build_source(case_id: str) -> CaseSource:
    """Instancia el adaptador de ``case_id``."""
    clave = str(case_id).zfill(2)
    try:
        factory = SOURCES[clave]
    except KeyError as exc:
        raise KeyError(
            f"el caso {case_id!r} no tiene adaptador de origen en la capa "
            f"Streamlit; soportados: {', '.join(sorted(SOURCES))}"
        ) from exc
    return factory()


__all__ = [
    "SOURCES",
    "Case04SQLiteSource",
    "Case12PgvectorSource",
    "build_source",
]
