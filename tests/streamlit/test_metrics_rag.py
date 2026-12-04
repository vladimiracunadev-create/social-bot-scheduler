"""Pruebas de los indicadores de recuperación del caso 12.

Cada prueba fija la definición de un indicador con un ejemplo cuyo resultado se
puede comprobar a mano. Es lo que permite afirmar que las cifras que muestra la
página significan lo que la documentación dice que significan.

Los nombres de documento siguen el patrón de la verificación real: ``doc-01``,
``doc-02``… para que los ejemplos se lean como lo que se vio en el motor.
"""

from __future__ import annotations

import polars as pl
import pytest

from analytics.streamlit import metrics_rag as mr
from analytics.streamlit.contracts import (
    CASE12_EMBEDDING_STATS,
    CASE12_NEIGHBORS,
    CASE12_POSTS,
)
from analytics.streamlit.metrics import MetricsError


def vecinos(filas) -> pl.DataFrame:
    return pl.DataFrame(
        filas,
        schema={
            "post_id": pl.String,
            "neighbor_id": pl.String,
            "rank": pl.Int64,
            "cosine_similarity": pl.Float64,
        },
        orient="row",
    )


def stats(filas) -> pl.DataFrame:
    return pl.DataFrame(
        filas,
        schema={
            "post_id": pl.String,
            "tokens": pl.Int64,
            "non_zero_dims": pl.Int64,
            "max_component": pl.Float64,
            "l2_norm": pl.Float64,
        },
        orient="row",
    )


def posts(ids) -> pl.DataFrame:
    return pl.DataFrame(
        [(i, "canal", "", "", "texto") for i in ids],
        schema={c: pl.String for c in CASE12_POSTS.column_names},
        orient="row",
    )


VECINOS_VACIOS = vecinos([])
STATS_VACIOS = stats([])


# ---------------------------------------------------------------------------
# Validación de la forma
# ---------------------------------------------------------------------------


def test_los_contratos_del_caso_12_no_exportan_el_vector():
    """El `embedding` se queda en el motor: se exportan sus resultados."""
    assert "embedding" not in CASE12_POSTS.column_names
    assert CASE12_NEIGHBORS.column_names == (
        "post_id",
        "neighbor_id",
        "rank",
        "cosine_similarity",
    )
    assert "max_component" in CASE12_EMBEDDING_STATS.column_names


def test_una_columna_renombrada_se_rechaza():
    malo = vecinos([("a", "b", 1, 0.9)]).rename({"rank": "posicion"})
    with pytest.raises(MetricsError, match="case12_neighbors"):
        mr.vecino_mas_proximo(malo)


# ---------------------------------------------------------------------------
# Redundancia
# ---------------------------------------------------------------------------


def test_casi_duplicados_cuenta_cada_par_una_sola_vez():
    """A es vecino de B y B de A: es UN par redundante, no dos."""
    datos = vecinos(
        [
            ("doc-09", "doc-10", 1, 1.0),
            ("doc-10", "doc-09", 1, 1.0),
        ]
    )
    resultado = mr.casi_duplicados(datos)
    assert resultado.height == 1
    assert resultado.row(0) == ("doc-09", "doc-10", 1.0)


def test_casi_duplicados_respeta_el_umbral():
    datos = vecinos([("a", "b", 1, 0.94), ("c", "d", 1, 0.96)])
    assert mr.casi_duplicados(datos, umbral=0.95).height == 1
    assert mr.casi_duplicados(datos, umbral=0.90).height == 2
    assert mr.casi_duplicados(datos, umbral=0.99).height == 0


def test_casi_duplicados_sin_datos_conserva_las_columnas():
    resultado = mr.casi_duplicados(VECINOS_VACIOS)
    assert resultado.height == 0
    assert resultado.columns == ["documento_a", "documento_b", "similitud"]


# ---------------------------------------------------------------------------
# Aislamiento
# ---------------------------------------------------------------------------


def test_documentos_aislados_usa_solo_el_primer_vecino():
    """Si el MÁS próximo ya está lejos, el documento está aislado."""
    datos = vecinos(
        [
            ("doc-07", "doc-11", 1, 0.26),
            ("doc-07", "doc-08", 2, 0.05),
            ("doc-01", "doc-02", 1, 0.95),
            ("doc-01", "doc-03", 2, 0.01),
        ]
    )
    resultado = mr.documentos_aislados(datos, umbral=0.30)
    assert resultado.get_column("post_id").to_list() == ["doc-07"]


def test_documentos_aislados_ordena_del_mas_aislado_al_menos():
    datos = vecinos([("a", "x", 1, 0.20), ("b", "y", 1, 0.05)])
    assert mr.documentos_aislados(datos).get_column("post_id").to_list() == ["b", "a"]


# ---------------------------------------------------------------------------
# Separabilidad
# ---------------------------------------------------------------------------


def test_separabilidad_calcula_el_margen_entre_el_primero_y_el_segundo():
    datos = vecinos([("doc-01", "doc-02", 1, 0.957), ("doc-01", "doc-03", 2, 0.953)])
    fila = mr.separabilidad(datos).row(0)
    assert fila[0] == "doc-01"
    assert fila[3] == pytest.approx(0.004, abs=1e-6)


def test_separabilidad_detecta_un_empate():
    """Margen cero: el orden entre los dos primeros lo decide el desempate."""
    datos = vecinos([("doc-05", "a", 1, 0.375), ("doc-05", "b", 2, 0.375)])
    assert mr.separabilidad(datos).get_column("margen").to_list() == [0.0]


def test_separabilidad_ordena_del_margen_menor_al_mayor():
    """Lo interesante son los empates, así que van primero."""
    datos = vecinos(
        [
            ("a", "x", 1, 0.9),
            ("a", "y", 2, 0.5),
            ("b", "x", 1, 0.9),
            ("b", "y", 2, 0.89),
        ]
    )
    assert mr.separabilidad(datos).get_column("post_id").to_list() == ["b", "a"]


def test_separabilidad_sin_segundo_vecino_devuelve_vacio():
    datos = vecinos([("a", "x", 1, 0.9)])
    resultado = mr.separabilidad(datos)
    assert resultado.height == 0
    assert resultado.columns == ["post_id", "similitud_1", "similitud_2", "margen"]


# ---------------------------------------------------------------------------
# Distribución
# ---------------------------------------------------------------------------


def test_distribucion_agrupa_en_tramos_de_una_decima():
    datos = vecinos([("a", "b", 1, 0.05), ("c", "d", 1, 0.07), ("e", "f", 1, 0.95)])
    resultado = mr.distribucion_de_similitud(datos)
    tramos = dict(
        zip(
            resultado.get_column("tramo").to_list(),
            resultado.get_column("pares").to_list(),
        )
    )
    assert tramos["[0.0, 0.1)"] == 2
    assert tramos["[0.9, 1.0)"] == 1


def test_la_similitud_maxima_cae_en_el_ultimo_tramo_y_no_en_uno_nuevo():
    """1.0 debe contarse en [0.9, 1.0), no abrir un tramo [1.0, 1.1)."""
    resultado = mr.distribucion_de_similitud(vecinos([("a", "b", 1, 1.0)]))
    assert resultado.get_column("tramo").to_list() == ["[0.9, 1.0)"]


def test_distribucion_sin_datos():
    assert mr.distribucion_de_similitud(VECINOS_VACIOS).height == 0


# ---------------------------------------------------------------------------
# Forma de los vectores
# ---------------------------------------------------------------------------


def test_forma_calcula_cobertura_y_colisiones_estimadas():
    datos = stats([("doc-11", 24, 20, 0.648886, 1.0)])
    fila = mr.forma_de_los_vectores(datos).row(0, named=True)
    assert fila["colisiones_estimadas"] == 4
    assert fila["cobertura_pct"] == pytest.approx(7.8, abs=0.1)


def test_forma_ordena_por_componente_dominante():
    datos = stats([("a", 9, 8, 0.60, 1.0), ("b", 1, 1, 1.0, 1.0)])
    assert mr.forma_de_los_vectores(datos).get_column("post_id").to_list() == ["b", "a"]


def test_colisiones_solo_lista_los_documentos_con_diferencia_positiva():
    datos = stats([("doc-09", 1, 1, 1.0, 1.0), ("doc-10", 4, 1, 1.0, 1.0)])
    resultado = mr.colisiones_de_hashing(datos)
    assert resultado.get_column("post_id").to_list() == ["doc-10"]
    assert resultado.get_column("colisiones_estimadas").to_list() == [3]


def test_colisiones_sin_datos():
    assert mr.colisiones_de_hashing(STATS_VACIOS).height == 0


# ---------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------


def test_summarise_rag_reproduce_la_verificacion_real():
    """Las cifras que se vieron con los 12 documentos del motor real."""
    documentos = posts([f"doc-{i:02d}" for i in range(1, 13)])
    vecindad = vecinos(
        [
            ("doc-09", "doc-10", 1, 1.0),
            ("doc-10", "doc-09", 1, 1.0),
            ("doc-01", "doc-02", 1, 0.957427),
            ("doc-01", "doc-03", 2, 0.953463),
            ("doc-12", "doc-06", 1, 0.085749),
            ("doc-07", "doc-11", 1, 0.264907),
        ]
    )
    forma = stats([(f"doc-{i:02d}", 8, 8, 0.6, 1.0) for i in range(1, 13)])
    resumen = mr.summarise_rag(documentos, vecindad, forma)
    assert resumen.documentos == 12
    assert resumen.pares_evaluados == 6
    # doc-09/doc-10, doc-01/doc-02 y doc-01/doc-03
    assert resumen.casi_duplicados == 3
    # doc-12 (0,086) y doc-07 (0,265) por debajo de 0,30
    assert resumen.aislados == 2
    assert resumen.dimensiones_usadas_media == 8.0


def test_porcentaje_de_duplicados_y_cobertura():
    documentos = posts(["a", "b", "c", "d"])
    vecindad = vecinos([("a", "b", 1, 0.99), ("b", "a", 1, 0.99)])
    forma = stats([(i, 10, 64, 0.5, 1.0) for i in "abcd"])
    resumen = mr.summarise_rag(documentos, vecindad, forma)
    assert resumen.casi_duplicados == 1
    assert resumen.porcentaje_duplicados == 25.0
    assert resumen.cobertura_dimensional == 25.0


def test_summarise_rag_sin_vecinos_no_divide_por_cero():
    resumen = mr.summarise_rag(posts([]), VECINOS_VACIOS, STATS_VACIOS)
    assert resumen.documentos == 0
    assert resumen.porcentaje_duplicados == 0.0
    assert resumen.cobertura_dimensional == 0.0
