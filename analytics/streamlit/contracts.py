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

# ---------------------------------------------------------------------------
# Caso 12 — receptor RAG con pgvector
# ---------------------------------------------------------------------------
# Tabla de origen (cases/12-python-to-rag/dest/main.py):
#
#     CREATE TABLE IF NOT EXISTS social_posts (
#         id TEXT PRIMARY KEY,
#         text TEXT NOT NULL,
#         channel TEXT NOT NULL DEFAULT 'default',
#         scheduled_at TEXT,
#         created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
#         embedding vector(256)
#     )
#
# La columna `embedding` NO se exporta. Un vector de 256 componentes ocupa unos
# 2 000 caracteres en texto, lo que la redacción truncaría a 500 dejándolo
# inservible, y sacarlo entero convertiría una exportación analítica en un
# volcado del índice. Lo que se exporta son los **resultados** de consultar ese
# vector: vecinos más próximos y estadísticos del propio vector, calculados por
# pgvector, que es quien sabe hacerlo bien.

CASE12_POSTS = DatasetContract(
    name="case12_posts",
    case_id="12",
    engine="pgvector",
    grain="un documento indexado en el almacén vectorial",
    description=(
        "Documentos que el receptor RAG del caso 12 indexó en pgvector, sin "
        "su vector."
    ),
    columns=(
        Column("id", "text", "Identificador del documento (clave primaria)."),
        Column("channel", "text", "Canal lógico del documento."),
        Column("scheduled_at", "timestamp", "Publicación programada, si la hubo."),
        Column("created_at", "timestamp", "Momento de la indexación."),
        Column("text", "text", "Cuerpo indexado, truncado para analítica."),
    ),
)

CASE12_NEIGHBORS = DatasetContract(
    name="case12_neighbors",
    case_id="12",
    engine="pgvector",
    grain="un vecino próximo de un documento, en su posición del ranking",
    description=(
        "Los cinco documentos más próximos a cada documento por distancia "
        "coseno, calculados por pgvector."
    ),
    columns=(
        Column("post_id", "text", "Documento desde el que se busca."),
        Column("neighbor_id", "text", "Documento recuperado."),
        Column("rank", "integer", "Posición en el ranking, 1 = más próximo."),
        Column(
            "cosine_similarity",
            "decimal",
            "Similitud coseno (1 - distancia); 1,0 es idéntico.",
        ),
    ),
)

CASE12_EMBEDDING_STATS = DatasetContract(
    name="case12_embedding_stats",
    case_id="12",
    engine="pgvector",
    grain="un documento con los estadísticos de su vector",
    description=(
        "Forma del vector de cada documento: cuántas dimensiones usa, cuánto "
        "pesa su componente mayor y su norma."
    ),
    columns=(
        Column("post_id", "text", "Documento al que pertenece el vector."),
        Column("tokens", "integer", "Palabras del cuerpo, separadas por espacios."),
        Column(
            "non_zero_dims",
            "integer",
            "Dimensiones distintas de cero de las 256 disponibles.",
        ),
        Column(
            "max_component",
            "decimal",
            "Mayor componente del vector normalizado; alto = una palabra domina.",
        ),
        Column(
            "l2_norm", "decimal", "Norma euclídea; debe valer 1,0 si está normalizado."
        ),
    ),
)

# Datasets crudos por caso, en orden de exportación.
RAW_DATASETS: dict[str, tuple[DatasetContract, ...]] = {
    "04": (CASE04_POSTS,),
    "12": (CASE12_POSTS, CASE12_NEIGHBORS, CASE12_EMBEDDING_STATS),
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
