"""Capa de analítica interactiva con Streamlit y Polars.

Qué problema resuelve, y por qué no es "otro dashboard"
-------------------------------------------------------
Power BI (casos 09, 13 y 16) responde a una pregunta: *¿cómo se ve esto en una
herramienta de BI corporativa?* Esta capa responde a otra: *¿cómo se analiza
algo cuando no hay servidor que levantar?*

El caso 04 persiste en **SQLite**, un fichero dentro del receptor. No hay motor
al que conectar una BI, no hay puerto SQL, no hay credenciales. Para analizarlo,
la vía natural no es un servidor de BI sino un proceso que se abre, lee el
fichero y se cierra:

* **Polars** lee la exportación en memoria y hace la agregación. Es una
  librería, no un servicio: cero contenedores, cero puertos, cero persistencia
  añadida.
* **Streamlit** convierte ese análisis en una aplicación web de una sola orden,
  que vive mientras la miras y desaparece al cerrarla.

Diferencias con Power BI, explícitamente
----------------------------------------
============================  =============================  ==========================
Aspecto                       Power BI (09, 13, 16)          Streamlit + Polars (04, 12)
============================  =============================  ==========================
Artefacto                     Fichero ``.pbix`` binario      Código Python versionable
Quién lo ejecuta              Power BI Desktop (Windows)     Cualquier Python 3.11+
Modelo de datos               Esquema en estrella conformado  Tablas planas, sin modelo
Cálculo                       DAX, dentro de la herramienta   Polars, en código revisable
Coste en reposo               Ninguno (fichero)               Ninguno (proceso efímero)
Reproducible en CI            No (requiere la aplicación)     Sí (las métricas son código)
============================  =============================  ==========================

La ventaja decisiva es la última: como el cálculo es código, las métricas que
muestra la aplicación están **probadas**. Una medida DAX dentro de un ``.pbix``
no puede estarlo.

Casos soportados
----------------
* **04** — Node.js → n8n → FastAPI + SQLite. Analítica de publicaciones.
* **12** — Python → n8n → FastAPI RAG + pgvector. Analítica de recuperación.

Lo que esta capa **no** hace
----------------------------
No escribe en los casos. Toda lectura pasa por el guardia de solo lectura de
:mod:`analytics.common`, y la exportación se escribe en ``exports/``, fuera del
caso. Levantar la aplicación no modifica nada del laboratorio.
"""

from __future__ import annotations

# Versión del contrato de esta capa. Cambia cuando cambia la forma de un
# dataset exportado; el manifiesto la registra para que una exportación vieja
# se detecte al validarla.
CONTRACT_VERSION = "1.0.0"

# Casos con adaptador en esta capa.
SUPPORTED_CASES: tuple[str, ...] = ("04", "12")

__all__ = ["CONTRACT_VERSION", "SUPPORTED_CASES"]
