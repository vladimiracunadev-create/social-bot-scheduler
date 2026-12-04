"""Página de analítica de recuperación del caso 12 (RAG sobre pgvector).

Qué contesta esta página
------------------------
*¿Está este corpus en condiciones de alimentar un RAG?*, y lo contesta **sin
ninguna evaluación etiquetada**, que es lo que el laboratorio tiene. Las cuatro
preguntas que sí se pueden responder con lo que hay:

1. ¿Cuántos documentos son casi el mismo documento? (redundancia)
2. ¿Hay documentos que ninguna consulta alcanzará? (aislamiento)
3. ¿El orden de los resultados significa algo? (separabilidad)
4. ¿Los vectores distinguen los textos? (forma del *embedding*)

Todo el cálculo vive en :mod:`analytics.streamlit.metrics_rag`, donde está
probado. Esta página es sólo presentación.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polars as pl  # noqa: E402
import streamlit as st  # noqa: E402

from analytics.common.export import read_layer_manifest  # noqa: E402
from analytics.streamlit import metrics_rag as mr  # noqa: E402

EXPORT_DIR = Path(__file__).resolve().parents[1] / "exports" / "case12"

st.set_page_config(
    page_title="Caso 12 · Analítica de recuperación", page_icon="🔎", layout="wide"
)


@st.cache_data(show_spinner=False)
def cargar(directorio: str, marca: float):
    """Carga los tres datasets. ``marca`` invalida la caché si cambian."""
    base = Path(directorio)
    return (
        mr.load_posts(base / "case12_posts.csv"),
        mr.load_neighbors(base / "case12_neighbors.csv"),
        mr.load_stats(base / "case12_embedding_stats.csv"),
    )


def main() -> None:
    st.title("🔎 Caso 12 — Analítica de recuperación")
    st.caption(
        "Python → n8n → FastAPI RAG + pgvector · capa Streamlit + Polars · "
        "sin evaluaciones etiquetadas"
    )

    requeridos = [
        EXPORT_DIR / nombre
        for nombre in (
            "case12_posts.csv",
            "case12_neighbors.csv",
            "case12_embedding_stats.csv",
        )
    ]
    if not all(fichero.is_file() for fichero in requeridos):
        st.error(
            "No hay exportación del caso 12. Genérala con:\n\n"
            "```\ndocker-compose --profile case12 up -d\n"
            "python -m analytics.streamlit.cli export --caso 12\n```"
        )
        st.stop()

    marca = max(fichero.stat().st_mtime for fichero in requeridos)
    posts, vecinos, stats = cargar(str(EXPORT_DIR), marca)

    try:
        manifiesto = read_layer_manifest(EXPORT_DIR)
        origen = manifiesto.get("sources", {}).get("12", "desconocido")
        generado = manifiesto.get("generated_at", "")
    except Exception:  # pragma: no cover
        origen, generado = "desconocido", ""
    st.info(f"Origen: **{origen}** · exportado el {generado}", icon="🧾")

    with st.sidebar:
        st.subheader("Umbrales")
        umbral_dup = st.slider(
            "Casi duplicado (similitud ≥)", 0.50, 1.00, mr.UMBRAL_DUPLICADO, 0.01
        )
        umbral_ais = st.slider(
            "Aislado (similitud <)", 0.00, 0.90, mr.UMBRAL_AISLADO, 0.01
        )
        st.caption(
            "Los valores por defecto no son mágicos: están explicados en "
            "`metrics_rag.py` y se pueden mover para ver cómo cambia el "
            "diagnóstico."
        )

    resumen = mr.summarise_rag(posts, vecinos, stats, umbral_dup, umbral_ais)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Documentos indexados", resumen.documentos)
    c2.metric("Similitud media", resumen.similitud_media)
    c3.metric(
        "Casi duplicados",
        resumen.casi_duplicados,
        delta=f"{resumen.porcentaje_duplicados} % del corpus",
        delta_color="inverse",
    )
    c4.metric(
        "Dimensiones usadas",
        f"{resumen.dimensiones_usadas_media} / {mr.DIMENSIONES}",
        delta=f"{resumen.cobertura_dimensional} % de cobertura",
        delta_color="off",
    )

    st.divider()

    izquierda, derecha = st.columns(2)

    with izquierda:
        st.subheader("1. Redundancia del corpus")
        duplicados = mr.casi_duplicados(vecinos, umbral_dup)
        if duplicados.height == 0:
            st.success("Ningún par supera el umbral de casi duplicado.")
        else:
            st.warning(
                f"{duplicados.height} pares de documentos son casi el mismo "
                "documento."
            )
            st.dataframe(duplicados, use_container_width=True, hide_index=True)
        st.caption(
            "Por qué importa: si la recuperación devuelve cinco variantes de lo "
            "mismo, el contexto que llega al modelo tiene una sola idea repetida "
            "cinco veces. Cada par aparece una sola vez: A↔B no se cuenta dos."
        )

    with derecha:
        st.subheader("2. Documentos aislados")
        aislados = mr.documentos_aislados(vecinos, umbral_ais)
        if aislados.height == 0:
            st.success("Todos los documentos tienen algún vecino próximo.")
        else:
            st.warning(f"{aislados.height} documentos están solos en el espacio.")
            st.dataframe(aislados, use_container_width=True, hide_index=True)
        st.caption(
            "Por qué importa: una recuperación no devolverá nunca estos "
            "documentos salvo que la consulta los nombre casi literalmente."
        )

    st.divider()

    st.subheader("3. ¿Significa algo el orden de los resultados?")
    margenes = mr.separabilidad(vecinos)
    if margenes.height == 0:
        st.info("Hacen falta al menos dos vecinos por documento.")
    else:
        empates = margenes.filter(pl.col("margen") <= 0.0)
        if empates.height:
            st.warning(
                f"{empates.height} documentos tienen el primer y el segundo "
                "vecino empatados: el orden entre ambos lo decide el desempate "
                "del motor, no la similitud."
            )
        st.dataframe(margenes.head(15), use_container_width=True, hide_index=True)
    st.caption(
        "El margen es `similitud(1º) − similitud(2º)`. Un margen amplio "
        "significa que el primer resultado está claramente por delante; un "
        "margen nulo, que dos ejecuciones pueden devolverlos en orden distinto "
        "sin que nada haya cambiado."
    )

    st.subheader("Distribución de la similitud")
    distribucion = mr.distribucion_de_similitud(vecinos)
    st.bar_chart(distribucion, x="tramo", y="pares", height=260)
    st.caption(
        "Histograma de todos los pares vecino exportados. Una masa a la "
        "derecha indica un corpus concentrado (todo parecido, recuperación poco "
        "informativa); una masa a la izquierda, documentos independientes."
    )

    st.divider()

    st.subheader("4. Forma de los vectores")
    forma = mr.forma_de_los_vectores(stats)
    st.dataframe(forma, use_container_width=True, hide_index=True)
    st.caption(
        f"El caso 12 usa un *embedding* por hashing: cada palabra suma 1 en la "
        f"dimensión `md5(palabra) mod {mr.DIMENSIONES}`. `max_component` alto "
        "significa que una sola palabra domina el vector, de modo que el "
        "documento se recuperará sobre todo por esa palabra."
    )

    colisiones = mr.colisiones_de_hashing(stats)
    if colisiones.height:
        st.warning(
            f"{colisiones.height} documentos ocupan menos dimensiones que "
            "palabras tienen."
        )
        st.dataframe(
            colisiones.select(
                "post_id", "tokens", "non_zero_dims", "colisiones_estimadas"
            ),
            use_container_width=True,
            hide_index=True,
        )
        st.caption(
            "`tokens − non_zero_dims` es una **cota superior** del número de "
            "colisiones del hash: también crece cuando el texto repite "
            "palabras, y el dato exportado no permite separar ambos efectos. "
            "Por eso se llama estimación y no medida."
        )

    with st.expander("Ver los documentos indexados"):
        st.dataframe(posts, use_container_width=True, hide_index=True)


main()
