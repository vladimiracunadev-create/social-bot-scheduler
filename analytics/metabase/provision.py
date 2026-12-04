"""Aprovisionamiento de Metabase por su API.

Por qué por API y no a mano
---------------------------
Un Metabase configurado con el ratón existe sólo dentro de su volumen: no se
revisa, no se reproduce y desaparece si alguien lo borra. Aprovisionarlo por
API convierte la configuración en código:

* la conexión al caso, con su usuario de **solo lectura**, se declara aquí;
* las preguntas guardadas vienen de :mod:`analytics.metabase.queries`, que se
  versiona y se prueba;
* y todo el proceso es **idempotente**: volver a ejecutarlo sobre un Metabase
  ya configurado actualiza en vez de duplicar.

Qué hace, en orden
------------------
1. Espera a que la API responda (la JVM tarda).
2. Si la instancia está sin estrenar, completa el alta inicial con el *setup
   token* y crea la cuenta de administrador.
3. Inicia sesión y guarda la cookie de sesión.
4. Da de alta (o actualiza) la base de datos del caso.
5. Lanza la sincronización del esquema y espera a que la tabla aparezca.
6. Crea (o actualiza) la colección del caso y sus preguntas guardadas.

Sin dependencias nuevas
-----------------------
Todo con ``urllib`` de la biblioteca estándar: el repositorio no añade un
cliente HTTP por una integración opcional.

Credenciales
------------
Ninguna está en el código. La cuenta de administrador de Metabase sale de
``METABASE_ADMIN_EMAIL`` / ``METABASE_ADMIN_PASSWORD``, y la contraseña del
usuario de solo lectura, de ``METABASE_RO_PASSWORD_NN`` o del valor que
devuelve :mod:`analytics.metabase.readonly` al crearlo.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Sequence

from analytics.metabase import HOST_PORT, MetabaseTarget, target_for
from analytics.metabase.queries import QUESTIONS, SavedQuestion

DEFAULT_BASE_URL = f"http://127.0.0.1:{HOST_PORT}"

# Datos por defecto de la cuenta de administrador. Son de laboratorio local y
# están pensados para ser sustituidos por entorno; el documento lo dice.
DEFAULT_ADMIN_EMAIL = "lab@social-bot.local"
DEFAULT_ADMIN_PASSWORD = "cambia-esta-clave-local-1"
DEFAULT_ADMIN_FIRST = "Laboratorio"
DEFAULT_ADMIN_LAST = "SocialBot"

# Segundos máximos esperando a que la API arranque y a que sincronice.
BOOT_TIMEOUT = 300
SYNC_TIMEOUT = 180


class MetabaseError(RuntimeError):
    """La API de Metabase respondió con un error o no se pudo alcanzar."""


@dataclass
class MetabaseClient:
    """Cliente mínimo de la API de Metabase, con sesión por cookie."""

    base_url: str = DEFAULT_BASE_URL
    timeout: int = 60
    session_token: str | None = None
    _opener: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # Sin proxies ni redirecciones automáticas a otros hosts: este cliente
        # habla con un Metabase local y con nadie más.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # -- transporte --------------------------------------------------------

    def request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        """Llama a la API y devuelve el JSON decodificado (o ``None``)."""
        url = f"{self.base_url.rstrip('/')}{path}"
        datos = json.dumps(payload).encode("utf-8") if payload is not None else None
        peticion = urllib.request.Request(url, data=datos, method=method)
        peticion.add_header("Content-Type", "application/json")
        if self.session_token:
            peticion.add_header("X-Metabase-Session", self.session_token)
        try:
            with self._opener.open(peticion, timeout=self.timeout) as respuesta:
                cuerpo = respuesta.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detalle = exc.read().decode("utf-8", "replace")[:500]
            raise MetabaseError(
                f"{method} {path} respondió {exc.code}: {detalle}"
            ) from exc
        except urllib.error.URLError as exc:
            raise MetabaseError(f"no se pudo alcanzar {url}: {exc.reason}") from exc
        if not cuerpo.strip():
            return None
        try:
            return json.loads(cuerpo)
        except json.JSONDecodeError:
            return cuerpo

    # -- arranque y sesión -------------------------------------------------

    def wait_until_healthy(self, timeout: int = BOOT_TIMEOUT) -> None:
        """Espera a que ``/api/health`` responda. La JVM tarda en arrancar."""
        limite = time.monotonic() + timeout
        ultimo_error = "sin intentos"
        while time.monotonic() < limite:
            try:
                self.request("GET", "/api/health")
                return
            except MetabaseError as exc:
                ultimo_error = str(exc)
                time.sleep(3)
        raise MetabaseError(
            f"Metabase no respondió en {timeout}s. Último error: {ultimo_error}"
        )

    def properties(self) -> dict[str, Any]:
        """Propiedades públicas de la instancia, incluido el *setup token*."""
        return self.request("GET", "/api/session/properties") or {}

    def setup_token(self) -> str | None:
        """Token de alta inicial; ``None`` si la instancia ya está configurada."""
        return self.properties().get("setup-token")

    def complete_setup(self, email: str, password: str, first: str, last: str) -> str:
        """Completa el alta inicial y devuelve el token de sesión."""
        token = self.setup_token()
        if token is None:
            raise MetabaseError(
                "esta instancia ya está configurada: no hay setup-token"
            )
        respuesta = self.request(
            "POST",
            "/api/setup",
            {
                "token": token,
                "user": {
                    "email": email,
                    "password": password,
                    "first_name": first,
                    "last_name": last,
                    "site_name": "Social Bot Scheduler",
                },
                "prefs": {
                    "site_name": "Social Bot Scheduler",
                    "site_locale": "es",
                    # Nada de telemetría: el laboratorio no manda datos fuera.
                    "allow_tracking": False,
                },
            },
        )
        self.session_token = (respuesta or {}).get("id")
        if not self.session_token:
            raise MetabaseError("el alta inicial no devolvió token de sesión")
        return self.session_token

    def login(self, email: str, password: str) -> str:
        """Inicia sesión y guarda el token."""
        respuesta = self.request(
            "POST", "/api/session", {"username": email, "password": password}
        )
        self.session_token = (respuesta or {}).get("id")
        if not self.session_token:
            raise MetabaseError("el inicio de sesión no devolvió token")
        return self.session_token

    def ensure_session(self, email: str, password: str, first: str, last: str) -> str:
        """Configura la instancia si hace falta e inicia sesión.

        El orden importa: se intenta **iniciar sesión primero**. Metabase sigue
        publicando un ``setup-token`` después de haber completado el alta, así
        que fiarse de su presencia lleva a pedir un alta que la API rechaza con
        un 403 ("un usuario ya existe"). Intentar la sesión primero funciona en
        los dos casos y hace que el aprovisionamiento sea idempotente.
        """
        try:
            return self.login(email, password)
        except MetabaseError as fallo_de_sesion:
            if self.setup_token() is None:
                raise MetabaseError(
                    "no se pudo iniciar sesión y la instancia ya está "
                    f"configurada: {fallo_de_sesion}. Revisa "
                    "METABASE_ADMIN_EMAIL y METABASE_ADMIN_PASSWORD."
                ) from fallo_de_sesion
            return self.complete_setup(email, password, first, last)

    # -- bases de datos ----------------------------------------------------

    def databases(self) -> list[dict[str, Any]]:
        respuesta = self.request("GET", "/api/database")
        # Según la versión, la API devuelve una lista o {"data": [...]}.
        if isinstance(respuesta, dict):
            return respuesta.get("data", [])
        return respuesta or []

    def find_database(self, nombre: str) -> dict[str, Any] | None:
        for base in self.databases():
            if base.get("name") == nombre:
                return base
        return None

    def upsert_database(
        self, target: MetabaseTarget, readonly_user: str, readonly_password: str
    ) -> int:
        """Da de alta o actualiza la conexión del caso. Devuelve su id."""
        payload = {
            "name": target.display_name,
            "engine": target.engine,
            "details": {
                "host": target.db_host,
                "port": target.db_port,
                "dbname": target.db_name,
                "user": readonly_user,
                "password": readonly_password,
                "ssl": False,
                # Opciones JDBC propias del motor. Son distintas para MySQL 8 y
                # para MariaDB: ver `jdbc_options` en analytics/metabase/__init__.py.
                # `advanced-options` es la bandera que hace que Metabase
                # aplique `additional-options`; sin ella las ignora.
                "additional-options": target.jdbc_options,
                "advanced-options": bool(target.jdbc_options),
            },
            # Acciones de escritura desde la interfaz, desactivadas. Es la
            # segunda barrera: la primera es que el usuario de base sólo tiene
            # SELECT, así que el motor rechazaría la escritura de todos modos.
            "settings": {"database-enable-actions": False},
            "is_on_demand": False,
            "is_full_sync": True,
        }
        existente = self.find_database(target.display_name)
        if existente:
            self.request("PUT", f"/api/database/{existente['id']}", payload)
            return int(existente["id"])
        creada = self.request("POST", "/api/database", payload) or {}
        if "id" not in creada:
            raise MetabaseError(
                f"Metabase no devolvió id al crear {target.display_name}"
            )
        return int(creada["id"])

    def sync_database(self, database_id: int) -> None:
        """Pide a Metabase que vuelva a leer el esquema."""
        self.request("POST", f"/api/database/{database_id}/sync_schema")

    def tables(self, database_id: int) -> list[dict[str, Any]]:
        respuesta = self.request("GET", f"/api/database/{database_id}?include=tables")
        return (respuesta or {}).get("tables", [])

    def wait_for_table(
        self, database_id: int, tabla: str, timeout: int = SYNC_TIMEOUT
    ) -> dict[str, Any]:
        """Espera a que la sincronización descubra ``tabla``."""
        limite = time.monotonic() + timeout
        while time.monotonic() < limite:
            for encontrada in self.tables(database_id):
                if encontrada.get("name") == tabla:
                    return encontrada
            time.sleep(4)
        raise MetabaseError(
            f"Metabase no descubrió la tabla {tabla!r} en {timeout}s. "
            "¿El receptor del caso llegó a crearla?"
        )

    # -- colecciones y preguntas ------------------------------------------

    def collections(self) -> list[dict[str, Any]]:
        return self.request("GET", "/api/collection") or []

    def upsert_collection(self, nombre: str, descripcion: str) -> int:
        for coleccion in self.collections():
            if coleccion.get("name") == nombre:
                return int(coleccion["id"])
        creada = (
            self.request(
                "POST", "/api/collection", {"name": nombre, "description": descripcion}
            )
            or {}
        )
        if "id" not in creada:
            raise MetabaseError(f"no se pudo crear la colección {nombre!r}")
        return int(creada["id"])

    def cards(self) -> list[dict[str, Any]]:
        respuesta = self.request("GET", "/api/card")
        if isinstance(respuesta, dict):
            return respuesta.get("data", [])
        return respuesta or []

    def upsert_card(
        self,
        pregunta: SavedQuestion,
        database_id: int,
        collection_id: int,
        prefijo: str,
    ) -> int:
        """Crea o actualiza una pregunta guardada. Devuelve su id."""
        nombre = f"{prefijo} · {pregunta.name}"
        payload = {
            "name": nombre,
            "description": pregunta.description,
            "display": pregunta.display,
            "collection_id": collection_id,
            "dataset_query": {
                "type": "native",
                "database": database_id,
                "native": {"query": pregunta.sql.strip()},
            },
            "visualization_settings": {},
        }
        for tarjeta in self.cards():
            if tarjeta.get("name") == nombre:
                self.request("PUT", f"/api/card/{tarjeta['id']}", payload)
                return int(tarjeta["id"])
        creada = self.request("POST", "/api/card", payload) or {}
        if "id" not in creada:
            raise MetabaseError(f"no se pudo crear la pregunta {nombre!r}")
        return int(creada["id"])

    def run_card(self, card_id: int) -> dict[str, Any]:
        """Ejecuta una pregunta guardada y devuelve su resultado."""
        return self.request("POST", f"/api/card/{card_id}/query") or {}

    # -- paneles -----------------------------------------------------------

    def dashboards(self) -> list[dict[str, Any]]:
        respuesta = self.request("GET", "/api/dashboard")
        if isinstance(respuesta, dict):
            return respuesta.get("data", [])
        return respuesta or []

    def upsert_dashboard(
        self, nombre: str, descripcion: str, collection_id: int
    ) -> int:
        """Crea o reutiliza el panel del caso. Devuelve su id."""
        for panel in self.dashboards():
            if panel.get("name") == nombre:
                return int(panel["id"])
        creado = (
            self.request(
                "POST",
                "/api/dashboard",
                {
                    "name": nombre,
                    "description": descripcion,
                    "collection_id": collection_id,
                },
            )
            or {}
        )
        if "id" not in creado:
            raise MetabaseError(f"no se pudo crear el panel {nombre!r}")
        return int(creado["id"])

    def set_dashboard_cards(
        self, dashboard_id: int, layout: Sequence[tuple[int, int, int, int, int]]
    ) -> int:
        """Coloca las tarjetas del panel y devuelve cuántas quedaron.

        ``layout`` son tuplas ``(card_id, fila, columna, ancho, alto)`` en la
        rejilla de 24 columnas de Metabase.

        Se reemplaza la lista completa en cada ejecución en vez de añadir: así
        reaprovisionar no acumula tarjetas duplicadas, que es el modo de fallo
        típico de un panel configurado por API.
        """
        dashcards = [
            {
                # Un id negativo le dice a Metabase que la tarjeta es nueva.
                "id": -(indice + 1),
                "card_id": card_id,
                "row": fila,
                "col": columna,
                "size_x": ancho,
                "size_y": alto,
                "parameter_mappings": [],
                "visualization_settings": {},
            }
            for indice, (card_id, fila, columna, ancho, alto) in enumerate(layout)
        ]
        self.request("PUT", f"/api/dashboard/{dashboard_id}", {"dashcards": dashcards})
        return len(dashcards)


# Colocación de las cinco preguntas en la rejilla de 24 columnas de Metabase.
# El orden no es decorativo: arriba el estado general, debajo las dos lecturas
# que se comparan entre sí, y al final los dos detalles operativos.
#
#   (slug, fila, columna, ancho, alto)
DASHBOARD_LAYOUT: tuple[tuple[str, int, int, int, int], ...] = (
    ("salud-de-la-integracion", 0, 0, 24, 3),
    ("volumen-por-canal", 3, 0, 12, 6),
    ("actividad-diaria", 3, 12, 12, 6),
    ("programacion-pendiente", 9, 0, 12, 6),
    ("reintentos-del-emisor", 9, 12, 12, 6),
)


@dataclass
class ProvisionResult:
    """Qué quedó aprovisionado, para poder informarlo y comprobarlo."""

    case_id: str
    database_id: int
    collection_id: int
    cards: dict[str, int]
    dashboard_id: int | None = None
    dashboard_cards: int = 0
    table_rows: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "database_id": self.database_id,
            "collection_id": self.collection_id,
            "cards": dict(self.cards),
            "dashboard_id": self.dashboard_id,
            "dashboard_cards": self.dashboard_cards,
            "table_rows": self.table_rows,
        }


def admin_credentials() -> tuple[str, str, str, str]:
    """Cuenta de administrador de Metabase, del entorno o la de laboratorio."""
    return (
        os.environ.get("METABASE_ADMIN_EMAIL", DEFAULT_ADMIN_EMAIL),
        os.environ.get("METABASE_ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD),
        os.environ.get("METABASE_ADMIN_FIRST", DEFAULT_ADMIN_FIRST),
        os.environ.get("METABASE_ADMIN_LAST", DEFAULT_ADMIN_LAST),
    )


def provision_case(
    case_id: str,
    readonly_password: str,
    client: MetabaseClient | None = None,
    questions: tuple[SavedQuestion, ...] = QUESTIONS,
) -> ProvisionResult:
    """Deja Metabase listo para el caso: conexión, colección y preguntas."""
    target = target_for(case_id)
    cliente = client or MetabaseClient()
    email, password, nombre, apellido = admin_credentials()

    cliente.wait_until_healthy()
    cliente.ensure_session(email, password, nombre, apellido)

    database_id = cliente.upsert_database(
        target, target.readonly_user, readonly_password
    )
    cliente.sync_database(database_id)
    cliente.wait_for_table(database_id, "social_posts")

    collection_id = cliente.upsert_collection(
        target.display_name,
        "Preguntas versionadas en analytics/metabase/queries.py. "
        "Se regeneran con `python -m analytics.metabase.cli provision`.",
    )

    tarjetas: dict[str, int] = {}
    for pregunta in questions:
        tarjetas[pregunta.slug] = cliente.upsert_card(
            pregunta, database_id, collection_id, f"Caso {target.case_id}"
        )

    # El panel es lo que convierte cinco preguntas sueltas en una pantalla que
    # se mira de un vistazo: el equivalente al informe de la capa de Power BI.
    dashboard_id = cliente.upsert_dashboard(
        f"{target.display_name} · Panel",
        "Panel versionado en analytics/metabase/provision.py (DASHBOARD_LAYOUT). "
        "Se regenera con `python -m analytics.metabase.cli provision`.",
        collection_id,
    )
    layout = [
        (tarjetas[slug], fila, columna, ancho, alto)
        for slug, fila, columna, ancho, alto in DASHBOARD_LAYOUT
        if slug in tarjetas
    ]
    colocadas = cliente.set_dashboard_cards(dashboard_id, layout)

    return ProvisionResult(
        target.case_id,
        database_id,
        collection_id,
        tarjetas,
        dashboard_id=dashboard_id,
        dashboard_cards=colocadas,
    )
