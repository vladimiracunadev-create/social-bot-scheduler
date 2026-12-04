"""Piezas compartidas por todas las capas analíticas del laboratorio.

Qué es este paquete
-------------------
La integración de Power BI (casos 09, 13 y 16) dejó cuatro piezas que **no**
dependen de Power BI y que cualquier capa analítica necesita:

* las reglas de **redacción** que impiden que material de credenciales salga en
  una exportación;
* el guardia de **solo lectura** y el transporte ``docker exec`` que permiten
  alcanzar el motor de un caso sin añadir dependencias ni escribir en él;
* la **forma del contrato** (``DatasetContract``/``Column``): un dataset con
  nombre, orden de columnas, tipo y grano estables;
* la **escritura reproducible**: CSV con BOM y ``manifest.json`` con SHA-256 y
  número de filas, que es lo que hace auditable una exportación.

Este paquete es la **fachada** de esas cuatro piezas para las capas nuevas
(Metabase, Superset, dbt, Streamlit, Grafana, visualizaciones, Tableau, Looker
Studio). No las reimplementa ni las copia: las reexporta desde su
implementación canónica, que vive en :mod:`analytics.powerbi` por razones
históricas —fue la primera capa— y que **no se modifica**, porque los casos 09,
13 y 16 ya están resueltos y verificados contra ella.

Por qué una fachada y no un movimiento de ficheros
--------------------------------------------------
Mover el código a ``analytics/common`` y dejar ``analytics/powerbi`` importando
desde allí sería más bonito, pero tocaría la única capa ya verificada end-to-end
y su documentación. Una fachada da el mismo beneficio —una sola implementación,
un solo sitio donde arreglar un fallo— con cero riesgo para lo que ya funciona.

Lo que este paquete **sí** añade de nuevo está en :mod:`analytics.common.cases`:
la identidad de los casos del laboratorio (número, nombre de carpeta, motor y
contenedor), que hasta ahora cada capa habría tenido que repetir.

Uso
---
::

    from analytics.common import (
        Column, DatasetContract,          # contratos
        assert_read_only, DockerExecTransport, require_container,  # transporte
        scrub_row, assert_contract_is_safe,                        # redacción
        write_dataset, write_manifest, validate_export,            # escritura
        CaseSource, fetch_dataset, coerce_int, to_iso,             # adaptadores
    )
"""

from __future__ import annotations

# --- Contratos -------------------------------------------------------------
# El mapa de tipos se llama POWER_BI_TYPES en su origen, pero describe tipos
# genéricos (text, integer, decimal, timestamp, date, boolean). Se reexporta con
# un nombre neutro para que las capas nuevas no parezcan depender de Power BI.
from analytics.powerbi.contracts import POWER_BI_TYPES as CONTRACT_TYPES
from analytics.powerbi.contracts import Column, DatasetContract

# --- Redacción -------------------------------------------------------------
from analytics.powerbi.redaction import (
    MAX_TEXT_LENGTH,
    RedactionError,
    assert_contract_is_safe,
    denied_columns,
    is_denied,
    scrub_row,
    truncate_text,
)

# --- Adaptadores de origen -------------------------------------------------
from analytics.powerbi.sources.base import (
    DEFAULT_MAX_ROWS,
    DEFAULT_PAGE_SIZE,
    CaseSource,
    SourceUnavailable,
    coerce_int,
    fetch_dataset,
    to_iso,
)

# --- Transporte y solo lectura ---------------------------------------------
from analytics.powerbi.transport import (
    CommandResult,
    CommandRunner,
    DockerExecTransport,
    ReadOnlyViolation,
    TransportError,
    assert_read_only,
    require_container,
)

# --- Escritura y validación ------------------------------------------------
from analytics.powerbi.writer import (
    DatasetExport,
    ExportValidationError,
    read_dataset,
    read_manifest,
    validate_export,
    write_dataset,
    write_manifest,
)

# --- Identidad de los casos (nuevo en esta capa) ---------------------------
from analytics.common.cases import (
    CASES,
    CaseInfo,
    case_info,
    cases_for_engine,
)

__all__ = [
    "CASES",
    "CONTRACT_TYPES",
    "DEFAULT_MAX_ROWS",
    "DEFAULT_PAGE_SIZE",
    "MAX_TEXT_LENGTH",
    "CaseInfo",
    "CaseSource",
    "Column",
    "CommandResult",
    "CommandRunner",
    "DatasetContract",
    "DatasetExport",
    "DockerExecTransport",
    "ExportValidationError",
    "ReadOnlyViolation",
    "RedactionError",
    "SourceUnavailable",
    "TransportError",
    "assert_contract_is_safe",
    "assert_read_only",
    "case_info",
    "cases_for_engine",
    "coerce_int",
    "denied_columns",
    "fetch_dataset",
    "is_denied",
    "read_dataset",
    "read_manifest",
    "require_container",
    "scrub_row",
    "to_iso",
    "truncate_text",
    "validate_export",
    "write_dataset",
    "write_manifest",
]
