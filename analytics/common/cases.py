"""Identidad de los casos del laboratorio, leída de su fuente de verdad.

Por qué existe
--------------
Cada capa analítica necesita saber lo mismo de un caso: su número, el nombre de
su carpeta, qué motor usa, en qué puerto responde y si está implementado o
planificado. La capa de Power BI resolvió esto con una tabla escrita a mano
(``CASE_DIMENSION_ROWS``), que funciona para tres casos pero se desincroniza en
cuanto el repositorio cambia.

Aquí se lee de la **fuente de verdad** del repositorio: los ficheros
``cases/NN-*/app.manifest.yml``. Si alguien sube la versión de PostgreSQL de un
caso o implementa el 19, estas estructuras lo reflejan sin que nadie tenga que
acordarse de actualizar una constante.

Qué **no** hace
---------------
No nombra contenedores. El contenedor que atiende a un caso es un detalle del
adaptador concreto (puede haber varios por caso: base de datos, receptor,
pasarela), así que cada adaptador declara el suyo de forma explícita, igual que
hacen los de Power BI.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

# Raíz del repositorio: este fichero vive en analytics/common/.
REPO_ROOT = Path(__file__).resolve().parents[2]
CASES_DIR = REPO_ROOT / "cases"


@dataclass(frozen=True)
class CaseInfo:
    """Lo que toda capa analítica necesita saber de un caso."""

    case_id: str
    folder: str
    title: str
    origin_language: str
    dest_language: str
    engine: str
    engine_version: str
    port: int | None
    status: str

    @property
    def implemented(self) -> bool:
        """``False`` para los casos que todavía son solo un plan."""
        return self.status == "ready"

    @property
    def path(self) -> Path:
        return CASES_DIR / self.folder


def _parse(manifest_path: Path) -> CaseInfo:
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    origin = data.get("origin") or {}
    destination = data.get("destination") or {}
    database = data.get("database") or {}
    port = destination.get("port")
    return CaseInfo(
        case_id=str(data.get("id", "")).zfill(2),
        folder=manifest_path.parent.name,
        title=str(data.get("name", "")),
        origin_language=str(origin.get("language", "")),
        dest_language=str(destination.get("language", "")),
        engine=str(database.get("engine", "") or ""),
        engine_version=str(database.get("version", "") or ""),
        port=int(port) if port is not None else None,
        status=str(data.get("status", "")),
    )


@lru_cache(maxsize=1)
def _load() -> dict[str, CaseInfo]:
    casos: dict[str, CaseInfo] = {}
    for manifest in sorted(CASES_DIR.glob("*/app.manifest.yml")):
        info = _parse(manifest)
        if info.case_id:
            casos[info.case_id] = info
    return casos


class _CasesView:
    """Vista de solo lectura sobre los casos, cargada al primer acceso.

    Se comporta como un diccionario ``{"04": CaseInfo(...)}`` pero sin permitir
    escritura: una capa analítica consulta la identidad de un caso, nunca la
    redefine.
    """

    def __getitem__(self, case_id: str) -> CaseInfo:
        return _load()[str(case_id).zfill(2)]

    def __contains__(self, case_id: object) -> bool:
        return str(case_id).zfill(2) in _load()

    def __iter__(self):
        return iter(_load())

    def __len__(self) -> int:
        return len(_load())

    def keys(self):
        return _load().keys()

    def values(self):
        return _load().values()

    def items(self):
        return _load().items()

    def get(self, case_id: str, default: CaseInfo | None = None) -> CaseInfo | None:
        return _load().get(str(case_id).zfill(2), default)


CASES = _CasesView()


def case_info(case_id: str) -> CaseInfo:
    """Devuelve la identidad de ``case_id`` o explica qué casos existen."""
    clave = str(case_id).zfill(2)
    try:
        return _load()[clave]
    except KeyError as exc:
        raise KeyError(
            f"no existe el caso {case_id!r}; disponibles: "
            f"{', '.join(sorted(_load()))}"
        ) from exc


def cases_for_engine(
    engine: str, implemented_only: bool = True
) -> tuple[CaseInfo, ...]:
    """Casos que usan ``engine``.

    Es lo que permite a una capa declarar su compatibilidad por motor en vez de
    por número de caso: Metabase pregunta por ``mysql``, Superset por
    ``postgresql``, y la lista se mantiene sola.
    """
    objetivo = engine.lower()
    return tuple(
        info
        for info in _load().values()
        if info.engine.lower() == objetivo
        and (info.implemented or not implemented_only)
    )
