"""Adaptador de solo lectura sobre el almacén vectorial del caso 12.

Qué se lee, y por qué no el vector
-----------------------------------
El caso 12 guarda, junto a cada documento, un ``vector(256)`` de pgvector. Ese
vector **no** se exporta, por dos razones:

* en texto ocupa unos 2 000 caracteres, de modo que la redacción —que trunca el
  texto libre a 500— lo dejaría inservible; y
* sacarlo entero convertiría una exportación analítica en un volcado del
  índice, que es justo lo que una capa de BI no debe hacer.

Lo que se exporta son los **resultados de consultarlo**, calculados por el
motor, que es quien sabe hacerlo bien:

``case12_posts``
    Los documentos indexados, sin vector.
``case12_neighbors``
    Los cinco documentos más próximos a cada documento, con su similitud
    coseno. Esto es lo que permite analizar la **recuperación** sin disponer de
    ninguna evaluación etiquetada: la estructura de vecindad del corpus se
    puede leer tal cual.
``case12_embedding_stats``
    La forma de cada vector: dimensiones usadas, componente mayor y norma.
    Revela colisiones del *hashing* y documentos dominados por una palabra.

Transporte y solo lectura
-------------------------
Se ejecuta ``psql`` dentro del contenedor de pgvector, igual que hace la capa
de Power BI con TimescaleDB: sin añadir ningún driver al repositorio. La sesión
se fija en solo lectura con ``PGOPTIONS=-c default_transaction_read_only=on``,
de modo que **el propio servidor** rechaza cualquier escritura aunque una
consulta futura se colara por delante de :func:`assert_read_only`. La
contraseña viaja por el entorno con ``docker exec -e``, nunca en ``argv``.
"""

from __future__ import annotations

import csv
import io
import os
from typing import Any

from analytics.common import (
    MAX_TEXT_LENGTH,
    CaseSource,
    CommandRunner,
    DatasetContract,
    DockerExecTransport,
    assert_read_only,
    coerce_int,
    require_container,
    to_iso,
)

CONTAINER = "social-bot-db-pgvector-12"
DEFAULT_DB = "social_bot"
DEFAULT_USER = "postgres"
DEFAULT_PASSWORD = "change-me-case12-local"

# Vecinos que se guardan por documento. Cinco es el valor por defecto de
# `/search?k=5` en el receptor: la exportación describe lo mismo que ve el RAG.
TOP_K = 5

QUERIES: dict[str, str] = {
    "case12_posts": f"""
        SELECT id,
               channel,
               scheduled_at,
               created_at,
               left(text, {MAX_TEXT_LENGTH}) AS text
        FROM social_posts
        ORDER BY created_at ASC, id ASC
    """,
    # Vecinos más próximos. El LATERAL con LIMIT acota el trabajo a
    # O(n · log n) por documento en vez del producto cartesiano completo: sin
    # él, un corpus de 50 000 documentos generaría 2 500 millones de pares.
    "case12_neighbors": f"""
        SELECT vecindad.post_id,
               vecindad.neighbor_id,
               row_number() OVER (
                   PARTITION BY vecindad.post_id ORDER BY vecindad.distancia
               ) AS rank,
               round((1 - vecindad.distancia)::numeric, 6) AS cosine_similarity
        FROM (
            SELECT a.id AS post_id,
                   vecino.id AS neighbor_id,
                   (a.embedding <=> vecino.embedding) AS distancia
            FROM social_posts a
            CROSS JOIN LATERAL (
                SELECT c.id, c.embedding
                FROM social_posts c
                WHERE c.id <> a.id
                ORDER BY a.embedding <=> c.embedding
                LIMIT {TOP_K}
            ) AS vecino
        ) AS vecindad
        ORDER BY vecindad.post_id ASC, vecindad.distancia ASC
    """,
    # Forma del vector. Se descompone el literal de pgvector en un array de
    # float8 y se agrega una sola vez por documento.
    "case12_embedding_stats": """
        SELECT p.id AS post_id,
               coalesce(array_length(string_to_array(btrim(p.text), ' '), 1), 0)
                   AS tokens,
               forma.non_zero_dims,
               forma.max_component,
               forma.l2_norm
        FROM social_posts p
        CROSS JOIN LATERAL (
            SELECT count(*) FILTER (WHERE componente <> 0) AS non_zero_dims,
                   round(max(componente)::numeric, 6) AS max_component,
                   round(sqrt(sum(componente * componente))::numeric, 6) AS l2_norm
            FROM unnest(
                string_to_array(btrim(p.embedding::text, '[]'), ',')::float8[]
            ) AS componente
        ) AS forma
        ORDER BY p.id ASC
    """,
}

# Columnas que deben salir como entero y como decimal, por dataset.
ENTEROS: dict[str, tuple[str, ...]] = {
    "case12_neighbors": ("rank",),
    "case12_embedding_stats": ("tokens", "non_zero_dims"),
}
DECIMALES: dict[str, tuple[str, ...]] = {
    "case12_neighbors": ("cosine_similarity",),
    "case12_embedding_stats": ("max_component", "l2_norm"),
}
MARCAS: dict[str, tuple[str, ...]] = {
    "case12_posts": ("scheduled_at", "created_at"),
}


class Case12PgvectorSource(CaseSource):
    """Adaptador pgvector de solo lectura para el caso 12."""

    case_id = "12"
    engine = "pgvector"

    def __init__(
        self,
        transport: DockerExecTransport | None = None,
        database: str | None = None,
        user: str | None = None,
        password: str | None = None,
        runner: CommandRunner | None = None,
    ) -> None:
        self.transport = transport or DockerExecTransport(
            CONTAINER, runner=runner or CommandRunner()
        )
        self.database = database or os.getenv("CASE12_DB_NAME", DEFAULT_DB)
        self.user = user or os.getenv("CASE12_DB_USER", DEFAULT_USER)
        self.password = password or os.getenv("CASE12_DB_PASSWORD", DEFAULT_PASSWORD)

    def available(self) -> bool:
        return self.transport.available()

    def describe(self) -> str:
        return (
            f"psql dentro del contenedor {self.transport.container} "
            "(default_transaction_read_only=on)"
        )

    def fetch_page(
        self, contract: DatasetContract, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        try:
            sql = QUERIES[contract.name]
        except KeyError as exc:
            raise KeyError(
                f"el caso 12 no puede servir el dataset {contract.name!r}"
            ) from exc

        sentencia = assert_read_only(sql)
        page_limit, page_offset = int(limit), int(offset)
        if page_limit <= 0 or page_offset < 0:
            raise ValueError("limit debe ser positivo y offset no negativo")

        require_container(self.transport.container, self.transport)
        stdout = self.transport.exec(
            [
                "psql",
                "--no-psqlrc",
                "--csv",
                "--quiet",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                self.user,
                "-d",
                self.database,
                "-c",
                f"{sentencia} LIMIT {page_limit} OFFSET {page_offset}",
            ],
            env={
                "PGPASSWORD": self.password,
                "PGOPTIONS": "-c default_transaction_read_only=on",
            },
        )
        lector = csv.DictReader(io.StringIO(stdout))
        return [self._normalise(contract.name, fila) for fila in lector]

    @staticmethod
    def _normalise(dataset: str, fila: dict[str, Any]) -> dict[str, Any]:
        """Da a cada columna el tipo que declara su contrato."""
        normalizada: dict[str, Any] = dict(fila)
        for clave in MARCAS.get(dataset, ()):
            normalizada[clave] = to_iso(fila.get(clave))
        for clave in ENTEROS.get(dataset, ()):
            normalizada[clave] = coerce_int(fila.get(clave), 0)
        for clave in DECIMALES.get(dataset, ()):
            valor = fila.get(clave)
            try:
                normalizada[clave] = float(valor) if valor not in (None, "") else 0.0
            except (TypeError, ValueError):
                # Un valor que el motor devolvió en un formato inesperado se
                # deja a cero en vez de tumbar la exportación: aparecerá como
                # un dato raro en el análisis, que es información.
                normalizada[clave] = 0.0
        for clave, valor in list(normalizada.items()):
            if valor is None:
                normalizada[clave] = ""
        return normalizada
