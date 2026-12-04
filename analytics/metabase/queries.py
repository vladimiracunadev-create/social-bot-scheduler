"""Consultas e indicadores que esta capa publica en Metabase.

Por qué viven en código y no sólo dentro de Metabase
-----------------------------------------------------
Una pregunta creada a mano en la interfaz existe únicamente en la base de
aplicación de Metabase: no se revisa en un *pull request*, no se puede
reproducir en otra instalación y desaparece si alguien borra el volumen. Las
que están aquí se aprovisionan por API, así que:

* se versionan y se revisan como cualquier otro código;
* se pueden volver a crear en un Metabase vacío con una sola orden;
* y su SQL se puede **probar** sin levantar Metabase (ver
  ``tests/metabase/``).

Eso no sustituye al uso normal de la herramienta —el valor de Metabase es
precisamente que alguien haga la pregunta que nadie previó— sino que da un
punto de partida que no depende de la memoria de nadie.

Qué miden, y por qué cada una
-----------------------------
Las cinco preguntas están pensadas para un receptor de integraciones, no para
un escaparate: miden **salud de la integración**, no vanidad.
"""

from __future__ import annotations

from dataclasses import dataclass

from analytics.common import assert_read_only


@dataclass(frozen=True)
class SavedQuestion:
    """Una pregunta que esta capa publica en Metabase."""

    slug: str
    name: str
    description: str
    sql: str
    display: str = "table"

    def __post_init__(self) -> None:
        # Toda consulta que esta capa publica pasa por el mismo guardia de solo
        # lectura que usan los adaptadores: una pregunta guardada no puede ser
        # una escritura, ni siquiera por accidente.
        assert_read_only(self.sql)


# ---------------------------------------------------------------------------
# Las preguntas. El SQL es MySQL/MariaDB: los dos casos comparten dialecto, que
# es precisamente lo que el caso 02 viene a comprobar.
# ---------------------------------------------------------------------------

VOLUMEN_POR_CANAL = SavedQuestion(
    slug="volumen-por-canal",
    name="Volumen por canal",
    description=(
        "Publicaciones recibidas por canal, con su cuota. El canal se "
        "normaliza aquí porque el receptor acepta cualquier cadena: sin eso, "
        "'Twitter' y 'twitter ' contarían como dos canales."
    ),
    display="bar",
    sql="""
        SELECT
            COALESCE(NULLIF(LOWER(TRIM(channel)), ''), '(sin canal)') AS canal,
            COUNT(*) AS publicaciones,
            ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS cuota_pct
        FROM social_posts
        GROUP BY canal
        ORDER BY publicaciones DESC
    """,
)

ACTIVIDAD_DIARIA = SavedQuestion(
    slug="actividad-diaria",
    name="Actividad diaria",
    description=(
        "Publicaciones por día de recepción. A diferencia del hecho diario de "
        "dbt, esta consulta NO rellena los días vacíos: Metabase pregunta "
        "sobre el motor vivo y el relleno exige un calendario, que es trabajo "
        "de una capa de transformación."
    ),
    display="line",
    sql="""
        SELECT
            DATE(created_at) AS dia,
            COUNT(*) AS publicaciones,
            COUNT(DISTINCT COALESCE(NULLIF(TRIM(channel), ''), '(sin canal)'))
                AS canales_activos
        FROM social_posts
        GROUP BY dia
        ORDER BY dia
    """,
)

PROGRAMACION_PENDIENTE = SavedQuestion(
    slug="programacion-pendiente",
    name="Programaciones pendientes",
    description=(
        "Publicaciones cuya fecha programada todavía no ha llegado. Es la "
        "pregunta operativa del caso: qué hay en cola ahora mismo."
    ),
    sql="""
        SELECT
            id,
            COALESCE(NULLIF(TRIM(channel), ''), '(sin canal)') AS canal,
            scheduled_at,
            created_at,
            TIMESTAMPDIFF(MINUTE, NOW(), scheduled_at) AS minutos_restantes
        FROM social_posts
        WHERE scheduled_at IS NOT NULL
          AND scheduled_at > NOW()
        ORDER BY scheduled_at
    """,
)

REINTENTOS_DEL_EMISOR = SavedQuestion(
    slug="reintentos-del-emisor",
    name="Reintentos del emisor",
    description=(
        "Cuerpos que aparecen más de una vez con identificadores distintos. "
        "El receptor deduplica por `id` (ON DUPLICATE KEY UPDATE), así que un "
        "emisor que reintenta generando un identificador nuevo entra dos "
        "veces y sólo esta consulta lo ve."
    ),
    sql="""
        SELECT
            LEFT(text, 120) AS cuerpo,
            COUNT(*) AS veces,
            GROUP_CONCAT(id ORDER BY id SEPARATOR ', ') AS identificadores,
            MIN(created_at) AS primera,
            MAX(created_at) AS ultima
        FROM social_posts
        GROUP BY text
        HAVING COUNT(*) > 1
        ORDER BY veces DESC, cuerpo
    """,
)

SALUD_DE_LA_INTEGRACION = SavedQuestion(
    slug="salud-de-la-integracion",
    name="Salud de la integración",
    description=(
        "Cifras de cabecera en una sola fila: volumen, canales, cobertura de "
        "programación y ventana temporal. Es lo que se mira primero para "
        "saber si el caso está recibiendo tráfico."
    ),
    # `table` y no `scalar`: la visualización escalar de Metabase muestra
    # UNA sola celda, así que de las siete columnas de esta pregunta sólo se
    # veía la primera. Se comprobó mirando la interfaz, no la documentación.
    display="table",
    sql="""
        SELECT
            COUNT(*) AS publicaciones,
            COUNT(DISTINCT COALESCE(NULLIF(TRIM(channel), ''), '(sin canal)'))
                AS canales,
            SUM(CASE WHEN scheduled_at IS NOT NULL THEN 1 ELSE 0 END)
                AS con_programacion,
            ROUND(
                100 * SUM(CASE WHEN scheduled_at IS NOT NULL THEN 1 ELSE 0 END)
                / NULLIF(COUNT(*), 0),
                1
            ) AS pct_programadas,
            MIN(created_at) AS primera_recepcion,
            MAX(created_at) AS ultima_recepcion,
            TIMESTAMPDIFF(MINUTE, MAX(created_at), NOW())
                AS minutos_desde_la_ultima
        FROM social_posts
    """,
)

# Orden de publicación en Metabase: de lo general a lo concreto, que es como se
# leen en la colección.
QUESTIONS: tuple[SavedQuestion, ...] = (
    SALUD_DE_LA_INTEGRACION,
    VOLUMEN_POR_CANAL,
    ACTIVIDAD_DIARIA,
    PROGRAMACION_PENDIENTE,
    REINTENTOS_DEL_EMISOR,
)

QUESTIONS_BY_SLUG: dict[str, SavedQuestion] = {q.slug: q for q in QUESTIONS}


def question(slug: str) -> SavedQuestion:
    """Devuelve la pregunta ``slug`` o explica cuáles hay."""
    try:
        return QUESTIONS_BY_SLUG[slug]
    except KeyError as exc:
        raise KeyError(
            f"no existe la pregunta {slug!r}; disponibles: "
            f"{', '.join(sorted(QUESTIONS_BY_SLUG))}"
        ) from exc
