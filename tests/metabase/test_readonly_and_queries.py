"""Pruebas del usuario de solo lectura y de las consultas versionadas.

Por qué estas pruebas y no otras
--------------------------------
Esta capa hace dos cosas que, si salen mal, salen mal en silencio:

1. **Concede privilegios en la base de un caso.** Si un día alguien añade un
   `GRANT ALL` por comodidad, nada se rompe —Metabase seguiría funcionando—
   pero la BI pasaría a ser una consola con permisos de escritura sobre el
   caso. Aquí se fija que las sentencias concedan `SELECT` y nada más.
2. **Publica consultas que se ejecutan contra el motor vivo.** Una consulta
   que escriba no daría error al guardarla: daría error al ejecutarla, en
   producción. Aquí se comprueba antes.

Ninguna prueba toca Docker ni ningún motor: se inspeccionan las sentencias que
el módulo construye.
"""

from __future__ import annotations

import pytest

from analytics.common import ReadOnlyViolation, assert_read_only
from analytics.metabase import SUPPORTED_CASES, TARGETS, target_for
from analytics.metabase.queries import QUESTIONS, QUESTIONS_BY_SLUG, question
from analytics.metabase.readonly import (
    PASSWORD_ALPHABET,
    PASSWORD_LENGTH,
    ReadOnlySetupError,
    generate_password,
    grant_statements,
    password_env,
    redact_grant,
    resolve_password,
    revoke_statements,
)

# Privilegios que esta capa no debe conceder jamás.
PRIVILEGIOS_PROHIBIDOS = (
    "ALL",
    "ALTER",
    "CREATE",
    "DELETE",
    "DROP",
    "FILE",
    "GRANT OPTION",
    "INSERT",
    "PROCESS",
    "SUPER",
    "UPDATE",
)


# ---------------------------------------------------------------------------
# Los casos conectados
# ---------------------------------------------------------------------------


def test_los_casos_soportados_son_el_01_y_el_02():
    assert SUPPORTED_CASES == ("01", "02")


def test_el_caso_02_usa_el_conector_de_mysql_a_proposito():
    """Metabase no tiene conector de MariaDB: usa el de MySQL.

    Esta prueba documenta la decisión. Si algún día Metabase publica un
    conector propio de MariaDB, fallará y obligará a revisarlo.
    """
    assert target_for("02").engine == "mysql"
    assert target_for("02").client == "mariadb"


def test_cada_caso_tiene_su_propio_usuario_de_solo_lectura():
    usuarios = {t.readonly_user for t in TARGETS.values()}
    assert usuarios == {"metabase_ro_01", "metabase_ro_02"}


def test_ninguna_base_de_caso_se_alcanza_por_el_anfitrion():
    """Metabase habla por la red de Docker; esta capa no publica puertos de BD."""
    for objetivo in TARGETS.values():
        assert objetivo.db_host in {"db-mysql", "db-mariadb"}
        assert not objetivo.db_host.startswith("127.")
        assert objetivo.db_host != "localhost"


def test_un_caso_no_conectado_explica_cuales_hay():
    with pytest.raises(KeyError, match="soportados"):
        target_for("07")


def test_el_numero_de_caso_se_normaliza():
    assert target_for("1").case_id == "01"


# ---------------------------------------------------------------------------
# Las sentencias de concesión
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case_id", SUPPORTED_CASES)
def test_la_concesion_es_solo_select(case_id):
    sentencias = grant_statements(target_for(case_id), "ClaveDePrueba123")
    grants = [s for s in sentencias if s.startswith("GRANT")]
    assert len(grants) == 1
    assert grants[0].startswith("GRANT SELECT ON ")


@pytest.mark.parametrize("case_id", SUPPORTED_CASES)
def test_la_concesion_no_incluye_ningun_privilegio_de_escritura(case_id):
    """Se inspeccionan SOLO las sentencias GRANT.

    `CREATE USER` y `ALTER USER` son administración de la cuenta, no
    privilegios sobre los datos: dan de alta al usuario y fijan su clave. Lo
    que decide qué puede hacer con la base es el GRANT, y es ahí donde no
    puede aparecer ningún privilegio de escritura.
    """
    sentencias = grant_statements(target_for(case_id), "ClaveDePrueba123")
    concesiones = " ".join(s for s in sentencias if s.startswith("GRANT")).upper()
    assert concesiones, "no hay ninguna sentencia GRANT"
    for privilegio in PRIVILEGIOS_PROHIBIDOS:
        assert privilegio not in concesiones, privilegio


@pytest.mark.parametrize("case_id", SUPPORTED_CASES)
def test_la_concesion_se_limita_a_la_base_del_caso(case_id):
    """Nada de `*.*`: el usuario sólo ve la base de su caso."""
    objetivo = target_for(case_id)
    grants = [
        s
        for s in grant_statements(objetivo, "ClaveDePrueba123")
        if s.startswith("GRANT")
    ]
    assert f"`{objetivo.db_name}`.*" in grants[0]
    assert "*.*" not in grants[0]


def test_la_concesion_es_idempotente():
    """`IF NOT EXISTS` + `ALTER`: ejecutarlo dos veces no falla ni duplica."""
    sentencias = grant_statements(target_for("01"), "ClaveDePrueba123")
    assert any("CREATE USER IF NOT EXISTS" in s for s in sentencias)
    assert any(s.startswith("ALTER USER") for s in sentencias)


def test_la_retirada_borra_el_usuario_y_nada_mas():
    sentencias = revoke_statements(target_for("01"))
    assert sentencias[0] == "DROP USER IF EXISTS 'metabase_ro_01'@'%'"
    assert not any("DATABASE" in s.upper() for s in sentencias)
    assert not any("TABLE" in s.upper() for s in sentencias)


# ---------------------------------------------------------------------------
# Inyección
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "clave",
    [
        "con'comilla",
        'con"comilla',
        "con;puntoycoma",
        "con\\barra",
        "con`tilde",
        "",
    ],
)
def test_una_clave_que_romperia_la_sentencia_se_rechaza(clave):
    with pytest.raises(ReadOnlySetupError):
        grant_statements(target_for("01"), clave)


def test_un_identificador_con_caracteres_raros_se_rechaza():
    from dataclasses import replace

    peligroso = replace(target_for("01"), db_name="social_bot`; DROP DATABASE x; --")
    with pytest.raises(ReadOnlySetupError, match="inválido"):
        grant_statements(peligroso, "ClaveDePrueba123")


# ---------------------------------------------------------------------------
# Contraseñas
# ---------------------------------------------------------------------------


def test_la_clave_generada_tiene_longitud_y_alfabeto_seguros():
    clave = generate_password()
    assert len(clave) == PASSWORD_LENGTH
    assert all(c in PASSWORD_ALPHABET for c in clave)


def test_dos_claves_generadas_no_coinciden():
    assert generate_password() != generate_password()


def test_la_clave_explicita_tiene_prioridad(monkeypatch):
    monkeypatch.setenv(password_env("01"), "DelEntorno")
    assert resolve_password("01", "Explicita") == "Explicita"


def test_la_clave_del_entorno_permite_reaprovisionar(monkeypatch):
    monkeypatch.setenv(password_env("01"), "DelEntorno")
    assert resolve_password("01") == "DelEntorno"


def test_sin_clave_ni_entorno_se_genera_una(monkeypatch):
    monkeypatch.delenv(password_env("01"), raising=False)
    assert len(resolve_password("01")) == PASSWORD_LENGTH


def test_el_nombre_de_la_variable_de_entorno_lleva_el_caso():
    assert password_env("1") == "METABASE_RO_PASSWORD_01"
    assert password_env("02") == "METABASE_RO_PASSWORD_02"


# ---------------------------------------------------------------------------
# Las consultas publicadas
# ---------------------------------------------------------------------------


def test_hay_cinco_preguntas_y_sus_slugs_son_unicos():
    assert len(QUESTIONS) == 5
    assert len(QUESTIONS_BY_SLUG) == len(QUESTIONS)


@pytest.mark.parametrize("pregunta", QUESTIONS, ids=lambda q: q.slug)
def test_cada_pregunta_es_de_solo_lectura(pregunta):
    assert_read_only(pregunta.sql)


@pytest.mark.parametrize("pregunta", QUESTIONS, ids=lambda q: q.slug)
def test_cada_pregunta_lee_la_tabla_del_caso(pregunta):
    assert "social_posts" in pregunta.sql


@pytest.mark.parametrize("pregunta", QUESTIONS, ids=lambda q: q.slug)
def test_cada_pregunta_explica_para_que_sirve(pregunta):
    """Una pregunta sin descripción es una pregunta que nadie sabrá leer."""
    assert len(pregunta.description) > 40
    assert pregunta.name


def test_una_pregunta_que_escribiera_no_se_podria_declarar():
    """El guardia corre en __post_init__: el módulo no llegaría a importarse."""
    from analytics.metabase.queries import SavedQuestion

    with pytest.raises(ReadOnlyViolation):
        SavedQuestion(
            slug="mala",
            name="Mala",
            description="x" * 50,
            sql="DELETE FROM social_posts",
        )


def test_question_explica_los_slugs_disponibles():
    with pytest.raises(KeyError, match="disponibles"):
        question("no-existe")


def test_los_indicadores_normalizan_el_canal():
    """Sin normalizar, 'Twitter' y 'twitter ' serían dos canales distintos."""
    for slug in ("volumen-por-canal", "salud-de-la-integracion"):
        sql = question(slug).sql.upper()
        assert "LOWER(" in sql or "TRIM(" in sql
        assert "(SIN CANAL)" in sql


# ---------------------------------------------------------------------------
# Redacción de las concesiones
# ---------------------------------------------------------------------------


def test_mariadb_filtra_el_hash_y_se_redacta():
    """MariaDB incluye el hash de la clave en SHOW GRANTS; MySQL 8 no.

    El hash no es la contraseña, pero con `mysql_native_password` sirve para
    autenticarse sin conocer el original. Nunca debe salir por una consola ni
    quedar en una captura de pantalla.
    """
    linea = (
        "GRANT USAGE ON *.* TO `metabase_ro_02`@`%` "
        "IDENTIFIED BY PASSWORD '*C28C982CDD24038FFE6BC4AA67EDF859D89A80C6'"
    )
    redactada = redact_grant(linea)
    assert "C28C982CDD24038FFE6BC4AA67EDF859D89A80C6" not in redactada
    assert "<redactado>" in redactada
    # Lo que importa del GRANT —a quién y sobre qué— se conserva.
    assert "metabase_ro_02" in redactada


def test_una_concesion_sin_credenciales_no_se_toca():
    linea = "GRANT SELECT ON `social_bot`.* TO `metabase_ro_01`@`%`"
    assert redact_grant(linea) == linea


@pytest.mark.parametrize(
    "linea",
    [
        "GRANT USAGE ON *.* TO `x`@`%` IDENTIFIED WITH mysql_native_password",
        "GRANT USAGE ON *.* TO `x`@`%` IDENTIFIED VIA ed25519 USING 'abc'",
        'GRANT USAGE ON *.* TO `x`@`%` IDENTIFIED BY "literal"',
    ],
)
def test_se_redactan_las_variantes_de_identified(linea):
    assert "<redactado>" in redact_grant(linea)
