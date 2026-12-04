"""Indicadores de recuperación del caso 12, calculados con Polars.

El problema: medir un RAG sin evaluaciones etiquetadas
-------------------------------------------------------
La forma habitual de evaluar una recuperación es tener un conjunto de consultas
con sus respuestas correctas y medir *recall@k* o *MRR*. Este laboratorio **no
tiene nada de eso**, y fingir que lo tiene sería el peor resultado posible:
cifras con nombre de métrica estándar calculadas sobre datos que no la
soportan.

Lo que sí se puede medir sin etiquetas es la **estructura del corpus y de sus
vectores**, que es donde aparecen los problemas reales de un RAG antes de que
nadie escriba una consulta:

1. **Redundancia.** Si muchos documentos son casi idénticos entre sí, cualquier
   recuperación devolverá cinco variantes de lo mismo y el contexto que llegue
   al modelo tendrá una sola idea repetida cinco veces.
2. **Separabilidad.** La diferencia entre el vecino más próximo y el segundo
   dice cuán distinguible es cada documento. Si esa diferencia es casi nula, el
   orden de los resultados es prácticamente aleatorio.
3. **Aislamiento.** Documentos cuyo vecino más próximo está lejísimos: nunca se
   recuperarán salvo que la consulta los nombre casi literalmente.
4. **Forma del vector.** El caso 12 usa un *embedding* por *hashing*: cada
   palabra suma 1 en la dimensión ``md5(palabra) mod 256``. Eso tiene dos
   consecuencias medibles —cuántas dimensiones usa cada documento y cuánto pesa
   su componente mayor— que delatan colisiones y documentos dominados por una
   sola palabra.

Ninguno de estos cuatro indicadores necesita una sola etiqueta, y los cuatro
dicen algo accionable. Eso es lo que esta capa aporta sobre el caso 12, y lo que
ninguna herramienta de BI de esta matriz calcula.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from analytics.streamlit.contracts import (
    CASE12_EMBEDDING_STATS,
    CASE12_NEIGHBORS,
    CASE12_POSTS,
)
from analytics.streamlit.metrics import MetricsError

# Por encima de esta similitud coseno, dos documentos se consideran casi
# duplicados. 0,95 no es un número mágico: es el umbral a partir del cual, con
# un embedding de hashing normalizado, dos textos comparten prácticamente el
# mismo vocabulario. La aplicación lo deja ajustar.
UMBRAL_DUPLICADO = 0.95

# Por debajo de esta similitud, el vecino más próximo de un documento está tan
# lejos que ese documento queda efectivamente aislado del corpus.
UMBRAL_AISLADO = 0.30

# Dimensiones del vector del caso 12 (cases/12-python-to-rag/dest/main.py).
DIMENSIONES = 256


@dataclass(frozen=True)
class ResumenRag:
    """Cifras de cabecera de la salud del corpus."""

    documentos: int
    pares_evaluados: int
    similitud_media: float
    casi_duplicados: int
    aislados: int
    dimensiones_usadas_media: float

    @property
    def porcentaje_duplicados(self) -> float:
        if self.documentos == 0:
            return 0.0
        return round(100 * self.casi_duplicados / self.documentos, 1)

    @property
    def cobertura_dimensional(self) -> float:
        """Qué fracción de las 256 dimensiones usa un documento medio."""
        return round(100 * self.dimensiones_usadas_media / DIMENSIONES, 1)


def _validar(marco: pl.DataFrame, contrato) -> pl.DataFrame:
    esperadas = list(contrato.column_names)
    if list(marco.columns) != esperadas:
        raise MetricsError(
            f"las columnas {list(marco.columns)} no coinciden con el contrato "
            f"{contrato.name} {esperadas}"
        )
    return marco


def load_posts(csv_path) -> pl.DataFrame:
    return _validar(
        pl.read_csv(csv_path, encoding="utf8-lossy", infer_schema_length=0),
        CASE12_POSTS,
    )


def load_neighbors(csv_path) -> pl.DataFrame:
    """Carga los vecinos imponiendo los tipos numéricos del contrato."""
    marco = pl.read_csv(
        csv_path,
        encoding="utf8-lossy",
        schema_overrides={
            "post_id": pl.String,
            "neighbor_id": pl.String,
            "rank": pl.Int64,
            "cosine_similarity": pl.Float64,
        },
    )
    return _validar(marco, CASE12_NEIGHBORS)


def load_stats(csv_path) -> pl.DataFrame:
    marco = pl.read_csv(
        csv_path,
        encoding="utf8-lossy",
        schema_overrides={
            "post_id": pl.String,
            "tokens": pl.Int64,
            "non_zero_dims": pl.Int64,
            "max_component": pl.Float64,
            "l2_norm": pl.Float64,
        },
    )
    return _validar(marco, CASE12_EMBEDDING_STATS)


def vecino_mas_proximo(vecinos: pl.DataFrame) -> pl.DataFrame:
    """El vecino de rango 1 de cada documento, con su similitud."""
    _validar(vecinos, CASE12_NEIGHBORS)
    return vecinos.filter(pl.col("rank") == 1).select(
        "post_id", "neighbor_id", "cosine_similarity"
    )


def casi_duplicados(
    vecinos: pl.DataFrame, umbral: float = UMBRAL_DUPLICADO
) -> pl.DataFrame:
    """Pares de documentos cuya similitud supera ``umbral``.

    Cada par aparece **una sola vez**: si A es vecino de B y B de A, se conserva
    la pareja ordenada alfabéticamente. Sin esa normalización, el recuento de
    redundancia saldría al doble.
    """
    _validar(vecinos, CASE12_NEIGHBORS)
    vacio = pl.DataFrame(
        schema={
            "documento_a": pl.String,
            "documento_b": pl.String,
            "similitud": pl.Float64,
        }
    )
    if vecinos.height == 0:
        return vacio
    pares = (
        vecinos.filter(pl.col("cosine_similarity") >= umbral)
        .with_columns(
            pl.min_horizontal("post_id", "neighbor_id").alias("documento_a"),
            pl.max_horizontal("post_id", "neighbor_id").alias("documento_b"),
        )
        .group_by("documento_a", "documento_b")
        .agg(pl.col("cosine_similarity").max().alias("similitud"))
        .sort(["similitud", "documento_a"], descending=[True, False])
    )
    return pares if pares.height else vacio


def documentos_aislados(
    vecinos: pl.DataFrame, umbral: float = UMBRAL_AISLADO
) -> pl.DataFrame:
    """Documentos cuyo vecino más próximo está por debajo de ``umbral``.

    Son los que una recuperación no devolverá nunca salvo que la consulta los
    nombre casi literalmente: están solos en el espacio vectorial.
    """
    proximos = vecino_mas_proximo(vecinos)
    return proximos.filter(pl.col("cosine_similarity") < umbral).sort(
        "cosine_similarity"
    )


def separabilidad(vecinos: pl.DataFrame) -> pl.DataFrame:
    """Diferencia entre el primer y el segundo vecino de cada documento.

    Interpretación: un margen amplio significa que el primer resultado de una
    recuperación está claramente por delante del segundo. Un margen casi nulo
    significa que el orden entre ambos lo decide el ruido, de modo que dos
    ejecuciones pueden devolverlos en orden distinto sin que nada haya cambiado.
    """
    _validar(vecinos, CASE12_NEIGHBORS)
    vacio = pl.DataFrame(
        schema={
            "post_id": pl.String,
            "similitud_1": pl.Float64,
            "similitud_2": pl.Float64,
            "margen": pl.Float64,
        }
    )
    if vecinos.height == 0:
        return vacio
    primeros = vecinos.filter(pl.col("rank") == 1).select(
        "post_id", pl.col("cosine_similarity").alias("similitud_1")
    )
    segundos = vecinos.filter(pl.col("rank") == 2).select(
        "post_id", pl.col("cosine_similarity").alias("similitud_2")
    )
    unidos = primeros.join(segundos, on="post_id", how="inner")
    if unidos.height == 0:
        return vacio
    return unidos.with_columns(
        (pl.col("similitud_1") - pl.col("similitud_2")).round(6).alias("margen")
    ).sort("margen")


def distribucion_de_similitud(vecinos: pl.DataFrame, cubos: int = 10) -> pl.DataFrame:
    """Histograma de la similitud de todos los pares vecino exportados.

    Sirve para ver de un vistazo si el corpus está concentrado (todo muy
    parecido, recuperación poco informativa) o disperso (documentos
    independientes entre sí).
    """
    _validar(vecinos, CASE12_NEIGHBORS)
    vacio = pl.DataFrame(schema={"tramo": pl.String, "pares": pl.UInt32})
    if vecinos.height == 0:
        return vacio
    ancho = 1.0 / cubos
    return (
        vecinos.with_columns(
            (
                (pl.col("cosine_similarity").clip(0.0, 0.9999) / ancho)
                .floor()
                .cast(pl.Int64)
            ).alias("cubo")
        )
        .group_by("cubo")
        .agg(pl.len().alias("pares"))
        .sort("cubo")
        .with_columns(
            (
                pl.lit("[")
                + (pl.col("cubo") * ancho).round(2).cast(pl.String)
                + pl.lit(", ")
                + ((pl.col("cubo") + 1) * ancho).round(2).cast(pl.String)
                + pl.lit(")")
            ).alias("tramo")
        )
        .select("tramo", "pares")
    )


def forma_de_los_vectores(stats: pl.DataFrame) -> pl.DataFrame:
    """Documentos ordenados por concentración de su vector.

    ``max_component`` alto significa que una sola palabra domina el vector del
    documento, de modo que el documento se recuperará sobre todo por esa
    palabra. Con un *embedding* de hashing eso ocurre en textos cortos y en
    textos con una palabra muy repetida.
    """
    _validar(stats, CASE12_EMBEDDING_STATS)
    if stats.height == 0:
        return stats
    return stats.with_columns(
        (100 * pl.col("non_zero_dims") / DIMENSIONES).round(1).alias("cobertura_pct"),
        (pl.col("tokens") - pl.col("non_zero_dims")).alias("colisiones_estimadas"),
    ).sort("max_component", descending=True)


def colisiones_de_hashing(stats: pl.DataFrame) -> pl.DataFrame:
    """Documentos con menos dimensiones ocupadas que palabras distintas.

    Con un *embedding* por hashing, dos palabras distintas pueden caer en la
    misma dimensión. Cuando eso pasa, el vector deja de distinguirlas y la
    recuperación las confunde. ``tokens - non_zero_dims`` es una **cota
    superior** del número de colisiones: también crece cuando el texto repite
    palabras, cosa que el dato exportado no permite separar. Se nombra como
    estimación, no como medida, justamente por eso.
    """
    forma = forma_de_los_vectores(stats)
    if forma.height == 0:
        return forma
    return forma.filter(pl.col("colisiones_estimadas") > 0).sort(
        "colisiones_estimadas", descending=True
    )


def summarise_rag(
    posts: pl.DataFrame,
    vecinos: pl.DataFrame,
    stats: pl.DataFrame,
    umbral_duplicado: float = UMBRAL_DUPLICADO,
    umbral_aislado: float = UMBRAL_AISLADO,
) -> ResumenRag:
    """Cifras de cabecera de la salud del corpus."""
    _validar(posts, CASE12_POSTS)
    _validar(vecinos, CASE12_NEIGHBORS)
    _validar(stats, CASE12_EMBEDDING_STATS)
    if vecinos.height == 0:
        return ResumenRag(posts.height, 0, 0.0, 0, 0, 0.0)
    duplicados = casi_duplicados(vecinos, umbral_duplicado)
    aislados = documentos_aislados(vecinos, umbral_aislado)
    media_dims = (
        float(stats.get_column("non_zero_dims").mean()) if stats.height else 0.0
    )
    return ResumenRag(
        documentos=posts.height,
        pares_evaluados=vecinos.height,
        similitud_media=round(float(vecinos.get_column("cosine_similarity").mean()), 4),
        casi_duplicados=duplicados.height,
        aislados=aislados.height,
        dimensiones_usadas_media=round(media_dims, 1),
    )
