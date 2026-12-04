"""Datos sintéticos del caso 04, para probar la capa sin levantar nada.

Por qué existen
---------------
Quien clone el repositorio debe poder ver la aplicación funcionando antes de
decidir si quiere levantar un contenedor. Estos datos cumplen el contrato
``case04_posts`` exactamente, así que la aplicación no distingue si lee de aquí
o de la SQLite real.

Están construidos para que **cada indicador tenga algo que enseñar**:

* tres canales con volúmenes distintos, para que la cuota por canal no sea
  plana;
* un canal vacío, para comprobar que la etiqueta ``(sin canal)`` aparece;
* publicaciones repartidas en cuatro días con **un día sin actividad**, para
  que la serie diaria muestre el relleno de huecos;
* dos publicaciones con el mismo texto e identificadores distintos, que es la
  señal de reintento que detecta :func:`~analytics.streamlit.metrics.duplicados_de_texto`;
* una publicación sin ``scheduled_at``, para que el porcentaje de programadas
  no sea 100.

Los datos son inventados y no contienen material de credenciales: la redacción
los dejaría pasar igualmente, pero conviene que un dataset de ejemplo no
normalice la costumbre de poner secretos en los ejemplos.
"""

from __future__ import annotations

from typing import Any

CASE04_POSTS_ROWS: tuple[dict[str, Any], ...] = (
    {
        "id": "post-1001",
        "channel": "twitter",
        "scheduled_at": "2026-03-02T09:00:00",
        "created_at": "2026-03-01T08:15:00",
        "text": "Publicamos la nota de la versión 4.11 del laboratorio.",
    },
    {
        "id": "post-1002",
        "channel": "twitter",
        "scheduled_at": "2026-03-02T12:30:00",
        "created_at": "2026-03-01T08:16:30",
        "text": "Recordatorio: la demostración del caso 04 es mañana.",
    },
    {
        "id": "post-1003",
        "channel": "linkedin",
        "scheduled_at": "2026-03-03T10:00:00",
        "created_at": "2026-03-01T11:40:00",
        "text": "Cómo integramos veinte motores distintos con un solo orquestador.",
    },
    {
        "id": "post-1004",
        "channel": "linkedin",
        "scheduled_at": "",
        "created_at": "2026-03-02T07:05:00",
        "text": "Nota rápida sin programación: el receptor FastAPI ya responde.",
    },
    {
        "id": "post-1005",
        "channel": "mastodon",
        "scheduled_at": "2026-03-04T18:00:00",
        "created_at": "2026-03-02T19:22:00",
        "text": "Reintento automático tras un fallo de red.",
    },
    # Mismo texto, identificador distinto: el emisor reintentó sin reutilizar el
    # identificador, así que INSERT OR REPLACE no lo deduplicó.
    {
        "id": "post-1006",
        "channel": "mastodon",
        "scheduled_at": "2026-03-04T18:00:00",
        "created_at": "2026-03-02T19:22:30",
        "text": "Reintento automático tras un fallo de red.",
    },
    # El 3 de marzo no hay publicaciones: la serie diaria debe mostrar el hueco.
    {
        "id": "post-1007",
        "channel": "",
        "scheduled_at": "2026-03-05T09:00:00",
        "created_at": "2026-03-04T06:48:00",
        "text": "Publicación cuyo canal no llegó a declararse.",
    },
    {
        "id": "post-1008",
        "channel": "twitter",
        "scheduled_at": "2026-03-05T15:00:00",
        "created_at": "2026-03-04T14:03:00",
        "text": "Resumen semanal de la matriz de integración.",
    },
)

# Filas por nombre de dataset, igual que en la capa de Power BI.
SAMPLES: dict[str, tuple[dict[str, Any], ...]] = {
    "case04_posts": CASE04_POSTS_ROWS,
}


def rows_for(dataset_name: str) -> tuple[dict[str, Any], ...]:
    """Filas sintéticas de ``dataset_name``."""
    try:
        return SAMPLES[dataset_name]
    except KeyError as exc:
        raise KeyError(
            f"no hay datos de ejemplo para {dataset_name!r}; "
            f"disponibles: {', '.join(sorted(SAMPLES))}"
        ) from exc
