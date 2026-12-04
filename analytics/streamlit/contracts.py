"""Contratos de datos de la capa Streamlit.

Un contrato es el acuerdo entre el motor de un caso y lo que la aplicación
dibuja: nombre de dataset estable, orden fijo de columnas, tipo declarado y
grano de una fila. La aplicación se ata al contrato, no a la tabla: si mañana
el caso añade una columna, la exportación sigue teniendo la misma forma.

Se reutiliza la forma de contrato de :mod:`analytics.common`, que es la misma
que usa la capa de Power BI. Lo que cambia es el contenido, no el mecanismo.
"""

from __future__ import annotations

from analytics.common import Column, DatasetContract

# ---------------------------------------------------------------------------
# Caso 04 — receptor FastAPI con SQLite embebida
# ---------------------------------------------------------------------------
# Tabla de origen (cases/04-node-to-fastapi/dest/main.py):
#
#     CREATE TABLE IF NOT EXISTS social_posts (
#         id TEXT PRIMARY KEY,
#         text TEXT,
#         channel TEXT,
#         scheduled_at TEXT,
#         created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
#     )
#
# El contrato reordena las columnas para que la clave y las dimensiones vayan
# primero y el texto libre al final: así la vista previa de la aplicación es
# legible sin desplazamiento horizontal.

CASE04_POSTS = DatasetContract(
    name="case04_posts",
    case_id="04",
    engine="sqlite",
    grain="una publicación recibida por el receptor FastAPI",
    description=(
        "Publicaciones que el receptor del caso 04 persistió en su SQLite "
        "embebida, tal como llegaron desde n8n."
    ),
    columns=(
        Column("id", "text", "Identificador de la publicación (clave primaria)."),
        Column("channel", "text", "Canal lógico al que iba dirigida."),
        Column(
            "scheduled_at",
            "timestamp",
            "Publicación programada declarada por el emisor, si la hubo.",
        ),
        Column(
            "created_at",
            "timestamp",
            "Momento en que el receptor la escribió en SQLite.",
        ),
        Column("text", "text", "Cuerpo de la publicación, truncado para analítica."),
    ),
)

# Datasets crudos por caso, en orden de exportación.
RAW_DATASETS: dict[str, tuple[DatasetContract, ...]] = {
    "04": (CASE04_POSTS,),
}

# Todos los datasets de esta capa indexados por nombre.
DATASETS: dict[str, DatasetContract] = {
    contract.name: contract for group in RAW_DATASETS.values() for contract in group
}


def datasets_for_case(case_id: str) -> tuple[DatasetContract, ...]:
    """Devuelve los contratos de ``case_id`` en esta capa."""
    clave = str(case_id).zfill(2)
    try:
        return RAW_DATASETS[clave]
    except KeyError as exc:
        raise KeyError(
            f"el caso {case_id!r} no tiene adaptador de Streamlit; "
            f"soportados: {', '.join(sorted(RAW_DATASETS))}"
        ) from exc
