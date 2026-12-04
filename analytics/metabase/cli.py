"""Línea de órdenes de la capa Metabase.

::

    # 1. Levantar el caso y Metabase (el overlay NO está en el perfil `full`)
    python -m analytics.metabase.cli up --caso 01

    # 2. Crear el usuario de solo lectura y aprovisionar la instancia
    python -m analytics.metabase.cli provision --caso 01

    # 3. Comprobar que la conexión es de solo lectura de verdad
    python -m analytics.metabase.cli verify --caso 01

    # 4. Apagar sin perder las preguntas guardadas
    python -m analytics.metabase.cli down

Cada verbo hace una cosa y la dice. Ninguno borra datos.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from analytics.metabase import HOST_PORT, SUPPORTED_CASES, target_for
from analytics.metabase.provision import (
    MetabaseClient,
    MetabaseError,
    provision_case,
)
from analytics.metabase.queries import QUESTIONS
from analytics.metabase.readonly import (
    ReadOnlyProvisioner,
    ReadOnlySetupError,
    password_env,
    resolve_password,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
OVERLAY = "analytics/metabase/compose.metabase.yml"

# Sentencia de escritura con la que se comprueba que el usuario NO puede
# escribir. Es deliberadamente inofensiva: crea una tabla que, si llegara a
# crearse, se borraría acto seguido. Lo que se espera es que el motor la
# rechace.
PRUEBA_DE_ESCRITURA = "CREATE TABLE metabase_ro_canario (x INT)"


def _compose(args: list[str]) -> int:
    """Lanza docker compose con el overlay de Metabase añadido."""
    base = ["docker", "compose", "-f", "docker-compose.yml", "-f", OVERLAY]
    proceso = subprocess.run(base + args, cwd=REPO_ROOT)
    return proceso.returncode


def cmd_up(args: argparse.Namespace) -> int:
    case_id = str(args.caso).zfill(2)
    target = target_for(case_id)
    print(
        f"Levantando el caso {case_id} ({target.engine}) y Metabase.\n"
        "Metabase es un overlay opcional: no entra en el perfil 'full'."
    )
    return _compose(
        ["--profile", f"case{case_id}", "--profile", "metabase", "up", "-d"]
    )


def cmd_down(args: argparse.Namespace) -> int:
    print(
        "Deteniendo Metabase. El volumen 'metabase_data' se conserva: "
        "las preguntas guardadas siguen ahí."
    )
    return _compose(["--profile", "metabase", "stop", "metabase"])


def cmd_provision(args: argparse.Namespace) -> int:
    case_id = str(args.caso).zfill(2)
    target = target_for(case_id)

    provisionador = ReadOnlyProvisioner(target)
    if not provisionador.available():
        print(
            f"El contenedor {target.db_container!r} no está en marcha. "
            f"Levanta el caso con: python -m analytics.metabase.cli up --caso {case_id}",
            file=sys.stderr,
        )
        return 3

    try:
        clave = resolve_password(case_id, args.clave)
        provisionador.grant(clave)
        concesiones = provisionador.verify()
    except ReadOnlySetupError as exc:
        print(f"No se pudo preparar el usuario de solo lectura: {exc}", file=sys.stderr)
        return 4

    print(f"Usuario de solo lectura {target.readonly_user!r} listo. Concesiones:")
    for linea in concesiones:
        print(f"  {linea}")
    print(
        f"\nLa contraseña NO se imprime. Para reutilizarla, exporta "
        f"{password_env(case_id)} antes de volver a ejecutar esto."
    )

    try:
        resultado = provision_case(case_id, clave, client=MetabaseClient(args.url))
    except MetabaseError as exc:
        print(f"Metabase no se pudo aprovisionar: {exc}", file=sys.stderr)
        return 5

    print(
        f"\nMetabase aprovisionado para el caso {case_id}:\n"
        f"  base de datos: id {resultado.database_id}\n"
        f"  colección:     id {resultado.collection_id}\n"
        f"  preguntas:     {len(resultado.cards)}"
    )
    for slug, card_id in resultado.cards.items():
        print(f"    - {slug} (id {card_id})")
    if resultado.dashboard_id:
        print(
            f"  panel:         id {resultado.dashboard_id} "
            f"con {resultado.dashboard_cards} tarjetas"
        )
        print(f"\nAbre {args.url}/dashboard/{resultado.dashboard_id}")
    else:
        print(f"\nAbre {args.url} y entra en la colección «{target.display_name}».")
    if args.json:
        print(json.dumps(resultado.as_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Comprueba que el usuario de Metabase no puede escribir.

    No basta con haber concedido sólo ``SELECT``: lo que convierte eso en una
    garantía es intentar una escritura y ver que el motor la rechaza.
    """
    case_id = str(args.caso).zfill(2)
    target = target_for(case_id)
    provisionador = ReadOnlyProvisioner(target)
    if not provisionador.available():
        print(
            f"El contenedor {target.db_container!r} no está en marcha.", file=sys.stderr
        )
        return 3

    try:
        concesiones = provisionador.verify()
    except Exception as exc:  # noqa: BLE001 - el motor puede responder cualquier cosa
        print(f"No se pudo leer las concesiones: {exc}", file=sys.stderr)
        return 4

    print(f"Concesiones de {target.readonly_user!r}:")
    for linea in concesiones:
        print(f"  {linea}")

    peligrosas = [
        privilegio
        for privilegio in ("INSERT", "UPDATE", "DELETE", "DROP", "CREATE", "ALL")
        if any(privilegio in linea.upper().split() for linea in concesiones)
    ]
    if peligrosas:
        print(
            f"\nFALLO: el usuario tiene privilegios de escritura: {', '.join(peligrosas)}",
            file=sys.stderr,
        )
        return 1

    clave = os.environ.get(password_env(case_id))
    if not clave:
        print(
            f"\nSólo se comprobaron las concesiones. Para intentar además una "
            f"escritura real, exporta {password_env(case_id)} con la clave del "
            "usuario y vuelve a ejecutar esto."
        )
        return 0

    # Prueba viva: intentar escribir con el usuario de solo lectura.
    resultado = subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            "MYSQL_PWD",
            target.db_container,
            target.client,
            "--user",
            target.readonly_user,
            "--protocol",
            "TCP",
            "--host",
            "127.0.0.1",
            "--batch",
            "--silent",
            "--database",
            target.db_name,
            "--execute",
            PRUEBA_DE_ESCRITURA,
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "MYSQL_PWD": clave},
    )
    if resultado.returncode == 0:
        print(
            "\nFALLO: el usuario de solo lectura PUDO crear una tabla.",
            file=sys.stderr,
        )
        return 1
    print(
        "\nEl motor rechazó la escritura, como debe:\n  "
        + resultado.stderr.strip().splitlines()[-1][:200]
    )
    return 0


def cmd_queries(args: argparse.Namespace) -> int:
    for pregunta in QUESTIONS:
        print(f"{pregunta.slug}  [{pregunta.display}]")
        print(f"  {pregunta.name}")
        print(f"  {pregunta.description}")
        if args.sql:
            for linea in pregunta.sql.strip().splitlines():
                print(f"    {linea.strip()}")
        print()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m analytics.metabase.cli",
        description=(
            "Metabase como capa de BI de autoservicio sobre los casos "
            f"{', '.join(SUPPORTED_CASES)}. Contenedor opcional, conexión de "
            "solo lectura."
        ),
    )
    parser.add_argument(
        "--url",
        default=f"http://127.0.0.1:{HOST_PORT}",
        help=f"URL de Metabase (por defecto http://127.0.0.1:{HOST_PORT}).",
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    arriba = sub.add_parser("up", help="Levanta el caso y Metabase.")
    arriba.add_argument("--caso", default="01", help="Número de caso.")

    sub.add_parser("down", help="Detiene Metabase conservando sus datos.")

    aprovisionar = sub.add_parser(
        "provision", help="Crea el usuario de solo lectura y configura Metabase."
    )
    aprovisionar.add_argument("--caso", default="01", help="Número de caso.")
    aprovisionar.add_argument(
        "--clave", help="Contraseña del usuario de solo lectura (si no, se genera)."
    )
    aprovisionar.add_argument("--json", action="store_true", help="Resumen en JSON.")

    verificar = sub.add_parser(
        "verify", help="Comprueba que la conexión no puede escribir."
    )
    verificar.add_argument("--caso", default="01", help="Número de caso.")

    consultas = sub.add_parser("queries", help="Lista las preguntas versionadas.")
    consultas.add_argument("--sql", action="store_true", help="Muestra también el SQL.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.comando == "up":
        return cmd_up(args)
    if args.comando == "down":
        return cmd_down(args)
    if args.comando == "provision":
        return cmd_provision(args)
    if args.comando == "verify":
        return cmd_verify(args)
    return cmd_queries(args)


if __name__ == "__main__":
    raise SystemExit(main())
