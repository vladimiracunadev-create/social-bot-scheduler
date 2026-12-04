#!/usr/bin/env python3
"""Guardia de recursos Docker del laboratorio.

Por qué existe este módulo
--------------------------
El laboratorio levanta decenas de contenedores y bases de datos, así que la
tentación de "limpiar Docker" con un martillo es alta. El martillo clásico es
``docker system prune -a --volumes``: borra **todo** lo que no esté en uso en
*toda* la máquina, incluidas imágenes, volúmenes y cachés de **otros
proyectos** del mismo computador. En un portátil de desarrollo eso no es una
limpieza, es una pérdida de datos ajenos a este repositorio.

Este módulo sustituye ese martillo por un bisturí con tres propiedades:

1. **Ámbito del proyecto.** Todo recurso que se enumera o se elimina se filtra
   por la etiqueta ``com.docker.compose.project`` que Compose pone en los
   contenedores, volúmenes, redes e imágenes que él mismo crea. Nada que no
   lleve esa etiqueta con el valor de *este* proyecto puede ser tocado.
2. **No destructivo por defecto.** ``clean`` detiene y elimina contenedores y
   redes del proyecto, y **conserva los volúmenes y las imágenes**. Los datos
   de las bases de datos sobreviven a una limpieza ordinaria.
3. **Autorización explícita para lo irreversible.** Borrar volúmenes (datos) o
   imágenes exige pasar ``authorized=True`` desde la API o la bandera
   ``--si-quiero-borrar-datos`` desde la CLI. Sin ella, la operación se niega
   y explica qué habría borrado.

Además hay una red de seguridad: :func:`assert_scoped` inspecciona el ``argv``
de cada comando antes de ejecutarlo y se niega a lanzar cualquier ``prune``
global o cualquier borrado sin filtro, incluso si alguien lo introduce por
error en el futuro.

Uso como CLI
------------
``python scripts/docker_guard.py estado``
    Qué hay levantado de este proyecto y qué recursos tiene reservados.
``python scripts/docker_guard.py consumo``
    Informe de disco y memoria del proyecto (tabla y, con ``--json``, datos).
``python scripts/docker_guard.py detener [servicio ...]``
    Detiene los servicios indicados (o todos los del proyecto) sin borrar nada.
``python scripts/docker_guard.py limpiar``
    Limpieza segura: contenedores y redes del proyecto; conserva datos.
``python scripts/docker_guard.py borrar-volumenes --si-quiero-borrar-datos``
``python scripts/docker_guard.py borrar-imagenes --si-quiero-borrar-datos``
    Operaciones irreversibles, solo con autorización explícita.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

# Etiqueta que Docker Compose escribe en todo lo que crea. Es el único criterio
# de pertenencia que usamos: un recurso sin esta etiqueta no es nuestro.
PROJECT_LABEL = "com.docker.compose.project"

# Etiqueta con el nombre del servicio dentro del proyecto.
SERVICE_LABEL = "com.docker.compose.service"

# Segundos máximos para un comando de Docker antes de abortarlo.
DEFAULT_TIMEOUT = 300

REPO_ROOT = Path(__file__).resolve().parents[1]


class DockerUnavailable(RuntimeError):
    """El binario de Docker no está instalado o el demonio no responde."""


class AuthorizationRequired(PermissionError):
    """Se intentó una operación irreversible sin autorización explícita."""


class UnscopedCommand(ValueError):
    """Se intentó lanzar un comando de Docker sin ámbito de proyecto."""


# ---------------------------------------------------------------------------
# Red de seguridad: ningún comando global destructivo sale de aquí
# ---------------------------------------------------------------------------

# Subcomandos de poda. Se permiten solo si llevan un filtro de etiqueta que los
# ate a este proyecto; en la práctica este módulo no los usa en absoluto y
# prefiere enumerar y borrar por nombre, que es auditable.
_PRUNE_SUBCOMMANDS = {"prune"}

# Banderas que convierten un borrado en algo de alcance global.
_GLOBAL_FLAGS = {"-a", "--all", "--volumes"}


def assert_scoped(argv: Sequence[str], project: str) -> None:
    """Rechaza un ``argv`` de Docker que pueda afectar a recursos ajenos.

    Reglas, en orden:

    * ``docker system prune`` nunca se permite, con o sin banderas: su ámbito
      es el demonio completo.
    * Cualquier otro ``prune`` (``image``, ``volume``, ``network``,
      ``builder``) solo se permite si lleva un ``--filter label=...`` que ate
      la operación a este proyecto.
    * ``-a``/``--all``/``--volumes`` en un ``prune`` sin filtro de proyecto se
      rechaza siempre.
    * Un ``rm`` debe nombrar al menos un objetivo: ``docker rm`` a secas, o con
      la lista vacía que deja un ``$(docker ps -aq)`` sin resultados, es un
      comando sin ámbito.
    """
    tokens = [token for token in argv if token]
    if not tokens:
        raise UnscopedCommand("comando vacío")

    # Normalizamos: el primer token es el binario ("docker" o una ruta).
    words = [token for token in tokens[1:] if not token.startswith("-")]
    flags = {token for token in tokens[1:] if token.startswith("-")}

    if not words:
        raise UnscopedCommand(f"comando de docker sin subcomando: {' '.join(tokens)}")

    head = words[0]
    sub = words[1] if len(words) > 1 else ""

    if head == "system" and sub in _PRUNE_SUBCOMMANDS:
        raise UnscopedCommand(
            "'docker system prune' afecta a todo el demonio, incluidos otros "
            "proyectos de esta máquina. Este laboratorio nunca lo ejecuta: usa "
            "'limpiar' (seguro) o 'borrar-imagenes' (solo imágenes de este "
            "proyecto, con autorización explícita)."
        )

    if sub in _PRUNE_SUBCOMMANDS or head in _PRUNE_SUBCOMMANDS:
        label_filter = f"label={PROJECT_LABEL}={project}"
        if not any(
            label_filter == token or token.endswith(label_filter) for token in tokens
        ):
            raise UnscopedCommand(
                f"'{' '.join(tokens[1:])}' es una poda sin filtro de proyecto; "
                f"añade --filter {label_filter} o enumera los recursos por nombre."
            )
        if flags & _GLOBAL_FLAGS:
            raise UnscopedCommand(
                f"'{' '.join(tokens[1:])}' combina una poda con "
                f"{sorted(flags & _GLOBAL_FLAGS)}, que ignora el filtro de proyecto."
            )

    # Un borrado debe nombrar sus objetivos. `docker rm $(docker ps -aq)` con la
    # subconsulta vacía llega aquí como `docker rm --force` y debe rechazarse:
    # según la versión de Docker eso falla, pero no queremos depender de eso.
    verb = next((word for word in words if word in {"rm", "rmi"}), "")
    if verb:
        position = tokens.index(verb)
        targets = [
            token for token in tokens[position + 1 :] if not token.startswith("-")
        ]
        if not targets:
            raise UnscopedCommand(
                f"'{' '.join(tokens[1:])}' no nombra ningún objetivo; un borrado "
                "sin objetivos explícitos no tiene ámbito."
            )


# ---------------------------------------------------------------------------
# Ejecución de comandos
# ---------------------------------------------------------------------------


@dataclass
class CommandResult:
    """Resultado de un comando externo."""

    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def lines(self) -> list[str]:
        return [line for line in self.stdout.splitlines() if line.strip()]


@dataclass
class DockerCLI:
    """Envoltorio fino y sustituible en pruebas sobre el binario ``docker``.

    Las pruebas inyectan una subclase que no toca el sistema; el código de
    producción nunca llama a :mod:`subprocess` directamente.
    """

    binary: str = "docker"
    timeout: int = DEFAULT_TIMEOUT
    dry_run: bool = False
    echo: bool = False

    def installed(self) -> bool:
        return shutil.which(self.binary) is not None

    def run(self, args: Sequence[str], project: str) -> CommandResult:
        argv = [self.binary, *args]
        assert_scoped(argv, project)
        if self.echo or self.dry_run:
            print(f"  $ {' '.join(argv)}")
        if self.dry_run:
            return CommandResult(0, "", "")
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except FileNotFoundError as exc:  # pragma: no cover - entorno sin docker
            raise DockerUnavailable(
                f"no se encontró el binario {self.binary!r}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise DockerUnavailable(
                f"el comando excedió {self.timeout}s: {' '.join(argv[:4])}"
            ) from exc
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)


# ---------------------------------------------------------------------------
# Modelo de los recursos del proyecto
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Container:
    """Un contenedor perteneciente al proyecto."""

    name: str
    service: str
    state: str
    status: str

    @property
    def running(self) -> bool:
        return self.state == "running"


@dataclass(frozen=True)
class Image:
    """Una imagen construida por este proyecto (no una imagen base descargada)."""

    identifier: str
    repository: str
    tag: str
    size_bytes: int


@dataclass
class Usage:
    """Consumo de recursos del proyecto, medido con la CLI de Docker."""

    project: str
    containers_total: int = 0
    containers_running: int = 0
    memory_bytes: int = 0
    volumes: dict[str, int] = field(default_factory=dict)
    anonymous: dict[str, int] = field(default_factory=dict)
    images: dict[str, int] = field(default_factory=dict)
    networks: list[str] = field(default_factory=list)

    @property
    def volume_bytes(self) -> int:
        return sum(self.volumes.values()) + sum(self.anonymous.values())

    @property
    def image_bytes(self) -> int:
        return sum(self.images.values())

    @property
    def disk_bytes(self) -> int:
        return self.volume_bytes + self.image_bytes

    def as_dict(self) -> dict[str, object]:
        return {
            "project": self.project,
            "containers": {
                "total": self.containers_total,
                "running": self.containers_running,
            },
            "memory_bytes": self.memory_bytes,
            "memory_human": human_bytes(self.memory_bytes),
            "volumes": {
                "count": len(self.volumes),
                "bytes": sum(self.volumes.values()),
                "human": human_bytes(sum(self.volumes.values())),
                "detail": {
                    name: human_bytes(size) for name, size in self.volumes.items()
                },
            },
            "anonymous_volumes": {
                "count": len(self.anonymous),
                "bytes": sum(self.anonymous.values()),
                "human": human_bytes(sum(self.anonymous.values())),
                "note": (
                    "Volúmenes anónimos de servicios con estado que no declaran "
                    "un volumen nombrado: se pierden al recrear el contenedor."
                ),
            },
            "images": {
                "count": len(self.images),
                "bytes": self.image_bytes,
                "human": human_bytes(self.image_bytes),
                "detail": {
                    name: human_bytes(size) for name, size in self.images.items()
                },
            },
            "networks": list(self.networks),
            "disk_bytes": self.disk_bytes,
            "disk_human": human_bytes(self.disk_bytes),
        }


def human_bytes(value: int | float) -> str:
    """Formatea un tamaño en bytes de forma legible y estable."""
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size) < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"  # pragma: no cover - inalcanzable


_SIZE_RE = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*([a-zA-Z]*)\s*$")

_SIZE_UNITS = {
    "": 1,
    "b": 1,
    "kb": 1024,
    "k": 1024,
    "kib": 1024,
    "mb": 1024**2,
    "m": 1024**2,
    "mib": 1024**2,
    "gb": 1024**3,
    "g": 1024**3,
    "gib": 1024**3,
    "tb": 1024**4,
    "t": 1024**4,
    "tib": 1024**4,
}


def parse_size(text: str) -> int:
    """Convierte un tamaño de la CLI de Docker ("1.25GB", "512MiB") a bytes.

    Docker mezcla sufijos decimales y binarios según el subcomando y la
    configuración regional (coma o punto decimal). Un valor que no se entiende
    devuelve 0 en vez de lanzar: un informe de consumo nunca debe tumbar una
    limpieza.
    """
    if text is None:
        return 0
    match = _SIZE_RE.match(str(text).strip())
    if not match:
        return 0
    number, unit = match.groups()
    try:
        amount = float(number.replace(",", "."))
    except ValueError:  # pragma: no cover - el regex ya lo garantiza
        return 0
    return int(amount * _SIZE_UNITS.get(unit.lower(), 1))


def project_name(explicit: str | None = None, repo_root: Path | None = None) -> str:
    """Resuelve el nombre del proyecto Compose igual que lo hace Compose.

    Orden de precedencia: el valor explícito, ``COMPOSE_PROJECT_NAME`` y, si no
    hay ninguno, el nombre del directorio del repositorio normalizado (minúsculas
    y solo ``[a-z0-9_-]``), que es la regla de Compose v2.
    """
    if explicit:
        candidate = explicit
    elif os.environ.get("COMPOSE_PROJECT_NAME"):
        candidate = os.environ["COMPOSE_PROJECT_NAME"]
    else:
        candidate = (repo_root or REPO_ROOT).name
    normalised = re.sub(r"[^a-z0-9_-]", "", candidate.lower())
    if not normalised:
        raise ValueError(f"no se pudo derivar un nombre de proyecto de {candidate!r}")
    return normalised


# ---------------------------------------------------------------------------
# El guardia
# ---------------------------------------------------------------------------


@dataclass
class DockerGuard:
    """Operaciones de ciclo de vida acotadas a un único proyecto Compose."""

    project: str
    cli: DockerCLI = field(default_factory=DockerCLI)

    # -- enumeración -------------------------------------------------------

    def _label_filter(self) -> list[str]:
        return ["--filter", f"label={PROJECT_LABEL}={self.project}"]

    def containers(self) -> list[Container]:
        """Contenedores del proyecto, parados incluidos."""
        result = self.cli.run(
            [
                "ps",
                "--all",
                *self._label_filter(),
                "--format",
                '{{.Names}}\t{{.Label "'
                + SERVICE_LABEL
                + '"}}\t{{.State}}\t{{.Status}}',
            ],
            self.project,
        )
        containers: list[Container] = []
        for line in result.lines():
            parts = line.split("\t")
            while len(parts) < 4:
                parts.append("")
            containers.append(Container(parts[0], parts[1], parts[2], parts[3]))
        return containers

    def volumes(self) -> list[str]:
        """Volúmenes **nombrados** creados por este proyecto.

        Compose etiqueta con el proyecto los volúmenes que declara el bloque
        ``volumes:`` del fichero. Un volumen *anónimo* —el que Docker crea
        cuando una imagen declara un ``VOLUME`` y el compose no lo nombra— no
        lleva esa etiqueta: ver :meth:`anonymous_volumes`.
        """
        result = self.cli.run(
            ["volume", "ls", *self._label_filter(), "--format", "{{.Name}}"],
            self.project,
        )
        return result.lines()

    def anonymous_volumes(self) -> dict[str, list[str]]:
        """Volúmenes anónimos montados ahora mismo por contenedores del proyecto.

        Por qué importa
        ---------------
        Diecisiete servicios con estado de este laboratorio (MySQL, MariaDB,
        PostgreSQL, Mongo, Cassandra, SQL Server, ClickHouse, Neo4j…) no
        declaran un volumen nombrado para su directorio de datos. Docker les
        crea entonces un volumen **anónimo** atado al contenedor: cuando el
        contenedor se recrea, el volumen viejo queda huérfano y el servicio
        arranca con uno nuevo y vacío.

        La consecuencia es que **esos casos nunca fueron persistentes**, ni con
        la limpieza antigua ni con esta. El guardia no puede arreglarlo sin
        cambiar el compose (y con ello el comportamiento de los casos), pero sí
        puede **decirlo**: este método es lo que permite que ``consumo`` cuente
        ese disco y que ``limpiar`` avise de cuántos volúmenes quedarán
        huérfanos en vez de prometer una preservación que no existe.

        Devuelve un diccionario ``{nombre de volumen: [contenedores]}``.
        """
        contenedores = [c.name for c in self.containers()]
        if not contenedores:
            return {}
        result = self.cli.run(
            [
                "inspect",
                "--format",
                '{{.Name}}\t{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}} {{end}}{{end}}',
                *contenedores,
            ],
            self.project,
        )
        mapa: dict[str, list[str]] = {}
        nombrados = set(self.volumes())
        for line in result.lines():
            contenedor, _, montados = line.partition("\t")
            for volumen in montados.split():
                if volumen and volumen not in nombrados:
                    mapa.setdefault(volumen, []).append(contenedor.lstrip("/"))
        return mapa

    def networks(self) -> list[str]:
        """Redes creadas por este proyecto."""
        result = self.cli.run(
            ["network", "ls", *self._label_filter(), "--format", "{{.Name}}"],
            self.project,
        )
        return result.lines()

    def images(self) -> list[Image]:
        """Imágenes **construidas** por este proyecto.

        Las imágenes base descargadas (``mysql:8``, ``neo4j:5``…) no llevan la
        etiqueta del proyecto, así que quedan fuera a propósito: son de la
        máquina y pueden estar compartidas con otros proyectos.
        """
        result = self.cli.run(
            [
                "images",
                *self._label_filter(),
                "--format",
                "{{.ID}}\t{{.Repository}}\t{{.Tag}}\t{{.Size}}",
            ],
            self.project,
        )
        images: list[Image] = []
        for line in result.lines():
            parts = line.split("\t")
            while len(parts) < 4:
                parts.append("")
            images.append(Image(parts[0], parts[1], parts[2], parse_size(parts[3])))
        return images

    # -- medición ----------------------------------------------------------

    def _volume_sizes(self) -> dict[str, int]:
        """Tamaño en disco de cada volumen conocido por el demonio, por nombre."""
        result = self.cli.run(
            [
                "system",
                "df",
                "-v",
                "--format",
                "{{range .Volumes}}{{.Name}}\t{{.Size}}\n{{end}}",
            ],
            self.project,
        )
        sizes: dict[str, int] = {}
        for line in result.lines():
            name, _, size = line.partition("\t")
            if name:
                sizes[name.strip()] = parse_size(size)
        return sizes

    def usage(self) -> Usage:
        """Mide contenedores, memoria, volúmenes, imágenes y redes del proyecto."""
        report = Usage(project=self.project)
        containers = self.containers()
        report.containers_total = len(containers)
        running = [c for c in containers if c.running]
        report.containers_running = len(running)

        if running:
            stats = self.cli.run(
                [
                    "stats",
                    "--no-stream",
                    "--format",
                    "{{.Name}}\t{{.MemUsage}}",
                    *[c.name for c in running],
                ],
                self.project,
            )
            for line in stats.lines():
                _, _, mem = line.partition("\t")
                report.memory_bytes += parse_size(mem.split("/")[0])

        volumes = self.volumes()
        anonymous = self.anonymous_volumes()
        if volumes or anonymous:
            # `docker system df -v` es la única vía de la CLI que da el tamaño
            # real de un volumen. Se consulta UNA vez y luego se cruza por
            # nombre con los volúmenes del proyecto: el resto de la salida
            # (volúmenes de otros proyectos) se descarta aquí mismo.
            sizes = self._volume_sizes()
            for name in volumes:
                report.volumes[name] = sizes.get(name, 0)
            for name in anonymous:
                report.anonymous[name] = sizes.get(name, 0)

        for image in self.images():
            label = f"{image.repository}:{image.tag}"
            report.images[label] = image.size_bytes

        report.networks = self.networks()
        return report

    # -- ciclo de vida -----------------------------------------------------

    def stop(self, services: Iterable[str] | None = None) -> list[str]:
        """Detiene contenedores del proyecto sin eliminarlos.

        Sin ``services`` detiene todos los del proyecto. Con ``services``
        detiene solo esos, de modo que se puede apagar un caso y dejar el
        núcleo (n8n, dashboard) en marcha para reutilizarlo.
        """
        wanted = set(services or [])
        targets = [
            c.name
            for c in self.containers()
            if c.running and (not wanted or c.service in wanted or c.name in wanted)
        ]
        if not targets:
            return []
        self.cli.run(["stop", *targets], self.project)
        return targets

    def clean(self) -> dict[str, list[str]]:
        """Limpieza segura: elimina contenedores y redes del proyecto.

        **No** toca volúmenes ni imágenes, así que los datos de las bases de
        datos y las capas descargadas siguen ahí para el próximo arranque.
        """
        # Se consultan ANTES de borrar: una vez eliminado el contenedor ya no
        # hay forma de saber qué volumen anónimo era suyo.
        anonymous = self.anonymous_volumes()
        containers = [c.name for c in self.containers()]
        if containers:
            # `--force` detiene y elimina. Sin `-v`, el borrado del contenedor
            # NO arrastra sus volúmenes: esa omisión es la garantía de que una
            # limpieza ordinaria no destruye datos.
            resultado = self.cli.run(["rm", "--force", *containers], self.project)
            if not resultado.ok:
                raise DockerUnavailable(
                    "no se pudieron eliminar los contenedores: "
                    f"{resultado.stderr.strip()[:300]}"
                )
        removed_networks: list[str] = []
        # Las redes se eliminan DESPUÉS de los contenedores: una red con
        # contenedores adjuntos no se puede borrar.
        for network in self.networks():
            result = self.cli.run(["network", "rm", network], self.project)
            if result.ok:
                removed_networks.append(network)
        return {
            "containers": containers,
            "networks": removed_networks,
            "orphaned_volumes": sorted(anonymous),
        }

    def purge_volumes(self, authorized: bool = False) -> list[str]:
        """Elimina los volúmenes del proyecto. **Irreversible.**"""
        volumes = self.volumes()
        if not authorized:
            raise AuthorizationRequired(
                "borrar volúmenes destruye los datos de las bases de datos del "
                f"laboratorio ({len(volumes)} volúmenes: {', '.join(volumes) or 'ninguno'}). "
                "Repite la operación con --si-quiero-borrar-datos si es lo que quieres."
            )
        if not volumes:
            return []
        self.cli.run(["volume", "rm", "--force", *volumes], self.project)
        return volumes

    def purge_images(self, authorized: bool = False) -> list[str]:
        """Elimina las imágenes construidas por el proyecto. **Irreversible.**

        Las imágenes base de terceros no se tocan: no llevan la etiqueta del
        proyecto y pueden estar en uso por otros proyectos de la máquina.
        """
        images = self.images()
        labels = [f"{image.repository}:{image.tag}" for image in images]
        if not authorized:
            raise AuthorizationRequired(
                "borrar imágenes obliga a reconstruirlas en el próximo arranque "
                f"({len(images)} imágenes: {', '.join(labels) or 'ninguna'}). "
                "Repite la operación con --si-quiero-borrar-datos si es lo que quieres."
            )
        if not images:
            return []
        self.cli.run(
            ["rmi", "--force", *[image.identifier for image in images]], self.project
        )
        return labels


# ---------------------------------------------------------------------------
# Presentación
# ---------------------------------------------------------------------------


def render_status(guard: DockerGuard) -> str:
    """Tabla de estado del proyecto, legible en una consola estrecha."""
    containers = guard.containers()
    lines = [f"Proyecto Compose: {guard.project}", ""]
    if not containers:
        lines.append("No hay contenedores de este proyecto (ni parados).")
    else:
        width = max(len(c.name) for c in containers)
        lines.append(f"{'CONTENEDOR'.ljust(width)}  SERVICIO           ESTADO")
        for container in sorted(containers, key=lambda c: c.name):
            mark = "activo " if container.running else "parado "
            lines.append(
                f"{container.name.ljust(width)}  {container.service[:18].ljust(18)} {mark}{container.status}"
            )
    volumes = guard.volumes()
    anonymous = guard.anonymous_volumes()
    networks = guard.networks()
    lines += [
        "",
        f"Volúmenes nombrados:    {len(volumes)}"
        + (f" ({', '.join(volumes)})" if volumes else ""),
        f"Volúmenes anónimos:     {len(anonymous)}"
        + (
            "  <- datos NO persistentes: se pierden al recrear el contenedor"
            if anonymous
            else ""
        ),
        f"Redes del proyecto:     {len(networks)}"
        + (f" ({', '.join(networks)})" if networks else ""),
    ]
    for volumen, contenedores in sorted(anonymous.items()):
        lines.append(f"  {volumen[:12]}… montado por {', '.join(contenedores)}")
    return "\n".join(lines)


def render_usage(usage: Usage) -> str:
    """Informe de consumo en texto plano."""
    lines = [
        f"Consumo de Docker del proyecto {usage.project}",
        "",
        f"Contenedores:  {usage.containers_running} activos de {usage.containers_total}",
        f"Memoria:       {human_bytes(usage.memory_bytes)} (suma de los activos)",
        f"Volúmenes:     {human_bytes(usage.volume_bytes)} "
        f"({len(usage.volumes)} nombrados + {len(usage.anonymous)} anónimos)",
        f"Imágenes:      {human_bytes(usage.image_bytes)} en {len(usage.images)} construidas por el proyecto",
        f"Disco total:   {human_bytes(usage.disk_bytes)} (volúmenes + imágenes del proyecto)",
    ]
    if usage.volumes:
        lines += ["", "Detalle de volúmenes:"]
        for name, size in sorted(usage.volumes.items()):
            lines.append(f"  {name}: {human_bytes(size)}")
    if usage.images:
        lines += ["", "Detalle de imágenes del proyecto:"]
        for name, size in sorted(usage.images.items()):
            lines.append(f"  {name}: {human_bytes(size)}")
    if usage.anonymous:
        lines += [
            "",
            "Volúmenes anónimos (datos NO persistentes):",
        ]
        for name, size in sorted(usage.anonymous.items()):
            lines.append(f"  {name[:12]}…: {human_bytes(size)}")
        lines += [
            "  Pertenecen a servicios con estado que no declaran un volumen",
            "  nombrado en docker-compose.yml. Al recrear el contenedor, el",
            "  volumen queda huérfano y el servicio arranca vacío: esos casos",
            "  nunca fueron persistentes. Ver docs/DOCKER_RESOURCES.md.",
        ]
    lines += [
        "",
        "Las imágenes base de terceros (mysql, neo4j, clickhouse…) no se listan:",
        "no llevan la etiqueta de este proyecto y pueden estar compartidas con",
        "otros proyectos de esta máquina, así que este guardia nunca las borra.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

AUTHORIZE_FLAG = "--si-quiero-borrar-datos"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docker_guard.py",
        description=(
            "Gestión de recursos Docker acotada a este proyecto. Nunca ejecuta "
            "podas globales ni toca recursos de otros proyectos de la máquina."
        ),
    )
    parser.add_argument(
        "--proyecto", help="Nombre del proyecto Compose (por defecto, el del repo)."
    )
    parser.add_argument(
        "--simular",
        action="store_true",
        help="Muestra los comandos de Docker que se ejecutarían, sin ejecutarlos.",
    )
    parser.add_argument(
        "--json", action="store_true", help="Salida en JSON donde aplique."
    )
    sub = parser.add_subparsers(dest="comando")

    sub.add_parser("estado", help="Contenedores, volúmenes y redes de este proyecto.")
    sub.add_parser("consumo", help="Informe de disco y memoria de este proyecto.")

    stop = sub.add_parser("detener", help="Detiene servicios sin eliminar nada.")
    stop.add_argument(
        "servicios", nargs="*", help="Servicios o contenedores concretos."
    )

    sub.add_parser(
        "limpiar",
        help="Limpieza segura: contenedores y redes del proyecto; conserva datos.",
    )

    for name, what in (
        ("borrar-volumenes", "volúmenes (datos de las bases de datos)"),
        ("borrar-imagenes", "imágenes construidas por el proyecto"),
    ):
        destructive = sub.add_parser(name, help=f"IRREVERSIBLE: elimina los {what}.")
        destructive.add_argument(
            AUTHORIZE_FLAG,
            dest="autorizado",
            action="store_true",
            help="Autorización explícita, obligatoria para ejecutar el borrado.",
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.comando:
        parser.print_help()
        return 0

    cli = DockerCLI(dry_run=args.simular, echo=args.simular)
    if not args.simular and not cli.installed():
        print("Docker no está instalado o no está en el PATH.", file=sys.stderr)
        return 2

    guard = DockerGuard(project=project_name(args.proyecto), cli=cli)

    try:
        if args.comando == "estado":
            print(render_status(guard))
        elif args.comando == "consumo":
            usage = guard.usage()
            if args.json:
                print(json.dumps(usage.as_dict(), indent=2, ensure_ascii=False))
            else:
                print(render_usage(usage))
        elif args.comando == "detener":
            stopped = guard.stop(args.servicios or None)
            print(
                "Detenidos: " + ", ".join(stopped)
                if stopped
                else "No había contenedores activos que detener."
            )
        elif args.comando == "limpiar":
            removed = guard.clean()
            print(
                f"Contenedores eliminados: {len(removed['containers'])}\n"
                f"Redes eliminadas:        {len(removed['networks'])}\n"
                "Volúmenes nombrados e imágenes: conservados."
            )
            if removed["orphaned_volumes"]:
                print(
                    f"Aviso: {len(removed['orphaned_volumes'])} volúmenes anónimos "
                    "quedan huérfanos. Pertenecían a servicios con estado que no\n"
                    "declaran volumen nombrado, así que sus datos no eran "
                    "persistentes en ningún caso."
                )
        elif args.comando == "borrar-volumenes":
            removed_volumes = guard.purge_volumes(args.autorizado)
            print(f"Volúmenes eliminados: {len(removed_volumes)}")
        elif args.comando == "borrar-imagenes":
            removed_images = guard.purge_images(args.autorizado)
            print(f"Imágenes eliminadas: {len(removed_images)}")
    except AuthorizationRequired as exc:
        print(f"Operación no autorizada: {exc}", file=sys.stderr)
        return 3
    except (UnscopedCommand, DockerUnavailable) as exc:
        print(f"Operación rechazada: {exc}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
