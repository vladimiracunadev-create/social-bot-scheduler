"""Línea de órdenes de la capa Streamlit.

Tres verbos, y nada más:

``datasets``
    Qué datasets existen, con su grano y sus columnas. Es la referencia rápida
    de lo que la aplicación va a leer.
``export``
    Lee el motor del caso (o los datos sintéticos) y escribe la exportación:
    un CSV por dataset más el ``manifest.json`` con checksums.
``validate``
    Comprueba un directorio de exportación contra los contratos y su
    manifiesto. Es lo que convierte una exportación en algo auditable.

Para abrir la aplicación no hace falta un verbo aquí: Streamlit trae el suyo.

::

    python -m analytics.streamlit.cli export --sample
    streamlit run analytics/streamlit/app.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from analytics.common import (
    DEFAULT_MAX_ROWS,
    DEFAULT_PAGE_SIZE,
    SourceUnavailable,
    TransportError,
    fetch_dataset,
    write_dataset,
)
from analytics.common.export import validate_layer_export, write_layer_manifest
from analytics.streamlit import CONTRACT_VERSION, SUPPORTED_CASES
from analytics.streamlit.contracts import DATASETS, datasets_for_case
from analytics.streamlit.sample_data import rows_for
from analytics.streamlit.sources import build_source

LAYER = "streamlit"

# Directorio por defecto de las exportaciones. Vive fuera de los casos: una
# capa analítica no escribe dentro de lo que lee.
DEFAULT_EXPORT_DIR = Path(__file__).resolve().parent / "exports"


def cmd_datasets(args: argparse.Namespace) -> int:
    """Imprime los contratos de la capa."""
    for nombre in sorted(DATASETS):
        contrato = DATASETS[nombre]
        print(f"{contrato.name}  (caso {contrato.case_id}, motor {contrato.engine})")
        print(f"  grano: {contrato.grain}")
        print(f"  {contrato.description}")
        for columna in contrato.columns:
            print(f"    - {columna.name} [{columna.dtype}] — {columna.description}")
        print()
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """Exporta los datasets de un caso a CSV con su manifiesto."""
    case_id = str(args.caso).zfill(2)
    if case_id not in SUPPORTED_CASES:
        print(
            f"el caso {case_id} no tiene adaptador en esta capa; "
            f"soportados: {', '.join(SUPPORTED_CASES)}",
            file=sys.stderr,
        )
        return 2

    contratos = datasets_for_case(case_id)
    destino = (
        Path(args.salida) if args.salida else DEFAULT_EXPORT_DIR / f"case{case_id}"
    )
    exportaciones = []

    if args.sample:
        origen_descrito = "datos sintéticos (analytics/streamlit/sample_data.py)"
        for contrato in contratos:
            exportaciones.append(
                write_dataset(destino, contrato, rows_for(contrato.name))
            )
    else:
        try:
            origen = build_source(case_id)
            if not origen.available():
                print(
                    f"el motor del caso {case_id} no está accesible. Levanta el "
                    f"caso con 'docker-compose --profile case{case_id} up -d' o "
                    "usa --sample para datos sintéticos.",
                    file=sys.stderr,
                )
                return 3
            origen_descrito = origen.describe()
            for contrato in contratos:
                filas = fetch_dataset(
                    origen, contrato, max_rows=args.max_filas, page_size=args.pagina
                )
                exportaciones.append(write_dataset(destino, contrato, filas))
        except (SourceUnavailable, TransportError) as exc:
            print(f"no se pudo leer el caso {case_id}: {exc}", file=sys.stderr)
            return 3

    manifiesto = write_layer_manifest(
        destino,
        exportaciones,
        cases=[case_id],
        sources={case_id: origen_descrito},
        layer=LAYER,
        contract_version=CONTRACT_VERSION,
    )
    for exportacion in exportaciones:
        print(f"{exportacion.name}: {exportacion.rows} filas -> {exportacion.path}")
    print(f"manifiesto: {manifiesto}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Valida un directorio de exportación contra los contratos."""
    problemas = validate_layer_export(
        Path(args.directorio), DATASETS, LAYER, CONTRACT_VERSION
    )
    if problemas:
        print(f"La exportación de {args.directorio} tiene problemas:", file=sys.stderr)
        for problema in problemas:
            print(f"  - {problema}", file=sys.stderr)
        return 1
    print(f"La exportación de {args.directorio} es coherente con los contratos.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m analytics.streamlit.cli",
        description=(
            "Exportación de solo lectura de los casos soportados hacia la "
            "aplicación de Streamlit."
        ),
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("datasets", help="Lista los contratos de esta capa.")

    exportar = sub.add_parser("export", help="Exporta un caso a CSV + manifiesto.")
    exportar.add_argument(
        "--caso", default="04", help="Número de caso (por defecto 04)."
    )
    exportar.add_argument("--salida", help="Directorio de destino.")
    exportar.add_argument(
        "--sample",
        action="store_true",
        help="Usa datos sintéticos en vez de leer el motor del caso.",
    )
    exportar.add_argument(
        "--max-filas",
        dest="max_filas",
        type=int,
        default=DEFAULT_MAX_ROWS,
        help=f"Techo de filas por dataset (por defecto {DEFAULT_MAX_ROWS}).",
    )
    exportar.add_argument(
        "--pagina",
        type=int,
        default=DEFAULT_PAGE_SIZE,
        help=f"Filas por viaje al motor (por defecto {DEFAULT_PAGE_SIZE}).",
    )

    validar = sub.add_parser("validate", help="Valida un directorio de exportación.")
    validar.add_argument("directorio", help="Directorio con los CSV y el manifiesto.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.comando == "datasets":
        return cmd_datasets(args)
    if args.comando == "export":
        return cmd_export(args)
    return cmd_validate(args)


if __name__ == "__main__":
    raise SystemExit(main())
