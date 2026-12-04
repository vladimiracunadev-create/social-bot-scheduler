"""Página de analítica interactiva del caso 04.

Cómo se ejecuta
---------------
::

    # 1. Exportar (datos reales si el caso está levantado, o sintéticos)
    python -m analytics.streamlit.cli export --caso 04 --sample

    # 2. Abrir la aplicación (esta página aparece en la barra lateral)
    streamlit run analytics/streamlit/app.py

La aplicación **no** habla con el caso: lee la carpeta de exportación. Esa
separación es deliberada y tiene tres consecuencias útiles:

* se puede mirar el análisis con el laboratorio apagado;
* la aplicación no puede escribir en el caso ni por error, porque no tiene
  forma de alcanzarlo;
* lo que se ve es exactamente lo que valida ``cli.py validate``, con su
  checksum y su número de filas.

Este fichero es sólo presentación. Todo cálculo vive en
:mod:`analytics.streamlit.metrics`, donde está probado.
"""

from __future__ import annotations

import sys
from pathlib import Path

# La aplicación se lanza con `streamlit run ruta/app.py`, que no añade la raíz
# del repositorio a sys.path: sin esto, `import analytics` falla.
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polars as pl  # noqa: E402
import streamlit as st  # noqa: E402

from analytics.common.export import read_layer_manifest  # noqa: E402
from analytics.streamlit import CONTRACT_VERSION  # noqa: E402
from analytics.streamlit import metrics  # noqa: E402
from analytics.streamlit.contracts import CASE04_POSTS  # noqa: E402

EXPORT_DIR = Path(__file__).resolve().parents[1] / "exports" / "case04"

st.set_page_config(
    page_title="Caso 04 · Analítica de publicaciones",
    page_icon="📈",
    layout="wide",
)


@st.cache_data(show_spinner=False)
def cargar(directorio: str, marca: float) -> pl.DataFrame:
    """Carga la exportación. ``marca`` invalida la caché si el CSV cambia."""
    return metrics.load(Path(directorio) / CASE04_POSTS.filename)


def main() -> None:
    st.title("📈 Caso 04 — Analítica de publicaciones")
    st.caption(
        "Node.js → n8n → FastAPI + SQLite · capa Streamlit + Polars · "
        f"contrato {CONTRACT_VERSION}"
    )

    csv = EXPORT_DIR / CASE04_POSTS.filename
    if not csv.is_file():
        st.error(
            "No hay ninguna exportación todavía. Genera una con:\n\n"
            "```\npython -m analytics.streamlit.cli export --caso 04 --sample\n```"
        )
        st.stop()

    marco = cargar(str(EXPORT_DIR), csv.stat().st_mtime)

    # --- Procedencia: de dónde salen estos datos --------------------------
    try:
        manifiesto = read_layer_manifest(EXPORT_DIR)
        origen = manifiesto.get("sources", {}).get("04", "desconocido")
        generado = manifiesto.get("generated_at", "")
    except Exception:  # pragma: no cover - exportación sin manifiesto
        origen, generado = "desconocido", ""
    st.info(f"Origen: **{origen}** · exportado el {generado}", icon="🧾")

    resumen = metrics.summarise(marco)

    # --- Cifras de cabecera -----------------------------------------------
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Publicaciones", resumen.publicaciones)
    c2.metric("Canales distintos", resumen.canales)
    c3.metric("Con fecha programada", f"{resumen.porcentaje_programadas} %")
    c4.metric("Días cubiertos", metrics.posts_por_dia(marco).height)

    st.divider()

    izquierda, derecha = st.columns(2)

    with izquierda:
        st.subheader("Reparto por canal")
        por_canal = metrics.posts_por_canal(marco)
        st.bar_chart(por_canal, x="channel", y="publicaciones", height=280)
        st.dataframe(por_canal, use_container_width=True, hide_index=True)
        st.caption(
            "La cuota se calcula sobre el total de filas exportadas. "
            "`(sin canal)` agrupa las publicaciones cuyo canal llegó vacío."
        )

    with derecha:
        st.subheader("Publicaciones por día")
        por_dia = metrics.posts_por_dia(marco)
        st.line_chart(por_dia, x="dia", y="publicaciones", height=280)
        st.caption(
            "La serie rellena los días sin actividad con cero: una línea que "
            "sólo une los días con datos oculta las pausas."
        )

    st.divider()

    st.subheader("Longitud del cuerpo por canal")
    st.dataframe(
        metrics.longitud_del_texto(marco), use_container_width=True, hide_index=True
    )
    st.caption(
        "Una longitud media muy distinta entre canales suele delatar una "
        "plantilla rota o un truncado inesperado, no una decisión editorial."
    )

    st.subheader("Reintentos detectados")
    duplicados = metrics.duplicados_de_texto(marco)
    if duplicados.height == 0:
        st.success("No hay cuerpos repetidos con identificadores distintos.")
    else:
        st.warning(
            f"{duplicados.height} cuerpos aparecen más de una vez con "
            "identificadores distintos."
        )
        st.dataframe(duplicados, use_container_width=True, hide_index=True)
    st.caption(
        "El receptor usa `INSERT OR REPLACE` sobre el `id`, así que un reenvío "
        "con el mismo identificador no duplica. Un mismo texto con "
        "identificadores distintos sí: es la huella de un reintento del emisor "
        "sin reutilizar el identificador."
    )

    with st.expander("Ver las filas exportadas"):
        st.dataframe(marco, use_container_width=True, hide_index=True)


main()
