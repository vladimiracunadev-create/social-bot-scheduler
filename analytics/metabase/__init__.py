"""Capa de BI de autoservicio con Metabase.

Qué problema resuelve, y por qué no es "otro dashboard"
-------------------------------------------------------
Las tres capas anteriores exportan o transforman: alguien escribe el contrato,
alguien decide el indicador y lo que llega al final es una respuesta cerrada.
Metabase resuelve lo contrario: **la pregunta que nadie previó**.

Quien no programa abre el navegador, elige una tabla y construye una pregunta
sobre el motor **vivo**, sin pasar por una exportación ni esperar a que alguien
le escriba una consulta. Eso es lo que ninguna de las otras capas da:

* Power BI necesita un ``.pbix`` y un paso de exportación previo.
* Streamlit muestra los indicadores que **ya** están programados.
* dbt no dibuja nada: certifica.

Casos soportados, y por qué
---------------------------
======  ==========  ============================================================
Caso    Motor       Qué aporta Metabase aquí
======  ==========  ============================================================
01      MySQL 8     El caso de referencia: esquema relacional estable, conector
                    nativo y datos que crecen. La BI de autoservicio en su
                    terreno natural.
02      MariaDB     El experimento: Metabase **no tiene** conector de MariaDB,
                    usa el de MySQL. Esta integración existe para comprobar si
                    eso basta y para documentar dónde divergen los dos motores.
======  ==========  ============================================================

Los dos comparten **un solo contenedor** de Metabase: una herramienta puede
servir a varios casos sin replicar su infraestructura. El caso 10 (PostgreSQL)
es el siguiente candidato natural —cerraría el circuito con dbt, que certifica
y publica los marts sobre los que Metabase preguntaría—, pero todavía no tiene
conexión aquí: ``SUPPORTED_CASES`` dice exactamente qué está conectado.

Lo que esta capa **no** hace
----------------------------
No escribe en ningún caso. La conexión que configura usa un usuario de base de
datos con ``SELECT`` y nada más, creado por
:mod:`analytics.metabase.readonly`, y Metabase se levanta sólo cuando alguien
lo pide: no está en el perfil ``full`` ni en el compose principal.
"""

from __future__ import annotations

from dataclasses import dataclass

# Versión del conjunto de consultas y conexiones que esta capa aprovisiona.
# Cambia cuando cambia una consulta guardada, para poder detectar un Metabase
# aprovisionado con una versión vieja.
PROVISION_VERSION = "1.0.0"

# Puerto del anfitrión donde escucha Metabase (ver docs/PORTS.md).
HOST_PORT = 3001

# Nombre del contenedor en el overlay.
CONTAINER = "social-bot-metabase"


@dataclass(frozen=True)
class MetabaseTarget:
    """Un caso que esta capa sabe conectar a Metabase.

    Reúne lo que hace falta para dar de alta la conexión **y** para crear el
    usuario de solo lectura: el motor, el contenedor de la base, el nombre con
    el que Metabase la mostrará y el cliente de línea de órdenes que vive
    dentro de ese contenedor.
    """

    case_id: str
    engine: str
    display_name: str
    db_container: str
    db_name: str
    db_host: str
    db_port: int
    admin_user: str
    admin_password_env: str
    admin_password_default: str
    client: str
    jdbc_options: str = ""

    @property
    def readonly_user(self) -> str:
        """Usuario de solo lectura que esta capa crea para el caso."""
        return f"metabase_ro_{self.case_id}"


# El `db_host` es el nombre del servicio en la red de Docker, que es como
# Metabase lo alcanza: ninguna de estas bases publica puerto en el anfitrión y
# esta capa no lo cambia.
TARGETS: dict[str, MetabaseTarget] = {
    "01": MetabaseTarget(
        case_id="01",
        engine="mysql",
        display_name="Caso 01 — Python → PHP (MySQL)",
        db_container="social-bot-db-mysql",
        db_name="social_bot",
        db_host="db-mysql",
        db_port=3306,
        admin_user="root",
        admin_password_env="CASE01_DB_PASSWORD",
        admin_password_default="change-me-case01-local",
        client="mysql",
        # MySQL 8 autentica con `caching_sha2_password`. Sobre una conexion sin
        # TLS, el cliente necesita la clave publica RSA del servidor para
        # cifrar la contrasena, y sin esta opcion el driver se niega con
        # "RSA public key is not available client side".
        #
        # La alternativa habitual es degradar el usuario a
        # `mysql_native_password`, un hash mas debil y retirado en MySQL 8.4.
        # Se prefiere conservar el plugin fuerte: `allowPublicKeyRetrieval`
        # solo es un riesgo frente a un intermediario activo, y este trafico no
        # sale de la red bridge de Docker (la base no publica puerto).
        jdbc_options="allowPublicKeyRetrieval=true&useSSL=false",
    ),
    "02": MetabaseTarget(
        case_id="02",
        engine="mysql",  # Metabase no tiene conector de MariaDB: usa el de MySQL.
        display_name="Caso 02 — Python → Go (MariaDB)",
        db_container="social-bot-db-mariadb",
        db_name="social_bot",
        db_host="db-mariadb",
        db_port=3306,
        admin_user="root",
        admin_password_env="CASE02_DB_PASSWORD",
        admin_password_default="change-me-case02-local",
        client="mariadb",
        # MariaDB 10.11 autentica con `mysql_native_password`, asi que NO
        # necesita la opcion anterior. Es la primera divergencia practica entre
        # los dos motores que esta capa documenta.
        jdbc_options="useSSL=false",
    ),
}

SUPPORTED_CASES: tuple[str, ...] = tuple(sorted(TARGETS))


def target_for(case_id: str) -> MetabaseTarget:
    """Devuelve la definición de ``case_id`` o explica cuáles hay."""
    clave = str(case_id).zfill(2)
    try:
        return TARGETS[clave]
    except KeyError as exc:
        raise KeyError(
            f"el caso {case_id!r} no está conectado a Metabase; "
            f"soportados: {', '.join(SUPPORTED_CASES)}"
        ) from exc


__all__ = [
    "CONTAINER",
    "HOST_PORT",
    "PROVISION_VERSION",
    "SUPPORTED_CASES",
    "TARGETS",
    "MetabaseTarget",
    "target_for",
]
