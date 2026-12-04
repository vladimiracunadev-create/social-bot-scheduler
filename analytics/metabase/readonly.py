"""Creación y retirada del usuario de solo lectura que usa Metabase.

Por qué hace falta
------------------
Metabase guarda las credenciales de la conexión y permite escribir SQL
arbitrario desde el navegador. Darle las credenciales de administrador del
motor convertiría la BI en una consola con permisos totales sobre el caso. La
única configuración defendible es un usuario que **sólo** pueda leer.

Qué crea exactamente
--------------------
Para el caso 01 (MySQL) y el 02 (MariaDB)::

    CREATE USER 'metabase_ro_01'@'%' IDENTIFIED BY '<clave>';
    GRANT SELECT ON `social_bot`.* TO 'metabase_ro_01'@'%';

``SELECT`` y nada más: ni ``INSERT``, ni ``UPDATE``, ni ``DELETE``, ni
``CREATE``, ni ``DROP``, ni ``FILE``, ni ``PROCESS``. Si alguien escribe un
``DROP TABLE`` en el editor de Metabase, **el motor lo rechaza**; no hay que
confiar en que la herramienta se porte bien.

Qué NO cambia del caso
----------------------
Ni el esquema, ni los datos, ni el usuario con el que el receptor escribe, ni
los puertos, ni la red. Un usuario adicional con menos privilegios que los que
ya existen no altera el comportamiento del caso, y se retira con un
``DROP USER``, que esta misma herramienta ofrece.

Por qué no se usa el guardia de solo lectura
--------------------------------------------
``assert_read_only`` de :mod:`analytics.common` existe para impedir que una
*lectura* analítica escriba. Aquí la operación **es** una escritura
administrativa deliberada y acotada, así que pasa por otra puerta: una lista
blanca de sentencias construidas por este módulo, nunca texto que venga de
fuera.
"""

from __future__ import annotations

import os
import re
import secrets
import string
from dataclasses import dataclass

from analytics.common import CommandRunner, DockerExecTransport, TransportError
from analytics.metabase import MetabaseTarget, target_for

# Longitud de la contraseña generada. 32 caracteres de un alfabeto de 62 dan
# ~190 bits, muy por encima de lo que cualquier ataque en red podría probar.
PASSWORD_LENGTH = 32

# Alfabeto sin comillas ni barras: la contraseña viaja dentro de una sentencia
# SQL entre comillas simples, y un carácter de escape la rompería.
PASSWORD_ALPHABET = string.ascii_letters + string.digits

# Variable de entorno donde se busca (y donde se publica) la contraseña del
# usuario de solo lectura de cada caso.
PASSWORD_ENV_TEMPLATE = "METABASE_RO_PASSWORD_{case_id}"


class ReadOnlySetupError(RuntimeError):
    """No se pudo crear o retirar el usuario de solo lectura."""


def generate_password() -> str:
    """Genera una contraseña aleatoria apta para ir dentro de una sentencia SQL."""
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(PASSWORD_LENGTH))


def password_env(case_id: str) -> str:
    """Nombre de la variable de entorno con la contraseña de solo lectura."""
    return PASSWORD_ENV_TEMPLATE.format(case_id=str(case_id).zfill(2))


def resolve_password(case_id: str, explicit: str | None = None) -> str:
    """Contraseña a usar: la explícita, la del entorno, o una nueva.

    Que se pueda fijar por entorno es lo que permite reaprovisionar Metabase
    sin tener que volver a crear el usuario: la misma clave sirve en las dos
    operaciones.
    """
    if explicit:
        return explicit
    desde_entorno = os.environ.get(password_env(case_id))
    return desde_entorno or generate_password()


# MariaDB incluye el hash de la contraseña en la salida de `SHOW GRANTS`
# (`... IDENTIFIED BY PASSWORD '*C28C...'`). MySQL 8 no lo hace. El hash no es
# la contraseña, pero es material de credenciales: con `mysql_native_password`
# sirve para autenticarse sin conocer el original. Las reglas de redacción del
# repositorio prohíben que algo así salga por ninguna superficie, así que se
# sustituye antes de imprimirlo o de guardarlo en una captura.
_GRANT_SECRET_RE = re.compile(
    r"(IDENTIFIED\s+(?:BY|WITH|VIA)\s+(?:PASSWORD\s+)?)('[^']*'|\"[^\"]*\"|\S+)",
    re.IGNORECASE,
)


def redact_grant(linea: str) -> str:
    """Sustituye el material de credenciales de una línea de ``SHOW GRANTS``."""
    return _GRANT_SECRET_RE.sub(r"\1<redactado>", linea)


def _validate_identifier(valor: str, que: str) -> str:
    """Rechaza cualquier identificador que no sea sencillo y seguro.

    Los nombres de usuario y de base no se pueden parametrizar en SQL: entran
    por interpolación. Esta comprobación es lo que impide que un nombre
    construido con un carácter raro se convierta en una inyección.
    """
    if not valor or not all(c.isalnum() or c == "_" for c in valor):
        raise ReadOnlySetupError(
            f"{que} inválido: {valor!r}. Sólo se admiten letras, dígitos y '_'."
        )
    return valor


def _validate_password(valor: str) -> str:
    """La contraseña entra entre comillas simples: no puede contenerlas."""
    if not valor:
        raise ReadOnlySetupError("la contraseña no puede estar vacía")
    if any(c in valor for c in "'\"\\`;"):
        raise ReadOnlySetupError(
            "la contraseña no puede contener comillas, barras ni punto y coma"
        )
    return valor


def grant_statements(target: MetabaseTarget, password: str) -> list[str]:
    """Sentencias que crean el usuario de solo lectura, en orden.

    Se devuelven como lista para poder **probarlas sin tocar ningún motor**:
    una prueba comprueba que aquí sólo hay `SELECT` y ningún privilegio de
    escritura.
    """
    usuario = _validate_identifier(target.readonly_user, "usuario")
    base = _validate_identifier(target.db_name, "nombre de base")
    clave = _validate_password(password)
    return [
        f"CREATE USER IF NOT EXISTS '{usuario}'@'%' IDENTIFIED BY '{clave}'",
        f"ALTER USER '{usuario}'@'%' IDENTIFIED BY '{clave}'",
        f"GRANT SELECT ON `{base}`.* TO '{usuario}'@'%'",
        "FLUSH PRIVILEGES",
    ]


def revoke_statements(target: MetabaseTarget) -> list[str]:
    """Sentencias que retiran el usuario de solo lectura."""
    usuario = _validate_identifier(target.readonly_user, "usuario")
    return [
        f"DROP USER IF EXISTS '{usuario}'@'%'",
        "FLUSH PRIVILEGES",
    ]


@dataclass
class ReadOnlyProvisioner:
    """Ejecuta las sentencias dentro del contenedor de la base del caso."""

    target: MetabaseTarget
    runner: CommandRunner | None = None

    def __post_init__(self) -> None:
        self.transport = DockerExecTransport(
            container=self.target.db_container, runner=self.runner or CommandRunner()
        )

    def available(self) -> bool:
        return self.transport.available()

    def admin_password(self) -> str:
        """Contraseña de administrador del motor, tal como la fija el compose."""
        return os.environ.get(
            self.target.admin_password_env, self.target.admin_password_default
        )

    def _run(self, sentencias: list[str]) -> None:
        """Lanza cada sentencia con el cliente que vive en el contenedor.

        La contraseña de administrador viaja por ``docker exec -e`` (sin valor
        en ``argv``), igual que en el resto del repositorio: así no aparece en
        la tabla de procesos del anfitrión.
        """
        for sentencia in sentencias:
            self.transport.exec(
                [
                    self.target.client,
                    "--user",
                    self.target.admin_user,
                    "--protocol",
                    "TCP",
                    "--host",
                    "127.0.0.1",
                    "--batch",
                    "--silent",
                    "--execute",
                    sentencia,
                ],
                env={"MYSQL_PWD": self.admin_password()},
            )

    def grant(self, password: str) -> str:
        """Crea (o actualiza) el usuario de solo lectura y devuelve su clave."""
        try:
            self._run(grant_statements(self.target, password))
        except TransportError as exc:
            raise ReadOnlySetupError(
                f"no se pudo crear el usuario de solo lectura del caso "
                f"{self.target.case_id}: {exc}"
            ) from exc
        return password

    def revoke(self) -> None:
        """Retira el usuario de solo lectura."""
        try:
            self._run(revoke_statements(self.target))
        except TransportError as exc:
            raise ReadOnlySetupError(
                f"no se pudo retirar el usuario de solo lectura del caso "
                f"{self.target.case_id}: {exc}"
            ) from exc

    def verify(self) -> list[str]:
        """Comprueba que el usuario existe y que sólo tiene ``SELECT``.

        Devuelve las concesiones que reporta el motor —**con el material de
        credenciales redactado**— para poder enseñarlas: una promesa de "solo
        lectura" vale lo que vale su prueba.
        """
        usuario = _validate_identifier(self.target.readonly_user, "usuario")
        salida = self.transport.exec(
            [
                self.target.client,
                "--user",
                self.target.admin_user,
                "--protocol",
                "TCP",
                "--host",
                "127.0.0.1",
                "--batch",
                "--silent",
                "--execute",
                f"SHOW GRANTS FOR '{usuario}'@'%'",
            ],
            env={"MYSQL_PWD": self.admin_password()},
        )
        return [
            redact_grant(linea.strip())
            for linea in salida.splitlines()
            if linea.strip()
        ]


def provision(case_id: str, password: str | None = None) -> tuple[str, list[str]]:
    """Crea el usuario de solo lectura del caso y devuelve clave y concesiones."""
    target = target_for(case_id)
    provisionador = ReadOnlyProvisioner(target)
    clave = provisionador.grant(resolve_password(case_id, password))
    return clave, provisionador.verify()
