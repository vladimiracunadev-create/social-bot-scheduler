"""Portada de la capa de analítica interactiva.

Cómo se ejecuta
---------------
::

    streamlit run analytics/streamlit/app.py

Las páginas de cada caso están en ``pages/`` y aparecen en la barra lateral.
Esta portada no calcula nada: dice qué hay, de dónde sale y qué hace falta
ejecutar antes.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Streamlit no añade la raíz del repositorio a sys.path: sin esto, `import
# analytics` falla.
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st  # noqa: E402

from analytics.common.export import read_layer_manifest  # noqa: E402
from analytics.streamlit import CONTRACT_VERSION, SUPPORTED_CASES  # noqa: E402

EXPORTS = Path(__file__).resolve().parent / "exports"

# Qué resuelve cada página, para que nadie tenga que abrirlas para saberlo.
PAGINAS = {
    "04": (
        "Analítica de publicaciones",
        "Node.js → n8n → FastAPI + SQLite",
        "Volumen, reparto por canal, serie diaria y detección de reintentos "
        "del emisor.",
    ),
    "12": (
        "Analítica de recuperación",
        "Python → n8n → FastAPI RAG + pgvector",
        "Salud del corpus vectorial: redundancia, separabilidad, aislamiento "
        "y forma de los vectores, **sin evaluaciones etiquetadas**.",
    ),
}

st.set_page_config(
    page_title="Analítica interactiva · Social Bot Scheduler",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Analítica interactiva del laboratorio")
st.caption(
    f"Streamlit + Polars · contrato {CONTRACT_VERSION} · "
    f"casos soportados: {', '.join(SUPPORTED_CASES)}"
)

st.markdown("""
Esta capa lee **exportaciones**, no los motores de los casos. Eso significa
tres cosas:

- se puede mirar el análisis con el laboratorio apagado;
- la aplicación no puede escribir en ningún caso, porque no tiene forma de
  alcanzarlos;
- lo que se ve es exactamente lo que valida `cli.py validate`, con su checksum
  y su número de filas.
""")

st.subheader("Estado de las exportaciones")

for case_id, (titulo, stack, descripcion) in PAGINAS.items():
    directorio = EXPORTS / f"case{case_id}"
    with st.container(border=True):
        izquierda, derecha = st.columns([3, 2])
        with izquierda:
            st.markdown(f"**Caso {case_id} — {titulo}**")
            st.caption(stack)
            st.markdown(descripcion)
        with derecha:
            if not directorio.is_dir():
                st.warning("Sin exportación", icon="⚠️")
                st.code(
                    f"python -m analytics.streamlit.cli export --caso {case_id}",
                    language="powershell",
                )
                continue
            try:
                manifiesto = read_layer_manifest(directorio)
            except Exception:  # pragma: no cover - exportación incompleta
                st.error("Exportación sin manifiesto", icon="🚫")
                continue
            st.success(
                f"{manifiesto.get('total_rows', 0)} filas en "
                f"{len(manifiesto.get('datasets', []))} datasets",
                icon="✅",
            )
            st.caption(
                f"Origen: {manifiesto.get('sources', {}).get(case_id, 'desconocido')}"
            )
            st.caption(f"Exportado el {manifiesto.get('generated_at', '')}")

st.divider()
st.caption(
    "Documentación: docs/STREAMLIT_INTEGRATION.md · "
    "Matriz de integraciones: docs/INTEGRATIONS_MATRIX.md"
)
