"""Manifiesto y validación de exportaciones, parametrizados por capa.

Por qué no basta con el escritor de Power BI
--------------------------------------------
``analytics.powerbi.writer`` hace casi todo lo que una capa analítica necesita:
escribe el CSV con la forma del contrato y produce un ``manifest.json`` con el
SHA-256 y el número de filas de cada fichero. La escritura del CSV
(:func:`analytics.common.write_dataset`) se reutiliza tal cual.

Lo único que no sirve para otra capa es el **sellado de versión**: ese escritor
estampa ``analytics.powerbi.CONTRACT_VERSION`` y su validador compara contra
esa misma constante. Una exportación de Streamlit o de dbt que llevara la
versión de contrato de Power BI mentiría: al subir la versión de una capa se
invalidarían las exportaciones de todas las demás.

Este módulo generaliza esas dos funciones recibiendo la versión y el nombre de
la capa como parámetros, y deja la capa de Power BI intacta. El formato del
manifiesto es deliberadamente el mismo más dos claves (``layer`` y
``contract_version`` propia), de modo que una herramienta que ya sepa leer un
manifiesto de Power BI sepa leer estos.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from analytics.powerbi.redaction import denied_columns
from analytics.powerbi.writer import (
    MANIFEST_NAME,
    DatasetExport,
    ExportValidationError,
    read_dataset,
)
from analytics.powerbi.contracts import DatasetContract


def sha256_of(path: Path) -> str:
    """SHA-256 de un fichero, leído por bloques para no cargarlo en memoria."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_layer_manifest(
    directory: Path,
    exports: Sequence[DatasetExport],
    cases: Sequence[str],
    sources: Mapping[str, str],
    layer: str,
    contract_version: str,
    generated_at: datetime | None = None,
) -> Path:
    """Escribe el ``manifest.json`` de una exportación de la capa ``layer``."""
    momento = generated_at or datetime.now(timezone.utc)
    payload = {
        "layer": layer,
        "contract_version": contract_version,
        "generated_at": momento.replace(microsecond=0).isoformat(),
        "cases": list(cases),
        "sources": dict(sources),
        "datasets": [export.as_manifest_entry() for export in exports],
        "total_rows": sum(export.rows for export in exports),
    }
    path = Path(directory) / MANIFEST_NAME
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path


def read_layer_manifest(directory: Path) -> dict[str, Any]:
    """Carga el manifiesto de un directorio de exportación."""
    path = Path(directory) / MANIFEST_NAME
    if not path.is_file():
        raise ExportValidationError(f"falta {MANIFEST_NAME} en {directory}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ExportValidationError(f"{path} no es un objeto JSON")
    return data


def validate_layer_export(
    directory: Path,
    datasets: Mapping[str, DatasetContract],
    layer: str,
    contract_version: str,
) -> list[str]:
    """Comprueba una exportación contra sus contratos y su manifiesto.

    Devuelve la lista de problemas; una lista vacía significa que la
    exportación es coherente. Informa de **todos** los problemas en vez de
    abortar en el primero, porque la usan a la vez la CLI (donde conviene ver
    todo de golpe) y las pruebas de regresión.

    Qué comprueba, y por qué cada cosa:

    * la **capa** y la **versión de contrato**, para que una exportación vieja
      no se cargue como si fuera actual;
    * el **SHA-256** de cada fichero, que detecta una edición manual;
    * el **número de filas**, que detecta un truncado;
    * la **cabecera** contra el contrato, que detecta un renombrado;
    * la ausencia de **columnas prohibidas**, que es la última red de la
      redacción antes de que el dato salga del repositorio.
    """
    problemas: list[str] = []
    directory = Path(directory)
    try:
        manifiesto = read_layer_manifest(directory)
    except ExportValidationError as exc:
        return [str(exc)]

    if manifiesto.get("layer") != layer:
        problemas.append(
            f"la exportación es de la capa {manifiesto.get('layer')!r} y se "
            f"está validando como {layer!r}"
        )
    if manifiesto.get("contract_version") != contract_version:
        problemas.append(
            f"versión de contrato distinta: el manifiesto dice "
            f"{manifiesto.get('contract_version')!r} y el código "
            f"{contract_version!r}"
        )

    entradas = manifiesto.get("datasets", [])
    if not isinstance(entradas, list) or not entradas:
        return problemas + ["el manifiesto no declara ningún dataset"]

    for entrada in entradas:
        nombre = entrada.get("dataset", "")
        contrato = datasets.get(nombre)
        if contrato is None:
            problemas.append(f"dataset desconocido en el manifiesto: {nombre!r}")
            continue
        path = directory / entrada.get("file", contrato.filename)
        if not path.is_file():
            problemas.append(f"{nombre}: falta el fichero {path.name}")
            continue
        if sha256_of(path) != entrada.get("sha256"):
            problemas.append(f"{nombre}: checksum distinto para {path.name}")
        filas = read_dataset(directory, contrato)
        if len(filas) != entrada.get("rows"):
            problemas.append(
                f"{nombre}: el manifiesto dice {entrada.get('rows')} filas y "
                f"el fichero tiene {len(filas)}"
            )
        cabecera = list(filas[0].keys()) if filas else _header_of(path)
        if cabecera != list(contrato.column_names):
            problemas.append(
                f"{nombre}: la cabecera {cabecera} no coincide con el contrato "
                f"{list(contrato.column_names)}"
            )
        filtradas = denied_columns(cabecera)
        if filtradas:
            problemas.append(
                f"{nombre}: hay columnas prohibidas presentes: {', '.join(filtradas)}"
            )
    return problemas


def _header_of(path: Path) -> list[str]:
    import csv

    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.reader(handle):
            return row
    return []
