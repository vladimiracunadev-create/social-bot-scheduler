"""Pruebas del aprovisionamiento de Metabase por API.

Qué se garantiza aquí
---------------------
1. **Idempotencia.** Volver a ejecutar el aprovisionamiento sobre una instancia
   ya configurada actualiza en vez de duplicar, y no intenta un alta inicial
   que la API rechazaría.
2. **Credenciales correctas.** La conexión que se da de alta usa el usuario de
   **solo lectura**, nunca el administrador del motor.
3. **Opciones por motor.** MySQL 8 recibe `allowPublicKeyRetrieval`; MariaDB
   no lo necesita, y esa diferencia queda fijada.
4. **Errores legibles.** Un fallo de la API se convierte en un mensaje que
   dice qué pasó, no en una traza de `urllib`.

Ninguna prueba abre un socket: el cliente está sustituido por un doble que
registra las llamadas y devuelve respuestas preparadas.
"""

from __future__ import annotations

import pytest

from analytics.metabase import target_for
from analytics.metabase.provision import (
    DASHBOARD_LAYOUT,
    MetabaseClient,
    MetabaseError,
    ProvisionResult,
    admin_credentials,
    provision_case,
)
from analytics.metabase.queries import QUESTIONS


class FakeClient(MetabaseClient):
    """Cliente de Metabase sustituido: no abre ninguna conexión."""

    def __init__(
        self,
        *,
        ya_configurado: bool = True,
        login_falla: bool = False,
        base_existente: dict | None = None,
        coleccion_existente: dict | None = None,
        tarjetas: list[dict] | None = None,
        panel_existente: dict | None = None,
    ) -> None:
        super().__init__()
        self.ya_configurado = ya_configurado
        self.login_falla = login_falla
        self.base_existente = base_existente
        self.coleccion_existente = coleccion_existente
        self.tarjetas_existentes = tarjetas or []
        self.panel_existente = panel_existente
        self.llamadas: list[tuple[str, str, dict | None]] = []
        self.sincronizadas: list[int] = []

    # -- sesión ------------------------------------------------------------

    def wait_until_healthy(self, timeout: int = 0) -> None:  # type: ignore[override]
        self.llamadas.append(("GET", "/api/health", None))

    def setup_token(self):  # type: ignore[override]
        return None if self.ya_configurado else "token-de-alta"

    def login(self, email, password):  # type: ignore[override]
        self.llamadas.append(("POST", "/api/session", {"username": email}))
        if self.login_falla:
            raise MetabaseError("credenciales incorrectas")
        self.session_token = "sesion-iniciada"
        return self.session_token

    def complete_setup(self, email, password, first, last):  # type: ignore[override]
        self.llamadas.append(("POST", "/api/setup", {"email": email}))
        self.session_token = "sesion-de-alta"
        return self.session_token

    # -- bases -------------------------------------------------------------

    def databases(self):  # type: ignore[override]
        return [self.base_existente] if self.base_existente else []

    def request(self, method, path, payload=None):  # type: ignore[override]
        self.llamadas.append((method, path, payload))
        if method == "POST" and path == "/api/database":
            return {"id": 42}
        if method == "POST" and path == "/api/collection":
            return {"id": 7}
        if method == "POST" and path == "/api/dashboard":
            return {"id": 77}
        if method == "POST" and path == "/api/card":
            return {"id": 100 + len([c for c in self.llamadas if c[1] == "/api/card"])}
        return {}

    def sync_database(self, database_id):  # type: ignore[override]
        self.sincronizadas.append(database_id)

    def wait_for_table(self, database_id, tabla, timeout=0):  # type: ignore[override]
        return {"name": tabla, "id": 1}

    def collections(self):  # type: ignore[override]
        return [self.coleccion_existente] if self.coleccion_existente else []

    def cards(self):  # type: ignore[override]
        return list(self.tarjetas_existentes)

    def dashboards(self):  # type: ignore[override]
        return [self.panel_existente] if self.panel_existente else []

    # -- utilidades de inspección -----------------------------------------

    def payload_de(self, method: str, path: str) -> dict | None:
        for m, p, carga in self.llamadas:
            if m == method and p == path:
                return carga
        return None

    def paths(self) -> list[str]:
        return [p for _, p, _ in self.llamadas]


# ---------------------------------------------------------------------------
# Sesión
# ---------------------------------------------------------------------------


def test_en_una_instancia_configurada_se_inicia_sesion_sin_pedir_alta():
    cliente = FakeClient(ya_configurado=True)
    provision_case("01", "ClaveRO", client=cliente)
    assert "/api/session" in cliente.paths()
    assert "/api/setup" not in cliente.paths()


def test_en_una_instancia_nueva_se_completa_el_alta():
    """El login falla porque aún no hay usuario; entonces sí se hace el alta."""
    cliente = FakeClient(ya_configurado=False, login_falla=True)
    provision_case("01", "ClaveRO", client=cliente)
    assert "/api/setup" in cliente.paths()


def test_si_falla_la_sesion_y_no_hay_alta_pendiente_el_error_lo_explica():
    cliente = FakeClient(ya_configurado=True, login_falla=True)
    with pytest.raises(MetabaseError, match="METABASE_ADMIN_EMAIL"):
        provision_case("01", "ClaveRO", client=cliente)


def test_las_credenciales_de_administrador_salen_del_entorno(monkeypatch):
    monkeypatch.setenv("METABASE_ADMIN_EMAIL", "yo@example.test")
    monkeypatch.setenv("METABASE_ADMIN_PASSWORD", "OtraClave")
    email, password, _, _ = admin_credentials()
    assert email == "yo@example.test"
    assert password == "OtraClave"


# ---------------------------------------------------------------------------
# La conexión
# ---------------------------------------------------------------------------


def test_la_conexion_usa_el_usuario_de_solo_lectura():
    cliente = FakeClient()
    provision_case("01", "ClaveRO", client=cliente)
    detalles = cliente.payload_de("POST", "/api/database")["details"]
    assert detalles["user"] == "metabase_ro_01"
    assert detalles["password"] == "ClaveRO"
    # Nunca el administrador del motor.
    assert detalles["user"] != target_for("01").admin_user


def test_la_conexion_apunta_al_host_de_la_red_de_docker():
    cliente = FakeClient()
    provision_case("01", "ClaveRO", client=cliente)
    detalles = cliente.payload_de("POST", "/api/database")["details"]
    assert detalles["host"] == "db-mysql"
    assert detalles["port"] == 3306
    assert detalles["dbname"] == "social_bot"


def test_mysql_recibe_la_opcion_de_clave_publica_y_mariadb_no():
    """MySQL 8 usa caching_sha2_password; MariaDB 10.11, mysql_native_password."""
    mysql = FakeClient()
    provision_case("01", "ClaveRO", client=mysql)
    assert (
        "allowPublicKeyRetrieval=true"
        in mysql.payload_de("POST", "/api/database")["details"]["additional-options"]
    )

    mariadb = FakeClient()
    provision_case("02", "ClaveRO", client=mariadb)
    opciones = mariadb.payload_de("POST", "/api/database")["details"][
        "additional-options"
    ]
    assert "allowPublicKeyRetrieval" not in opciones


def test_las_acciones_de_escritura_quedan_desactivadas():
    cliente = FakeClient()
    provision_case("01", "ClaveRO", client=cliente)
    payload = cliente.payload_de("POST", "/api/database")
    assert payload["settings"]["database-enable-actions"] is False


def test_una_base_ya_existente_se_actualiza_en_vez_de_duplicarse():
    existente = {"id": 9, "name": target_for("01").display_name}
    cliente = FakeClient(base_existente=existente)
    resultado = provision_case("01", "ClaveRO", client=cliente)
    assert resultado.database_id == 9
    assert ("PUT", "/api/database/9", cliente.payload_de("PUT", "/api/database/9")) in [
        (m, p, c) for m, p, c in cliente.llamadas
    ]
    assert "/api/database" not in [p for m, p, _ in cliente.llamadas if m == "POST"]


def test_siempre_se_pide_una_sincronizacion_del_esquema():
    cliente = FakeClient()
    resultado = provision_case("01", "ClaveRO", client=cliente)
    assert cliente.sincronizadas == [resultado.database_id]


# ---------------------------------------------------------------------------
# Colección y preguntas
# ---------------------------------------------------------------------------


def test_se_publican_todas_las_preguntas_versionadas():
    cliente = FakeClient()
    resultado = provision_case("01", "ClaveRO", client=cliente)
    assert set(resultado.cards) == {q.slug for q in QUESTIONS}


def test_cada_pregunta_se_publica_como_consulta_nativa_contra_su_base():
    cliente = FakeClient()
    provision_case("01", "ClaveRO", client=cliente)
    cargas = [c for m, p, c in cliente.llamadas if m == "POST" and p == "/api/card"]
    assert len(cargas) == len(QUESTIONS)
    for carga in cargas:
        assert carga["dataset_query"]["type"] == "native"
        assert carga["dataset_query"]["database"] == 42
        assert carga["collection_id"] == 7
        assert "social_posts" in carga["dataset_query"]["native"]["query"]


def test_el_nombre_de_la_pregunta_lleva_el_caso():
    """Dos casos comparten instancia: sin el prefijo se confundirían."""
    cliente = FakeClient()
    provision_case("02", "ClaveRO", client=cliente)
    cargas = [c for m, p, c in cliente.llamadas if m == "POST" and p == "/api/card"]
    assert all(carga["name"].startswith("Caso 02 · ") for carga in cargas)


def test_una_pregunta_ya_existente_se_actualiza_en_vez_de_duplicarse():
    nombre = f"Caso 01 · {QUESTIONS[0].name}"
    cliente = FakeClient(tarjetas=[{"id": 55, "name": nombre}])
    resultado = provision_case("01", "ClaveRO", client=cliente)
    assert resultado.cards[QUESTIONS[0].slug] == 55
    assert "/api/card/55" in cliente.paths()


def test_una_coleccion_ya_existente_se_reutiliza():
    existente = {"id": 3, "name": target_for("01").display_name}
    cliente = FakeClient(coleccion_existente=existente)
    resultado = provision_case("01", "ClaveRO", client=cliente)
    assert resultado.collection_id == 3


def test_el_resultado_es_serializable():
    import json

    resultado = ProvisionResult("01", 1, 2, {"a": 3})
    assert json.loads(json.dumps(resultado.as_dict()))["case_id"] == "01"


# ---------------------------------------------------------------------------
# El panel
# ---------------------------------------------------------------------------


def test_se_crea_un_panel_con_las_cinco_tarjetas():
    """El panel es el equivalente al informe de la capa de Power BI."""
    cliente = FakeClient()
    resultado = provision_case("01", "ClaveRO", client=cliente)
    assert resultado.dashboard_id == 77
    assert resultado.dashboard_cards == len(DASHBOARD_LAYOUT)


def test_el_panel_vive_en_la_coleccion_del_caso():
    cliente = FakeClient()
    provision_case("01", "ClaveRO", client=cliente)
    carga = cliente.payload_de("POST", "/api/dashboard")
    assert carga["collection_id"] == 7
    assert carga["name"].endswith("· Panel")


def test_las_tarjetas_del_panel_no_se_solapan():
    """Dos tarjetas en la misma celda harian ilegible el panel."""
    ocupadas = set()
    for _, fila, columna, ancho, alto in DASHBOARD_LAYOUT:
        for f in range(fila, fila + alto):
            for c in range(columna, columna + ancho):
                assert (f, c) not in ocupadas, f"celda repetida en {(f, c)}"
                ocupadas.add((f, c))


def test_las_tarjetas_caben_en_la_rejilla_de_24_columnas():
    for _, _, columna, ancho, _ in DASHBOARD_LAYOUT:
        assert 0 <= columna < 24
        assert columna + ancho <= 24, "Metabase usa una rejilla de 24 columnas"


def test_el_panel_coloca_todas_las_preguntas_publicadas():
    publicadas = {q.slug for q in QUESTIONS}
    colocadas = {slug for slug, *_ in DASHBOARD_LAYOUT}
    assert colocadas == publicadas


def test_reaprovisionar_no_duplica_las_tarjetas_del_panel():
    """Se reemplaza la lista entera: anadir acumularia duplicados."""
    cliente = FakeClient(panel_existente={"id": 90, "name": "x"})
    cliente.panel_existente["name"] = f"{target_for('01').display_name} · Panel"
    resultado = provision_case("01", "ClaveRO", client=cliente)
    assert resultado.dashboard_id == 90
    puestas = cliente.payload_de("PUT", "/api/dashboard/90")
    assert len(puestas["dashcards"]) == len(DASHBOARD_LAYOUT)
    assert "/api/dashboard" not in [p for m, p, _ in cliente.llamadas if m == "POST"]


def test_las_tarjetas_nuevas_llevan_id_negativo():
    """Es como la API de Metabase distingue una tarjeta nueva de una existente."""
    cliente = FakeClient()
    provision_case("01", "ClaveRO", client=cliente)
    puestas = cliente.payload_de("PUT", "/api/dashboard/77")["dashcards"]
    assert all(tarjeta["id"] < 0 for tarjeta in puestas)
    assert all(tarjeta["card_id"] > 0 for tarjeta in puestas)
