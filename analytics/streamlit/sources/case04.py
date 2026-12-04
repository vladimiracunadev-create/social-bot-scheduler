"""Adaptador de solo lectura sobre la SQLite embebida del caso 04.

El problema de transporte
-------------------------
El caso 04 no publica su base de datos: ``social_bot.db`` es un fichero dentro
del contenedor ``social-bot-dest-fastapi``, sin puerto, sin credenciales y sin
ruta HTTP que exponga las filas (``/logs`` devuelve el fichero de log, no la
tabla). No hay driver al que conectarse desde el anfitrión.

La solución es la misma que usa la capa de Power BI para los demás casos:
**ejecutar el cliente que ya vive dentro del contenedor**. Aquí el "cliente" es
el propio intérprete de Python de la imagen, que trae el módulo ``sqlite3`` de
la biblioteca estándar. No se instala nada, no se añade ninguna dependencia al
caso y no se publica ningún puerto nuevo.

Tres garantías de que esto no toca el caso
------------------------------------------
1. **La sentencia se valida antes de salir.** ``assert_read_only`` rechaza
   cualquier cosa que no sea un único ``SELECT``/``WITH``.
2. **La conexión se abre en modo de solo lectura.** El lector usa la URI
   ``file:...?mode=ro``, así que incluso si una sentencia burlara el guardia,
   SQLite la rechazaría: ``mode=ro`` no permite escritura ni crea el fichero.
3. **La consulta viaja por el entorno, no por ``argv``.** Se pasa con
   ``docker exec -e NOMBRE`` (sin valor), de modo que no aparece en la tabla de
   procesos del anfitrión. Es el mismo mecanismo que la capa de Power BI usa
   para las contraseñas.
"""

from __future__ import annotations

import json
from typing import Any

from analytics.common import (
    CaseSource,
    CommandRunner,
    DatasetContract,
    DockerExecTransport,
    TransportError,
    assert_read_only,
    require_container,
    to_iso,
)
from analytics.streamlit.contracts import CASE04_POSTS

# Contenedor del receptor, tal como lo nombra docker-compose.yml.
CONTAINER = "social-bot-dest-fastapi"

# Ruta del fichero SQLite dentro del contenedor. El receptor lo abre como
# "social_bot.db" relativo a su WORKDIR, que el Dockerfile fija en /app.
DB_PATH = "/app/social_bot.db"

# Programa que se ejecuta DENTRO del contenedor. Lee la consulta y los límites
# del entorno, abre la base en modo de solo lectura y emite una línea JSON por
# fila. Se mantiene en una sola cadena para pasarlo con `python -c`.
READER = """
import json, os, sqlite3, sys
ruta = os.environ["SBS_DB_PATH"]
consulta = os.environ["SBS_QUERY"]
limite = int(os.environ["SBS_LIMIT"])
desplazamiento = int(os.environ["SBS_OFFSET"])
# mode=ro: SQLite abre el fichero sin permitir escritura y sin crearlo si falta.
conexion = sqlite3.connect("file:%s?mode=ro" % ruta, uri=True)
conexion.row_factory = sqlite3.Row
try:
    filas = conexion.execute(consulta, (limite, desplazamiento)).fetchall()
finally:
    conexion.close()
for fila in filas:
    sys.stdout.write(json.dumps({k: fila[k] for k in fila.keys()}, default=str))
    sys.stdout.write("\\n")
"""

# Consulta por dataset. El orden es determinista (created_at, id) para que la
# paginación no repita ni se salte filas mientras el caso sigue recibiendo
# publicaciones.
QUERIES: dict[str, str] = {
    CASE04_POSTS.name: (
        "SELECT id, channel, scheduled_at, created_at, text "
        "FROM social_posts ORDER BY created_at, id LIMIT ? OFFSET ?"
    ),
}


class Case04SQLiteSource(CaseSource):
    """Lee ``social_posts`` de la SQLite embebida del caso 04."""

    case_id = "04"
    engine = "sqlite"

    def __init__(
        self,
        container: str = CONTAINER,
        db_path: str = DB_PATH,
        runner: CommandRunner | None = None,
    ) -> None:
        self.container = container
        self.db_path = db_path
        self.transport = DockerExecTransport(
            container=container, runner=runner or CommandRunner()
        )

    def available(self) -> bool:
        """``True`` cuando el contenedor del receptor está en marcha."""
        return self.transport.available()

    def describe(self) -> str:
        return f"docker exec {self.container} python (sqlite3 sobre {self.db_path})"

    def fetch_page(
        self, contract: DatasetContract, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        """Devuelve como máximo ``limit`` filas de ``contract`` desde ``offset``."""
        try:
            consulta = QUERIES[contract.name]
        except KeyError as exc:
            raise KeyError(
                f"la capa Streamlit no sabe leer {contract.name!r} del caso 04"
            ) from exc

        require_container(self.container, self.transport)
        salida = self.transport.exec(
            ["python", "-c", READER],
            env={
                "SBS_DB_PATH": self.db_path,
                "SBS_QUERY": assert_read_only(consulta),
                "SBS_LIMIT": str(limit),
                "SBS_OFFSET": str(offset),
            },
        )
        return [
            self._normalise(linea) for linea in salida.splitlines() if linea.strip()
        ]

    @staticmethod
    def _normalise(linea: str) -> dict[str, Any]:
        """Convierte una línea JSON del lector en una fila con tipos estables."""
        try:
            fila = json.loads(linea)
        except json.JSONDecodeError as exc:
            raise TransportError(
                f"el lector del caso 04 emitió una línea que no es JSON: {linea[:120]!r}"
            ) from exc
        return {
            "id": str(fila.get("id") or ""),
            "channel": str(fila.get("channel") or ""),
            # SQLite guarda las marcas temporales como texto; to_iso las deja en
            # ISO-8601 sin ambigüedad de configuración regional.
            "scheduled_at": to_iso(fila.get("scheduled_at")),
            "created_at": to_iso(fila.get("created_at")),
            "text": str(fila.get("text") or ""),
        }
