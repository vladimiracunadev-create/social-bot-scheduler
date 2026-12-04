"""Doble de prueba de la CLI de Docker, compartido por las pruebas del guardia.

Las pruebas del guardia no deben tocar Docker: deben comprobar **qué comandos
emite** y cómo interpreta sus salidas. ``FakeCLI`` registra cada ``argv`` y
devuelve respuestas preparadas por prefijo de comando, de modo que la suite
corre en CI sin demonio de Docker y en segundos.

Nótese que ``FakeCLI.run`` sigue llamando a :func:`docker_guard.assert_scoped`:
la red de seguridad se ejercita también en las pruebas, así que un comando sin
ámbito que alguien introdujera en el guardia haría fallar la suite aunque la
prueba concreta no lo estuviera buscando.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import docker_guard as dg  # noqa: E402

PROJECT = "social-bot-scheduler"
LABEL = f"label={dg.PROJECT_LABEL}={PROJECT}"


class FakeCLI(dg.DockerCLI):
    """CLI de Docker sustituida: no ejecuta nada y recuerda lo que se le pidió."""

    def __init__(self, responses: dict[str, str] | None = None) -> None:
        super().__init__()
        self.responses = responses or {}
        self.calls: list[list[str]] = []

    def installed(self) -> bool:  # pragma: no cover - no se usa en las pruebas
        return True

    def run(self, args, project):  # type: ignore[override]
        dg.assert_scoped([self.binary, *args], project)
        self.calls.append(list(args))
        for prefix, payload in self.responses.items():
            if " ".join(args).startswith(prefix):
                return dg.CommandResult(0, payload, "")
        return dg.CommandResult(0, "", "")

    def argv_strings(self) -> list[str]:
        return [" ".join(call) for call in self.calls]


def guard(responses: dict[str, str] | None = None) -> tuple[dg.DockerGuard, FakeCLI]:
    """Devuelve un guardia con su CLI falsa, lista para inspeccionar."""
    cli = FakeCLI(responses)
    return dg.DockerGuard(project=PROJECT, cli=cli), cli
