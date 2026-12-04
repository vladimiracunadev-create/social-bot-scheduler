"""Pruebas del adaptador del caso 04 y de la CLI de la capa Streamlit.

Qué se garantiza aquí
---------------------
1. **El adaptador no puede escribir en el caso.** La sentencia que envía pasa
   por el guardia de solo lectura, la conexión se abre en modo ``ro`` y la
   consulta viaja por el entorno y no por ``argv``.
2. **La paginación está acotada.** Nunca se emite una lectura sin ``LIMIT``, y
   el techo de filas se respeta aunque la tabla siga creciendo.
3. **La exportación es auditable.** El manifiesto lleva la capa y la versión de
   contrato correctas, y el validador detecta una exportación manipulada.

Ninguna prueba toca Docker: el ejecutor de comandos está sustituido.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analytics.common import CommandResult, DatasetContract, fetch_dataset
from analytics.common.export import validate_layer_export
from analytics.streamlit import CONTRACT_VERSION, cli
from analytics.streamlit.contracts import CASE04_POSTS, DATASETS, datasets_for_case
from analytics.streamlit.sample_data import CASE04_POSTS_ROWS
from analytics.streamlit.sources import SOURCES, build_source
from analytics.streamlit.sources.case04 import Case04SQLiteSource

FILA = {
    "id": "post-1",
    "channel": "twitter",
    "scheduled_at": "2026-03-02 09:00:00",
    "created_at": "2026-03-01 08:15:00",
    "text": "hola",
}


class FakeRunner:
    """Ejecutor de comandos sustituido: registra los argv y devuelve filas."""

    def __init__(self, filas=None, en_marcha=True):
        self.filas = filas if filas is not None else [FILA]
        self.en_marcha = en_marcha
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str] | None] = []

    def run(self, argv, env=None):
        self.calls.append(list(argv))
        self.envs.append(env)
        if "ps" in argv:
            return CommandResult(
                0, "social-bot-dest-fastapi\n" if self.en_marcha else "", ""
            )
        salida = "".join(json.dumps(fila) + "\n" for fila in self.filas)
        return CommandResult(0, salida, "")


def fuente(filas=None, en_marcha=True) -> tuple[Case04SQLiteSource, FakeRunner]:
    runner = FakeRunner(filas, en_marcha)
    return Case04SQLiteSource(runner=runner), runner  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Contratos
# ---------------------------------------------------------------------------


def test_el_contrato_del_caso_04_declara_el_grano_y_las_columnas():
    assert CASE04_POSTS.case_id == "04"
    assert CASE04_POSTS.engine == "sqlite"
    assert CASE04_POSTS.column_names == (
        "id",
        "channel",
        "scheduled_at",
        "created_at",
        "text",
    )


def test_datasets_for_case_explica_los_casos_soportados():
    assert datasets_for_case("4") == (CASE04_POSTS,)
    with pytest.raises(KeyError, match="soportados"):
        datasets_for_case("07")


def test_el_contrato_no_declara_columnas_prohibidas():
    """La redacción valida el contrato en su construcción; esto lo fija."""
    from analytics.common import denied_columns

    for contrato in DATASETS.values():
        assert denied_columns(contrato.column_names) == []


# ---------------------------------------------------------------------------
# Adaptador
# ---------------------------------------------------------------------------


def test_build_source_devuelve_el_adaptador_del_caso():
    assert isinstance(build_source("04"), Case04SQLiteSource)
    assert set(SOURCES) == {"04", "12"}


def test_build_source_explica_un_caso_no_soportado():
    with pytest.raises(KeyError, match="soportados"):
        build_source("07")


def test_los_casos_soportados_coinciden_con_los_adaptadores():
    """Si se declara un caso sin adaptador, la CLI fallaria al exportarlo."""
    from analytics.streamlit import SUPPORTED_CASES
    from analytics.streamlit.contracts import RAW_DATASETS

    assert set(SUPPORTED_CASES) == set(SOURCES) == set(RAW_DATASETS)


def test_la_lectura_abre_sqlite_en_modo_solo_lectura():
    origen, runner = fuente()
    origen.fetch_page(CASE04_POSTS, 10, 0)
    programa = next(
        argv[-1] for argv in runner.calls if argv and argv[-1].startswith("\nimport")
    )
    assert "mode=ro" in programa
    assert "uri=True" in programa


def test_la_consulta_viaja_por_el_entorno_y_no_por_argv():
    """Un secreto en argv sería visible en la tabla de procesos del anfitrión."""
    origen, runner = fuente()
    origen.fetch_page(CASE04_POSTS, 10, 0)
    ejecucion = [argv for argv in runner.calls if "exec" in argv][0]
    assert "SELECT" not in " ".join(ejecucion)
    entorno = [env for env in runner.envs if env and "SBS_QUERY" in env][0]
    assert entorno["SBS_QUERY"].startswith("SELECT")


def test_la_consulta_siempre_lleva_limit_y_offset():
    origen, runner = fuente()
    origen.fetch_page(CASE04_POSTS, 25, 50)
    entorno = [env for env in runner.envs if env and "SBS_QUERY" in env][0]
    assert "LIMIT ? OFFSET ?" in entorno["SBS_QUERY"]
    assert entorno["SBS_LIMIT"] == "25"
    assert entorno["SBS_OFFSET"] == "50"


def test_las_marcas_temporales_se_normalizan_a_iso():
    """SQLite las guarda con espacio; Polars y la aplicación esperan ISO."""
    origen, _ = fuente()
    fila = origen.fetch_page(CASE04_POSTS, 10, 0)[0]
    assert fila["created_at"] == "2026-03-01T08:15:00"
    assert fila["scheduled_at"] == "2026-03-02T09:00:00"


def test_los_nulos_se_convierten_en_cadena_vacia():
    origen, _ = fuente([{"id": "x", "channel": None, "text": None}])
    fila = origen.fetch_page(CASE04_POSTS, 10, 0)[0]
    assert fila["channel"] == ""
    assert fila["text"] == ""


def test_una_salida_corrupta_falla_con_un_mensaje_util():
    from analytics.common import TransportError

    class Corrupto(FakeRunner):
        def run(self, argv, env=None):
            if "ps" in argv:
                return CommandResult(0, "social-bot-dest-fastapi\n", "")
            return CommandResult(0, "esto no es json\n", "")

    origen = Case04SQLiteSource(runner=Corrupto())  # type: ignore[arg-type]
    with pytest.raises(TransportError, match="no es JSON"):
        origen.fetch_page(CASE04_POSTS, 10, 0)


def test_un_contenedor_parado_se_explica_en_vez_de_fallar_en_crudo():
    from analytics.common import TransportError

    origen, _ = fuente(en_marcha=False)
    assert origen.available() is False
    with pytest.raises(TransportError, match="no está en marcha"):
        origen.fetch_page(CASE04_POSTS, 10, 0)


def test_un_dataset_desconocido_se_rechaza():
    origen, _ = fuente()
    otro = DatasetContract(
        name="inventado",
        case_id="04",
        engine="sqlite",
        grain="x",
        description="x",
        columns=CASE04_POSTS.columns,
    )
    with pytest.raises(KeyError, match="no sabe leer"):
        origen.fetch_page(otro, 10, 0)


def test_fetch_dataset_respeta_el_techo_de_filas():
    """Aunque el motor siga devolviendo páginas llenas, se para en max_rows."""
    origen, _ = fuente([FILA] * 5)
    filas = fetch_dataset(origen, CASE04_POSTS, max_rows=7, page_size=5)
    assert len(filas) == 7


def test_fetch_dataset_recorta_las_filas_a_la_forma_del_contrato():
    origen, _ = fuente([{**FILA, "api_key_hash": "no-deberia-salir"}])
    filas = fetch_dataset(origen, CASE04_POSTS, max_rows=10, page_size=10)
    assert set(filas[0]) == set(CASE04_POSTS.column_names)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_datasets_describe_el_contrato(capsys):
    assert cli.main(["datasets"]) == 0
    salida = capsys.readouterr().out
    assert "case04_posts" in salida
    assert "una publicación recibida por el receptor FastAPI" in salida


def test_cli_export_con_datos_sinteticos(tmp_path, capsys):
    assert (
        cli.main(["export", "--caso", "04", "--sample", "--salida", str(tmp_path)]) == 0
    )
    assert (tmp_path / "case04_posts.csv").is_file()
    manifiesto = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifiesto["layer"] == "streamlit"
    assert manifiesto["contract_version"] == CONTRACT_VERSION
    assert manifiesto["total_rows"] == len(CASE04_POSTS_ROWS)
    assert "sintéticos" in manifiesto["sources"]["04"]


def test_cli_export_rechaza_un_caso_sin_adaptador(capsys):
    assert cli.main(["export", "--caso", "07", "--sample"]) == 2
    assert "no tiene adaptador" in capsys.readouterr().err


def test_cli_validate_acepta_una_exportacion_integra(tmp_path, capsys):
    cli.main(["export", "--sample", "--salida", str(tmp_path)])
    assert cli.main(["validate", str(tmp_path)]) == 0
    assert "coherente" in capsys.readouterr().out


def test_cli_validate_detecta_un_csv_manipulado(tmp_path, capsys):
    cli.main(["export", "--sample", "--salida", str(tmp_path)])
    csv = tmp_path / "case04_posts.csv"
    csv.write_text(
        csv.read_text(encoding="utf-8-sig") + "post-9999,x,,,manipulado\r\n",
        encoding="utf-8-sig",
    )
    assert cli.main(["validate", str(tmp_path)]) == 1
    error = capsys.readouterr().err
    assert "checksum distinto" in error


def test_cli_validate_detecta_una_exportacion_de_otra_capa(tmp_path, capsys):
    cli.main(["export", "--sample", "--salida", str(tmp_path)])
    manifiesto = tmp_path / "manifest.json"
    datos = json.loads(manifiesto.read_text(encoding="utf-8"))
    datos["layer"] = "powerbi"
    manifiesto.write_text(json.dumps(datos), encoding="utf-8")
    assert cli.main(["validate", str(tmp_path)]) == 1
    assert "capa" in capsys.readouterr().err


def test_validate_layer_export_detecta_una_version_vieja(tmp_path):
    cli.main(["export", "--sample", "--salida", str(tmp_path)])
    problemas = validate_layer_export(Path(tmp_path), DATASETS, "streamlit", "0.9.0")
    assert any("versión de contrato distinta" in p for p in problemas)


def test_validate_layer_export_avisa_si_falta_el_manifiesto(tmp_path):
    problemas = validate_layer_export(
        Path(tmp_path), DATASETS, "streamlit", CONTRACT_VERSION
    )
    assert problemas and "falta manifest.json" in problemas[0]
