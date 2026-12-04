"""Pruebas de los indicadores del caso 04.

Por qué estas pruebas son el argumento de la integración
--------------------------------------------------------
La ventaja de calcular con Polars en vez de con DAX dentro de un ``.pbix`` es
que la definición de cada indicador se puede fijar con un ejemplo que se
comprueba a mano. Eso es lo que hay aquí: para cada métrica, unas pocas filas
cuyo resultado se puede verificar contando con los dedos.

Si alguien cambia la definición de un indicador, una de estas pruebas falla y
obliga a decidirlo a propósito. Con una medida dentro de un fichero binario,
ese cambio pasaría inadvertido.
"""

from __future__ import annotations

import polars as pl
import pytest

from analytics.streamlit import metrics
from analytics.streamlit.contracts import CASE04_POSTS
from analytics.streamlit.sample_data import CASE04_POSTS_ROWS


def marco(filas) -> pl.DataFrame:
    """Construye un DataFrame con la forma exacta del contrato."""
    columnas = list(CASE04_POSTS.column_names)
    return pl.DataFrame(
        [{columna: fila.get(columna, "") for columna in columnas} for fila in filas],
        schema={columna: pl.String for columna in columnas},
    )


EJEMPLO = marco(CASE04_POSTS_ROWS)


def vacio() -> pl.DataFrame:
    return pl.DataFrame(
        schema={columna: pl.String for columna in CASE04_POSTS.column_names}
    )


# ---------------------------------------------------------------------------
# Validación de la forma
# ---------------------------------------------------------------------------


def test_validate_acepta_el_contrato():
    assert metrics.validate(EJEMPLO) is EJEMPLO


def test_validate_rechaza_una_columna_renombrada():
    renombrado = EJEMPLO.rename({"channel": "canal"})
    with pytest.raises(metrics.MetricsError, match="no coinciden con el contrato"):
        metrics.validate(renombrado)


def test_validate_rechaza_un_orden_distinto():
    """El orden es parte del contrato: la aplicación lee por posición."""
    desordenado = EJEMPLO.select(
        ["channel", "id", "scheduled_at", "created_at", "text"]
    )
    with pytest.raises(metrics.MetricsError):
        metrics.validate(desordenado)


def test_load_lee_un_csv_exportado(tmp_path):
    from analytics.common import write_dataset

    write_dataset(tmp_path, CASE04_POSTS, CASE04_POSTS_ROWS)
    cargado = metrics.load(tmp_path / CASE04_POSTS.filename)
    assert cargado.height == len(CASE04_POSTS_ROWS)
    assert list(cargado.columns) == list(CASE04_POSTS.column_names)


# ---------------------------------------------------------------------------
# Resumen de cabecera
# ---------------------------------------------------------------------------


def test_summarise_cuenta_lo_que_se_ve_en_los_datos():
    """8 filas, 4 canales (uno vacío), 7 con fecha programada."""
    resumen = metrics.summarise(EJEMPLO)
    assert resumen.publicaciones == 8
    assert resumen.canales == 4
    assert resumen.programadas == 7
    assert resumen.primera == "2026-03-01T08:15:00"
    assert resumen.ultima == "2026-03-04T14:03:00"


def test_porcentaje_de_programadas():
    assert metrics.summarise(EJEMPLO).porcentaje_programadas == 87.5


def test_summarise_de_un_marco_vacio_no_divide_por_cero():
    resumen = metrics.summarise(vacio())
    assert resumen.publicaciones == 0
    assert resumen.porcentaje_programadas == 0.0
    assert resumen.primera == ""


# ---------------------------------------------------------------------------
# Reparto por canal
# ---------------------------------------------------------------------------


def test_posts_por_canal_ordena_por_volumen():
    resultado = metrics.posts_por_canal(EJEMPLO)
    assert resultado.get_column("channel").to_list() == [
        "twitter",
        "linkedin",
        "mastodon",
        metrics.SIN_CANAL,
    ]
    assert resultado.get_column("publicaciones").to_list() == [3, 2, 2, 1]


def test_la_cuota_suma_cien():
    cuotas = metrics.posts_por_canal(EJEMPLO).get_column("cuota_pct").to_list()
    assert sum(cuotas) == pytest.approx(100.0, abs=0.1)


def test_el_canal_vacio_se_etiqueta_en_vez_de_desaparecer():
    """Agrupar por un canal nulo escondería la fila; aquí se ve."""
    datos = marco(
        [
            {"id": "a", "channel": "", "text": "x"},
            {"id": "b", "channel": "   ", "text": "y"},
            {"id": "c", "channel": "twitter", "text": "z"},
        ]
    )
    resultado = metrics.posts_por_canal(datos)
    etiquetas = dict(
        zip(
            resultado.get_column("channel").to_list(),
            resultado.get_column("publicaciones").to_list(),
        )
    )
    assert etiquetas[metrics.SIN_CANAL] == 2
    assert etiquetas["twitter"] == 1


def test_posts_por_canal_de_un_marco_vacio_conserva_las_columnas():
    resultado = metrics.posts_por_canal(vacio())
    assert resultado.height == 0
    assert resultado.columns == ["channel", "publicaciones", "cuota_pct"]


# ---------------------------------------------------------------------------
# Serie diaria
# ---------------------------------------------------------------------------


def test_posts_por_dia_rellena_los_dias_sin_actividad():
    """El 3 de marzo no tiene publicaciones y debe aparecer con cero."""
    serie = metrics.posts_por_dia(EJEMPLO)
    dias = [str(d) for d in serie.get_column("dia").to_list()]
    assert dias == ["2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04"]
    assert serie.get_column("publicaciones").to_list() == [3, 3, 0, 2]


def test_posts_por_dia_ignora_marcas_ilegibles_sin_abortar():
    datos = marco(
        [
            {"id": "a", "created_at": "2026-03-01T10:00:00"},
            {"id": "b", "created_at": "no es una fecha"},
        ]
    )
    serie = metrics.posts_por_dia(datos)
    assert serie.height == 1
    assert serie.get_column("publicaciones").to_list() == [1]


def test_posts_por_dia_de_un_marco_vacio():
    assert metrics.posts_por_dia(vacio()).height == 0


# ---------------------------------------------------------------------------
# Longitud del texto
# ---------------------------------------------------------------------------


def test_longitud_del_texto_por_canal():
    datos = marco(
        [
            {"id": "a", "channel": "x", "text": "1234"},
            {"id": "b", "channel": "x", "text": "123456"},
            {"id": "c", "channel": "y", "text": "1"},
        ]
    )
    resultado = metrics.longitud_del_texto(datos).sort("channel")
    assert resultado.get_column("longitud_media").to_list() == [5.0, 1.0]
    assert resultado.get_column("longitud_minima").to_list() == [4, 1]
    assert resultado.get_column("longitud_maxima").to_list() == [6, 1]


def test_la_longitud_cuenta_caracteres_y_no_bytes():
    """ "ñ" y los emoji ocupan varios bytes: la cifra útil es la de caracteres."""
    datos = marco([{"id": "a", "channel": "x", "text": "añño"}])
    assert metrics.longitud_del_texto(datos).get_column("longitud_media")[0] == 4.0


# ---------------------------------------------------------------------------
# Reintentos
# ---------------------------------------------------------------------------


def test_duplicados_detecta_el_reintento_del_ejemplo():
    resultado = metrics.duplicados_de_texto(EJEMPLO)
    assert resultado.height == 1
    assert resultado.get_column("veces")[0] == 2
    assert resultado.get_column("identificadores")[0] == "post-1005, post-1006"


def test_duplicados_no_marca_un_texto_unico():
    datos = marco([{"id": "a", "text": "uno"}, {"id": "b", "text": "dos"}])
    assert metrics.duplicados_de_texto(datos).height == 0


def test_duplicados_ignora_los_textos_vacios():
    """Dos publicaciones sin cuerpo no son un reintento."""
    datos = marco([{"id": "a", "text": ""}, {"id": "b", "text": ""}])
    assert metrics.duplicados_de_texto(datos).height == 0


def test_duplicados_de_un_marco_vacio_conserva_las_columnas():
    resultado = metrics.duplicados_de_texto(vacio())
    assert resultado.height == 0
    assert resultado.columns == ["text", "veces", "identificadores"]
