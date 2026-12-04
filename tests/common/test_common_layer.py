"""Pruebas de la capa común de las integraciones analíticas.

Qué garantizan
--------------
1. **La fachada no se queda corta.** Toda pieza que una capa nueva necesita
   (contratos, redacción, transporte, escritura, adaptadores) se puede importar
   desde ``analytics.common``. Si alguien añade una capa y tiene que importar de
   ``analytics.powerbi`` directamente, es que falta algo aquí.
2. **La fachada no duplica.** Lo que se reexporta es **el mismo objeto** que en
   su módulo canónico, no una copia: un arreglo en la redacción llega a todas
   las capas a la vez.
3. **La identidad de los casos no se desincroniza.** Se lee de los
   ``app.manifest.yml``, así que coincide con el repositorio por construcción.
"""

from __future__ import annotations

import pytest

from analytics import common
from analytics.powerbi import contracts as pb_contracts
from analytics.powerbi import redaction as pb_redaction
from analytics.powerbi import transport as pb_transport
from analytics.powerbi import writer as pb_writer
from analytics.powerbi.sources import base as pb_base

# ---------------------------------------------------------------------------
# La fachada reexporta, no duplica
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nombre", "canonico"),
    [
        ("Column", pb_contracts.Column),
        ("DatasetContract", pb_contracts.DatasetContract),
        ("CONTRACT_TYPES", pb_contracts.POWER_BI_TYPES),
        ("scrub_row", pb_redaction.scrub_row),
        ("is_denied", pb_redaction.is_denied),
        ("assert_contract_is_safe", pb_redaction.assert_contract_is_safe),
        ("assert_read_only", pb_transport.assert_read_only),
        ("DockerExecTransport", pb_transport.DockerExecTransport),
        ("require_container", pb_transport.require_container),
        ("write_dataset", pb_writer.write_dataset),
        ("write_manifest", pb_writer.write_manifest),
        ("validate_export", pb_writer.validate_export),
        ("CaseSource", pb_base.CaseSource),
        ("fetch_dataset", pb_base.fetch_dataset),
        ("to_iso", pb_base.to_iso),
        ("coerce_int", pb_base.coerce_int),
    ],
)
def test_la_fachada_expone_el_objeto_canonico(nombre, canonico):
    """Es el mismo objeto: no hay una segunda implementación que mantener."""
    assert getattr(common, nombre) is canonico


def test_todo_lo_declarado_en_all_se_puede_importar():
    faltantes = [nombre for nombre in common.__all__ if not hasattr(common, nombre)]
    assert faltantes == []


def test_las_reglas_de_redaccion_siguen_vigentes_desde_la_fachada():
    """Una capa nueva hereda la protección sin tener que acordarse de ella."""
    assert common.is_denied("api_key_hash") is True
    assert common.is_denied("auth_token") is True
    assert common.is_denied("date_key") is False
    assert common.scrub_row({"channel": "x", "password": "s3cr3t"}) == {"channel": "x"}


def test_el_guardia_de_solo_lectura_sigue_vigente_desde_la_fachada():
    assert common.assert_read_only("SELECT 1") == "SELECT 1"
    with pytest.raises(common.ReadOnlyViolation):
        common.assert_read_only("DELETE FROM social_posts")
    with pytest.raises(common.ReadOnlyViolation):
        common.assert_read_only("SELECT 1; DROP TABLE t")


# ---------------------------------------------------------------------------
# Identidad de los casos
# ---------------------------------------------------------------------------


def test_se_cargan_los_veinte_casos():
    assert len(common.CASES) == 20
    assert "01" in common.CASES
    assert "20" in common.CASES


def test_la_identidad_coincide_con_el_manifiesto():
    caso = common.case_info("04")
    assert caso.folder == "04-node-to-fastapi"
    assert caso.engine == "sqlite"
    assert caso.port == 8084
    assert caso.implemented is True


def test_el_caso_planificado_no_figura_como_implementado():
    """El 19 está en `planned`: ninguna capa debe construir sobre él."""
    assert common.case_info("19").implemented is False


def test_el_numero_de_caso_se_normaliza_a_dos_digitos():
    assert common.case_info("4").case_id == "04"
    assert common.case_info(4).case_id == "04"


def test_un_caso_inexistente_explica_los_disponibles():
    with pytest.raises(KeyError, match="disponibles"):
        common.case_info("99")


def test_cases_for_engine_encuentra_los_casos_por_motor():
    postgres = [c.case_id for c in common.cases_for_engine("postgresql")]
    assert postgres == ["03", "10", "14"]
    assert [c.case_id for c in common.cases_for_engine("mysql")] == ["01"]
    assert [c.case_id for c in common.cases_for_engine("mariadb")] == ["02"]


def test_cases_for_engine_excluye_los_planificados_por_defecto():
    """XTDB solo existe en el caso 19, que está planificado."""
    assert common.cases_for_engine("xtdb") == ()
    assert [
        c.case_id for c in common.cases_for_engine("xtdb", implemented_only=False)
    ] == ["19"]


def test_los_casos_de_power_bi_siguen_siendo_los_mismos():
    """Guardia de regresión: 09, 13 y 16 son los casos ya resueltos."""
    assert pb_contracts.SUPPORTED_CASES == ("09", "13", "16")
    for case_id in pb_contracts.SUPPORTED_CASES:
        assert common.case_info(case_id).implemented


def test_la_vista_de_casos_es_de_solo_lectura():
    with pytest.raises(TypeError):
        common.CASES["04"] = None  # type: ignore[index]
