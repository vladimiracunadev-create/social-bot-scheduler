#!/usr/bin/env python3
"""Capturador de evidencia visual para la documentación de las integraciones.

Por qué existe
--------------
La documentación de este repositorio se apoya en capturas reales: la guía de
Power BI lleva ocho. Cada integración nueva necesita las suyas, y hay dos tipos
de evidencia que importan:

* **Una interfaz web** — Metabase, Superset, Grafana, Streamlit, una página con
  ECharts o Cytoscape. Se captura la URL tal como la ve el navegador.
* **La salida de un comando** — el guardia de Docker, una exportación, las
  pruebas de calidad de dbt. Lo valioso es el texto *real* que imprimió el
  comando, no una interfaz.

Para el segundo tipo, este script renderiza la salida capturada en una ventana
de terminal en HTML y la fotografía. La imagen no se inventa nada: muestra
exactamente los bytes que el comando escribió, leídos de un fichero o de la
entrada estándar.

Requisitos
----------
Microsoft Edge o Google Chrome instalados (modo ``--headless=new``). No
instala nada ni levanta ningún servicio.

Uso
---
::

    # Captura una interfaz web
    python scripts/capture_evidence.py url http://localhost:3000 \\
        --salida docs/images/metabase/01-panel.png

    # Captura la salida de un comando (ya ejecutado y guardado)
    python hub.py consumo > salida.txt
    python scripts/capture_evidence.py texto salida.txt \\
        --titulo "python hub.py consumo" \\
        --salida docs/images/docker/02-consumo.png
"""

from __future__ import annotations

import argparse
import html
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Rutas habituales de los navegadores en Windows, en orden de preferencia.
CANDIDATOS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)

# Nombres en el PATH, para Linux y macOS.
EN_PATH = ("msedge", "microsoft-edge", "google-chrome", "chromium", "chrome")

PLANTILLA_TERMINAL = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin: 0; padding: 28px; background: #11131a;
          font-family: "Cascadia Code", "JetBrains Mono", Consolas, monospace; }}
  .ventana {{ background: #0b0d12; border: 1px solid #2a2f3c; border-radius: 10px;
              overflow: hidden; box-shadow: 0 14px 40px rgba(0,0,0,.5); }}
  .barra {{ display: flex; align-items: center; gap: 8px; padding: 10px 14px;
            background: #1b1f29; border-bottom: 1px solid #2a2f3c; }}
  .punto {{ width: 11px; height: 11px; border-radius: 50%; }}
  .titulo {{ margin-left: 10px; color: #9aa4b8; font-size: 13px;
             white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  pre {{ margin: 0; padding: 18px 20px; color: #d7dceb; font-size: 14px;
         line-height: 1.55; white-space: pre-wrap; word-break: break-word; }}
</style></head>
<body><div class="ventana">
  <div class="barra">
    <span class="punto" style="background:#ff5f57"></span>
    <span class="punto" style="background:#febc2e"></span>
    <span class="punto" style="background:#28c840"></span>
    <span class="titulo">{titulo}</span>
  </div>
  <pre>{cuerpo}</pre>
</div></body></html>
"""


def localizar_navegador(explicito: str | None = None) -> str:
    """Devuelve la ruta de un navegador basado en Chromium, o aborta."""
    if explicito:
        if not Path(explicito).is_file():
            raise SystemExit(f"no existe el navegador indicado: {explicito}")
        return explicito
    for ruta in CANDIDATOS:
        if Path(ruta).is_file():
            return ruta
    for nombre in EN_PATH:
        encontrado = shutil.which(nombre)
        if encontrado:
            return encontrado
    raise SystemExit("no se encontró Edge ni Chrome. Indica la ruta con --navegador.")


def capturar(
    navegador: str,
    objetivo: str,
    salida: Path,
    ancho: int,
    alto: int,
    espera_ms: int,
) -> Path:
    """Fotografía ``objetivo`` (URL o ``file://``) en ``salida``."""
    salida.parent.mkdir(parents=True, exist_ok=True)
    # El navegador resuelve --screenshot contra SU directorio de trabajo, no
    # contra el nuestro: una ruta relativa acaba en "no se encuentra la ruta".
    salida = salida.resolve()
    argv = [
        navegador,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        # Sin esto, una aplicación que pinta después de `load` (Streamlit, que
        # recibe su contenido por websocket, o cualquier gráfico de Vega) sale
        # en blanco: el navegador fotografía antes de que el compositor haya
        # dibujado. Con el flag, espera a que todas las etapas terminen.
        "--run-all-compositor-stages-before-draw",
        f"--window-size={ancho},{alto}",
        f"--virtual-time-budget={espera_ms}",
        f"--screenshot={salida}",
        objetivo,
    ]
    completado = subprocess.run(argv, capture_output=True, text=True, timeout=180)
    if not salida.is_file():
        raise SystemExit(
            f"la captura falló (código {completado.returncode}):\n"
            f"{completado.stderr.strip()[:600]}"
        )
    return salida


def renderizar_texto(texto: str, titulo: str) -> Path:
    """Escribe un HTML temporal con ``texto`` dentro de una ventana de terminal."""
    documento = PLANTILLA_TERMINAL.format(
        titulo=html.escape(titulo), cuerpo=html.escape(texto.rstrip())
    )
    temporal = Path(tempfile.mkdtemp(prefix="evidencia-")) / "terminal.html"
    temporal.write_text(documento, encoding="utf-8")
    return temporal


def alto_estimado(texto: str) -> int:
    """Altura de ventana suficiente para que no se corte la salida."""
    lineas = texto.rstrip().count("\n") + 1
    return max(320, min(4000, 120 + lineas * 22))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="capture_evidence.py",
        description="Captura evidencia visual (interfaz web o salida de comando).",
    )
    parser.add_argument("--navegador", help="Ruta a Edge o Chrome si no se detecta.")
    sub = parser.add_subparsers(dest="modo", required=True)

    web = sub.add_parser("url", help="Captura una interfaz web.")
    web.add_argument("objetivo", help="URL a capturar.")
    web.add_argument("--salida", required=True, type=Path)
    web.add_argument("--ancho", type=int, default=1600)
    web.add_argument("--alto", type=int, default=1200)
    web.add_argument(
        "--espera",
        type=int,
        default=4000,
        help="Milisegundos de tiempo virtual antes de fotografiar (default 4000).",
    )

    texto = sub.add_parser("texto", help="Captura la salida de un comando.")
    texto.add_argument(
        "fichero",
        nargs="?",
        help="Fichero con la salida; si se omite, se lee de la entrada estándar.",
    )
    texto.add_argument("--salida", required=True, type=Path)
    texto.add_argument("--titulo", default="terminal", help="Comando que la produjo.")
    texto.add_argument("--ancho", type=int, default=1100)

    args = parser.parse_args(argv)
    navegador = localizar_navegador(args.navegador)

    if args.modo == "url":
        destino = capturar(
            navegador, args.objetivo, args.salida, args.ancho, args.alto, args.espera
        )
    else:
        contenido = (
            Path(args.fichero).read_text(encoding="utf-8", errors="replace")
            if args.fichero
            else sys.stdin.read()
        )
        if not contenido.strip():
            raise SystemExit("no hay texto que capturar")
        html_temporal = renderizar_texto(contenido, args.titulo)
        destino = capturar(
            navegador,
            html_temporal.as_uri(),
            args.salida,
            args.ancho,
            alto_estimado(contenido),
            1500,
        )

    print(f"captura escrita en {destino} ({destino.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
