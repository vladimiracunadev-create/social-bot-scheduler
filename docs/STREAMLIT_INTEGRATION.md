# 📈 Integración con Streamlit y Polars

> **Casos cubiertos:** **04 — Node.js → n8n → FastAPI + SQLite** y
> **12 — Python → n8n → FastAPI RAG + pgvector**.
>
> **Qué es:** una aplicación analítica que se abre, se mira y se cierra, sin
> servidor de BI, sin contenedor adicional y sin tocar los casos.
>
> Los dos casos comparten herramienta pero **no problema**: el 04 analiza
> publicaciones; el 12 analiza la **calidad de una recuperación vectorial**,
> que es algo que ninguna herramienta de BI de esta matriz calcula.

---

## Tabla de contenidos

1. [Qué hace y qué no hace esta integración](#1-qué-hace-y-qué-no-hace-esta-integración)
2. [Por qué el caso 04 y por qué estas dos herramientas](#2-por-qué-el-caso-04-y-por-qué-estas-dos-herramientas)
3. [Fundamentos y terminología](#3-fundamentos-y-terminología)
4. [Arquitectura](#4-arquitectura)
5. [Requisitos e instalación](#5-requisitos-e-instalación)
6. [Paso a paso: de cero a la aplicación](#6-paso-a-paso-de-cero-a-la-aplicación)
7. [La aplicación, pantalla por pantalla](#7-la-aplicación-pantalla-por-pantalla)
8. [Los indicadores, explicados](#8-los-indicadores-explicados)
9. [Seguridad](#9-seguridad)
10. [Rendimiento, recursos y escalabilidad](#10-rendimiento-recursos-y-escalabilidad)
11. [Comparación con Power BI y con otras alternativas](#11-comparación-con-power-bi-y-con-otras-alternativas)
12. [Pruebas y estado de verificación](#12-pruebas-y-estado-de-verificación)
13. [Limitaciones](#13-limitaciones)
14. [Costos y licencias](#14-costos-y-licencias)
15. [Resolución de errores](#15-resolución-de-errores)
16. [Fuentes oficiales](#16-fuentes-oficiales)

---

## 1. Qué hace y qué no hace esta integración

**Hace:**

- Lee, **en solo lectura**, la tabla `social_posts` de la SQLite embebida del
  receptor del caso 04.
- Escribe una exportación auditable: un CSV con la forma de un contrato y un
  `manifest.json` con el SHA-256 y el número de filas.
- Calcula cinco indicadores con **Polars**, cada uno con su prueba.
- Presenta esos indicadores en una aplicación **Streamlit** que se lanza con una
  sola orden y no deja nada corriendo al cerrarse.

**No hace:**

- No modifica el caso 04: ni su código, ni su esquema, ni sus rutas HTTP, ni su
  puerto, ni su workflow de n8n.
- No añade ningún servicio al `docker-compose.yml` ni al perfil `full`.
- No sustituye a Power BI: resuelve un problema distinto (§11).

---

## 2. Por qué el caso 04 y por qué estas dos herramientas

### Por qué el caso 04

El caso 04 es el único del laboratorio cuya persistencia es **un fichero dentro
del receptor**. Eso lo convierte en el peor candidato posible para una
herramienta de BI y en el mejor para esta capa:

| Obstáculo del caso 04 | Qué implica |
| :--- | :--- |
| No publica puerto de base de datos | No hay nada a lo que conectar un driver de BI. |
| No tiene credenciales de BD | No hay conexión que configurar, pero tampoco que reutilizar. |
| Ninguna ruta HTTP devuelve las filas | `/logs` sirve el fichero de log, no la tabla. |
| 128 MB de límite de memoria | Cualquier servicio analítico pesaría más que el caso entero. |

Una BI tradicional exigiría publicar el puerto, crear un usuario o montar un
servicio intermedio: las tres cosas **cambiarían el caso**. Un proceso local que
lee y se va, no.

### Por qué Polars

1. **Arranque.** La aplicación se abre y se cierra constantemente; importar
   Polars cuesta una fracción de lo que cuesta pandas.
2. **Tipos explícitos.** El esquema se declara al leer, así que una columna que
   cambia de tipo falla **al cargar** y no en mitad de una agregación.
3. **Expresiones.** Las agregaciones se escriben como expresiones componibles,
   lo que hace que cada indicador quepa en una función corta y probable.

### Por qué Streamlit

Porque convierte un módulo de Python en una aplicación web **sin pedir nada a
cambio**: ni un servidor que administrar, ni un formato binario, ni una licencia.
La aplicación es un `.py` que vive en el repositorio y se revisa como cualquier
otro código.

---

## 3. Fundamentos y terminología

| Término | Qué significa aquí |
| :--- | :--- |
| **Contrato de dataset** | El acuerdo sobre el nombre, el orden, el tipo y el grano de las columnas que salen del caso. La aplicación se ata al contrato, no a la tabla. |
| **Grano** | Qué representa **una fila**. En `case04_posts`: una publicación recibida por el receptor. |
| **Exportación** | La carpeta con el CSV y su `manifest.json`. Es el producto auditable de la lectura. |
| **Manifiesto** | JSON con la capa, la versión de contrato, el origen, y el SHA-256 y el número de filas de cada fichero. |
| **Redacción** | Las reglas que impiden que una columna de credenciales llegue a una exportación. |
| **DataFrame** | La tabla en memoria de Polars. |
| **Expresión** | En Polars, una operación diferida sobre columnas (`pl.col("x").mean()`) que la librería ejecuta cuando toca. |

---

## 4. Arquitectura

```
┌───────────────────────────┐
│ Caso 04 (sin cambios)     │
│  receptor FastAPI         │
│  └── /app/social_bot.db   │  SQLite, sin puerto, sin credenciales
└──────────┬────────────────┘
           │  docker exec … python  (modo ro, consulta por entorno)
           ▼
┌───────────────────────────┐
│ Case04SQLiteSource        │  adaptador de solo lectura, paginado
└──────────┬────────────────┘
           │  filas → scrub_row() → forma del contrato
           ▼
┌───────────────────────────┐
│ analytics/common          │  redacción · escritura · manifiesto
└──────────┬────────────────┘
           ▼
   analytics/streamlit/exports/case04/
     case04_posts.csv  +  manifest.json
           │
           ▼
┌───────────────────────────┐      ┌──────────────────────────┐
│ metrics.py (Polars)       │ ───► │ app.py (Streamlit)       │
│  cinco indicadores        │      │  sólo presentación       │
│  cada uno con su prueba   │      │                          │
└───────────────────────────┘      └──────────────────────────┘
```

### Por qué `docker exec python` y no un driver

SQLite no tiene servidor: su "driver" es la librería que abre el fichero. Desde
el anfitrión ese fichero no existe (vive en la capa de escritura del
contenedor), y montarlo como volumen **cambiaría el compose del caso**. La vía
que no toca nada es ejecutar dentro del contenedor el intérprete que ya está
ahí, cuyo módulo `sqlite3` es parte de la biblioteca estándar.

Hay tres cierres para que esa ejecución no pueda escribir:

1. `assert_read_only()` rechaza cualquier sentencia que no sea un único `SELECT`.
2. La conexión se abre como `file:/app/social_bot.db?mode=ro`: SQLite no permite
   escritura ni crea el fichero.
3. La consulta viaja en una variable de entorno pasada con `docker exec -e NOMBRE`
   (sin valor), de modo que no aparece en la tabla de procesos del anfitrión.

---

## 5. Requisitos e instalación

| Requisito | Versión | Para qué |
| :--- | :--- | :--- |
| Python | 3.11 o superior | Todo |
| `polars` | ≥ 1.0 | Cálculo de los indicadores |
| `streamlit` | ≥ 1.35 | La aplicación |
| Docker | cualquiera | **Sólo** para leer datos reales; con `--sample` no hace falta |

```powershell
pip install -r analytics/streamlit/requirements.txt
```

> Estas dependencias **no** entran en `requirements.txt` del repositorio: son de
> esta capa y sólo las necesita quien quiera abrir la aplicación. El CI instala
> únicamente `polars`, que es lo que necesita para ejecutar las pruebas de los
> indicadores.

---

## 6. Paso a paso: de cero a la aplicación

### 6.1 Ver qué datasets existen

```powershell
python -m analytics.streamlit.cli datasets
```

Imprime el contrato completo: grano, descripción, y cada columna con su tipo y
su significado.

### 6.2 Probarlo sin levantar nada (datos sintéticos)

```powershell
python -m analytics.streamlit.cli export --caso 04 --sample
streamlit run analytics/streamlit/app.py
```

Los datos sintéticos de `sample_data.py` están construidos para que **cada
indicador tenga algo que enseñar**: tres canales con volúmenes distintos, un
canal vacío, un día sin actividad y un reintento con el mismo texto.

### 6.3 Leer el caso 04 de verdad

```powershell
docker-compose --profile case04 up -d
```

Genera algo de tráfico (el emisor del caso, el workflow de n8n, o directamente):

```powershell
curl -X POST http://localhost:8084/webhook -H "Content-Type: application/json" -d '{\"id\":\"post-1\",\"text\":\"hola\",\"channel\":\"twitter\",\"scheduled_at\":\"2026-12-04T09:00:00\"}'
```

Y exporta:

```powershell
python -m analytics.streamlit.cli export --caso 04
streamlit run analytics/streamlit/app.py
```

### 6.4 Comprobar que la exportación es coherente

```powershell
python -m analytics.streamlit.cli validate analytics/streamlit/exports/case04
```

Verifica la capa, la versión de contrato, el SHA-256 de cada fichero, el número
de filas, la cabecera contra el contrato y la ausencia de columnas prohibidas.

### 6.5 Apagar sin dejar rastro

```powershell
python hub.py clean
```

La exportación sobrevive al apagado: los CSV siguen en `exports/`, así que la
aplicación se puede volver a abrir con el laboratorio apagado.

---

## 7. La aplicación, pantalla por pantalla

### 7.1 Con datos reales del caso 04

Esta captura es la aplicación leyendo la SQLite del receptor con el caso
levantado. La cabecera lo dice: *origen `docker exec social-bot-dest-fastapi
python (sqlite3 sobre /app/social_bot.db)`*. Son **26 publicaciones reales**
enviadas por `/webhook`.

![Aplicación Streamlit del caso 04 con datos reales](images/streamlit/01-app-caso04-datos-reales.png)

Qué se ve, de arriba abajo:

- **Procedencia.** Origen y fecha de exportación, leídos del manifiesto. Nunca
  hay duda de si lo que se mira son datos reales o de ejemplo.
- **Cuatro cifras.** 26 publicaciones, 5 canales distintos, 88,5 % con fecha
  programada, 1 día cubierto.
- **Reparto por canal.** `mastodon` 7 (26,9 %), y `(sin canal)` con 5: las
  publicaciones cuyo canal llegó vacío **se ven**, en vez de desaparecer.
- **Serie diaria.** Un solo día, porque el receptor sella `created_at` con
  `CURRENT_TIMESTAMP` y todas las publicaciones de prueba entraron en la misma
  sesión. Es la lectura honesta de estos datos, no un fallo (§7.2 muestra la
  serie con varios días).
- **Longitud por canal.** `mastodon` tiene media 58,4 con mínimo 42 y máximo 65:
  la dispersión delata que ese canal recibió dos plantillas distintas.
- **Reintentos.** 5 cuerpos repetidos con identificadores distintos, incluidos
  los dos `post-retry-r1` / `post-retry-r2` que se enviaron a propósito.

### 7.2 Con datos sintéticos

El mismo código leyendo `sample_data.py`, que se puede ejecutar **sin levantar
nada**. Aquí la serie diaria sí cubre cuatro días, y se aprecia lo que explica
§8: el 3 de marzo no hubo publicaciones y la línea **baja a cero** en vez de
unir los días con actividad.

![Aplicación Streamlit del caso 04 con datos sintéticos](images/streamlit/02-app-caso04-datos-sinteticos.png)

---

## 8. Los indicadores, explicados

Todos viven en `analytics/streamlit/metrics.py` y todos tienen prueba en
`tests/streamlit/test_metrics.py`.

### `summarise` — cifras de cabecera

Volumen, canales distintos, publicaciones con fecha programada y ventana
temporal cubierta. El porcentaje de programadas se redondea a un decimal y vale
`0.0` cuando no hay filas, en vez de dividir por cero.

### `posts_por_canal` — reparto y cuota

Agrupa por canal y calcula la cuota **sobre el total de filas exportadas**. Las
publicaciones cuyo canal llegó vacío o sólo con espacios se agrupan bajo la
etiqueta `(sin canal)` en lugar de desaparecer: un canal nulo que se esfuma en
el `GROUP BY` es exactamente el tipo de dato que hace cuadrar un informe que no
cuadra.

### `posts_por_dia` — serie diaria sin huecos

Construye el calendario completo entre el primer y el último día y hace un
`join` por la izquierda, rellenando a cero. Una serie que sólo une los días con
actividad dibuja una línea continua y hace creer que no hubo pausas. Las marcas
temporales ilegibles dan nulo y se descartan, de modo que un formato inesperado
se ve como un hueco en vez de tumbar el informe.

### `longitud_del_texto` — estadísticos por canal

Media, mínimo y máximo de la longitud del cuerpo **en caracteres**, no en bytes:
con acentos y emoji las dos cifras divergen y la útil es la primera. Para qué
sirve: en este laboratorio el texto lo compone el emisor, así que una longitud
media muy distinta entre canales suele delatar una plantilla rota o un truncado
inesperado.

### `duplicados_de_texto` — reintentos del emisor

Este es el indicador que justifica la integración. El receptor del caso 04 usa
`INSERT OR REPLACE` sobre el `id`, así que **un reenvío con el mismo
identificador no duplica**. Un mismo texto con identificadores distintos sí
entra dos veces, y eso es la huella de un emisor que reintentó generando un
identificador nuevo. Es un fallo de integración que ninguna cifra de volumen
deja ver, y que se detecta leyendo los datos, no los logs.

---

## 8.bis Caso 12 — analítica de recuperación sin evaluaciones etiquetadas

### El problema

La forma habitual de evaluar un RAG es tener un conjunto de consultas con sus
respuestas correctas y medir *recall@k* o *MRR*. Este laboratorio **no tiene
nada de eso**, y fingir que lo tiene sería el peor resultado posible: cifras con
nombre de métrica estándar calculadas sobre datos que no la soportan.

Lo que sí se puede medir sin una sola etiqueta es la **estructura del corpus y
de sus vectores**, que es donde aparecen los problemas de un RAG antes de que
nadie escriba una consulta.

### Qué se exporta, y por qué no el vector

El caso 12 guarda un `vector(256)` junto a cada documento. Ese vector **no se
exporta**: en texto ocupa unos 2 000 caracteres —la redacción lo truncaría a 500
dejándolo inservible— y sacarlo entero convertiría una exportación analítica en
un volcado del índice. Lo que se exporta son los **resultados de consultarlo**,
calculados por pgvector, que es quien sabe hacerlo:

| Dataset | Grano | Qué permite |
| :--- | :--- | :--- |
| `case12_posts` | un documento indexado | Contexto: qué hay en el corpus. |
| `case12_neighbors` | un vecino de un documento, con su rango | Redundancia, aislamiento y separabilidad. |
| `case12_embedding_stats` | la forma del vector de un documento | Colisiones del *hashing* y documentos dominados por una palabra. |

La consulta de vecinos usa `CROSS JOIN LATERAL ... LIMIT 5`, que acota el
trabajo a los cinco más próximos por documento. Sin ese `LATERAL`, un corpus de
50 000 documentos generaría 2 500 millones de pares.

### Los cuatro indicadores

**1. Redundancia** — pares de documentos cuya similitud coseno supera 0,95.
*Por qué importa:* si la recuperación devuelve cinco variantes de lo mismo, el
contexto que llega al modelo tiene una sola idea repetida cinco veces. Cada par
se cuenta **una sola vez**: sin esa normalización, A↔B saldría doble.

**2. Aislamiento** — documentos cuyo vecino *más* próximo está por debajo de
0,30. *Por qué importa:* una recuperación no los devolverá nunca salvo que la
consulta los nombre casi literalmente.

**3. Separabilidad** — `similitud(1º) − similitud(2º)` por documento. *Por qué
importa:* un margen nulo significa que el orden entre los dos primeros
resultados lo decide el desempate del motor, no la similitud, de modo que dos
ejecuciones pueden devolverlos en orden distinto sin que nada haya cambiado.

**4. Forma del vector** — dimensiones ocupadas, componente mayor y norma. *Por
qué importa:* el caso 12 usa un *embedding* por hashing (cada palabra suma 1 en
`md5(palabra) mod 256`), así que un `max_component` alto significa que una sola
palabra domina el documento.

> **Honestidad sobre `colisiones_estimadas`.** `tokens − non_zero_dims` es una
> **cota superior** del número de colisiones del hash: también crece cuando el
> texto repite palabras, y el dato exportado no permite separar ambos efectos.
> Por eso se llama estimación y no medida. Decirlo es parte del indicador.

### Lo que encontró en la ejecución real

Con 12 documentos indexados a propósito para tener algo que mirar:

![Página de analítica de recuperación del caso 12](images/streamlit/04-caso12-recuperacion.png)

| Hallazgo | Dato | Lectura |
| :--- | :--- | :--- |
| `doc-09` y `doc-10` tienen similitud **1,0** | `"incidencia"` y `"incidencia incidencia incidencia incidencia"` | Un vector normalizado hace **idénticos** un texto y su repetición. Para el RAG son el mismo documento, y ocupan dos huecos de los cinco que devuelve. |
| El trío de marketing, por encima de 0,95 | `doc-01`, `doc-02`, `doc-03` | Tres redacciones de la misma frase: redundancia real del corpus. |
| `doc-12` aislado con 0,086 | su vecino más próximo | Ninguna consulta lo alcanzará si no lo nombra. |
| `doc-05` y `doc-12` con margen **0** | 1º y 2º empatados | El orden de sus resultados no significa nada. |
| `doc-10`: 4 palabras, **1** dimensión | `colisiones_estimadas = 3` | Aquí la causa es la repetición, no una colisión del hash: justo lo que advierte la nota anterior. |
| Cobertura dimensional media: **3,0 %** | 7,8 de 256 dimensiones | El *embedding* por hashing deja el 97 % del espacio sin usar. |

Ninguna de estas seis lecturas necesita una etiqueta, y las seis son
accionables. Eso es lo que esta capa aporta sobre el caso 12.

### La portada

La aplicación es multipágina: una portada con el estado de cada exportación y
una página por caso.

![Portada con el estado de las exportaciones](images/streamlit/05-portada-exportaciones.png)

---

## 9. Seguridad

| Riesgo | Control |
| :--- | :--- |
| Escribir en el caso por accidente | `assert_read_only()` + conexión SQLite en `mode=ro`. Dos barreras independientes. |
| Filtrar credenciales en la exportación | Las reglas de redacción de `analytics.common` validan el contrato al construirlo y limpian cada fila. |
| Exponer la consulta en la tabla de procesos | Se pasa por entorno con `docker exec -e NOMBRE`, sin valor en `argv`. |
| Exportación manipulada | `validate` compara el SHA-256 y el número de filas contra el manifiesto. |
| Texto libre sin acotar | Las columnas de texto se truncan a 500 caracteres: una exportación de BI es un indicador, no una copia del payload. |
| Exponer la aplicación en red | Streamlit escucha en `localhost` por defecto. **No** la publiques sin un proxy autenticado. |

---

## 10. Rendimiento, recursos y escalabilidad

Medición real en la máquina de desarrollo (Windows 11, Docker 29.10.1):

| Concepto | Medida |
| :--- | :--- |
| Contenedores añadidos por esta capa | **0** |
| RAM añadida con el laboratorio en marcha | **0** (el proceso de Streamlit vive en el anfitrión) |
| RAM del proceso de Streamlit | ~120 MB mientras está abierto, **0 al cerrarlo** |
| Exportación del caso 04 | véase §12 |
| Techo de filas por exportación | 50 000 (`--max-filas`), paginado de 5 000 en 5 000 |

**Escalabilidad.** El cuello de botella es la lectura paginada por `docker exec`:
cada página es una invocación de proceso. Para tablas de millones de filas, la
vía correcta sería copiar el fichero con `docker cp` y leerlo en local. Con los
volúmenes de este laboratorio (decenas a miles de filas), la paginación sobra.

---

## 11. Comparación con Power BI y con otras alternativas

| Aspecto | Power BI (09, 13, 16) | Streamlit + Polars (04) |
| :--- | :--- | :--- |
| Artefacto | `.pbix` binario | Código Python versionable |
| Dónde se ejecuta | Power BI Desktop (Windows) | Cualquier Python 3.11+ |
| Modelo de datos | Esquema en estrella conformado | Tablas planas, sin modelo |
| Lenguaje de cálculo | DAX, dentro de la herramienta | Polars, en código revisable |
| **Métricas probadas en CI** | **No** | **Sí** |
| Revisión en un *pull request* | Imposible (binario) | Diff normal |
| Público objetivo | Analista de negocio | Quien desarrolla o integra |
| Coste en reposo | Ninguno | Ninguno |
| Interactividad para el usuario final | Alta (segmentadores, drill-through) | La que programes |

**La diferencia decisiva** es la fila en negrita: como el cálculo es código, las
cifras que muestra la aplicación están probadas. Una medida DAX dentro de un
`.pbix` no puede estarlo, y por eso esta capa no es "otro dashboard" sino otra
categoría de herramienta.

### Alternativas evaluadas para este caso

| Alternativa | Por qué no |
| :--- | :--- |
| Publicar el fichero SQLite por un volumen | Cambiaría el `docker-compose.yml` del caso. |
| Añadir una ruta `/posts` al receptor | Cambiaría la API del caso 04. |
| Metabase sobre SQLite | Metabase soporta SQLite, pero exige un contenedor permanente de ~1 GB para un caso cuyo límite es 128 MB. |
| pandas en vez de Polars | Válido, pero más lento de importar y sin esquema obligatorio al leer. |
| Jupyter en vez de Streamlit | Un cuaderno no es una aplicación: exige al lector ejecutar celdas en orden. |

---

## 12. Pruebas y estado de verificación

| Qué | Dónde | Estado |
| :--- | :--- | :--- |
| Indicadores (20 pruebas) | `tests/streamlit/test_metrics.py` | 🟢 Real |
| Adaptador, contratos y CLI (23 pruebas) | `tests/streamlit/test_source_and_cli.py` | 🟢 Real |
| Capa común (28 pruebas) | `tests/common/test_common_layer.py` | 🟢 Real |
| Indicadores de recuperación (22 pruebas) | `tests/streamlit/test_metrics_rag.py` | 🟢 Real |
| Lectura del motor del caso 04 levantado | ver §12.1 | 🟢 Real |
| Lectura de pgvector del caso 12 levantado | ver §12.1 | 🟢 Real |

Las pruebas no tocan Docker ni SQLite: el ejecutor de comandos está sustituido
por un doble, de modo que la suite corre en CI en segundos.

### 12.1 Evidencia de la ejecución real

Procedimiento ejecutado el 2026-12-04 sobre Windows 11 y Docker 29.10.1:

1. `docker-compose --profile case04 up -d` — receptor en marcha (HTTP 200 en
   `http://localhost:8084/`).
2. 26 publicaciones enviadas por `POST /webhook`, incluidas dos con el mismo
   cuerpo e identificadores distintos.
3. `export --caso 04` leyó **26 filas** de la SQLite embebida por `docker exec`.
4. `validate` confirmó la coherencia con los contratos (capa, versión,
   checksums, filas, cabecera y ausencia de columnas prohibidas).
5. 71 pruebas de esta capa y de la capa común, en verde.

![Exportación real, validación y pruebas](images/streamlit/03-cli-exportacion-y-pruebas.png)

Para el caso 12, el mismo procedimiento con `docker-compose --profile case12 up -d`,
12 documentos indexados por `POST /webhook` y tres datasets exportados desde
pgvector (12 + 60 + 12 filas):

![Exportación real del caso 12](images/streamlit/06-caso12-cli.png)

### 12.2 Consumo medido

| Momento | Contenedores activos | RAM (suma de activos) | Disco del proyecto |
| :--- | :---: | :---: | :---: |
| Caso 04 levantado | 3 | véase `python hub.py consumo` | — |
| Capa Streamlit añadida | **+0** | **+0** en Docker (~120 MB en el anfitrión) | +4 KB de exportación |
| Tras `python hub.py clean` | 0 | 0 | La exportación **sobrevive** |

La última fila es la que importa: los CSV exportados siguen en
`analytics/streamlit/exports/`, así que la aplicación se puede abrir con el
laboratorio apagado.

---

## 13. Limitaciones

1. **Dos casos.** `SUPPORTED_CASES` declara `04` y `12`. Añadir otro exige un
   contrato y un adaptador nuevos, no cambiar los existentes.
2. **Lectura por `docker exec`.** Requiere Docker en el anfitrión y el caso
   levantado. Sin eso, queda `--sample`.
3. **Sin actualización en vivo.** La aplicación lee una exportación; para ver
   datos nuevos hay que volver a exportar. Es deliberado: así lo que se mira es
   siempre algo validable.
4. **Texto truncado a 500 caracteres.** Suficiente para analítica, insuficiente
   si lo que se quiere es leer las publicaciones completas.
5. **Sin autenticación.** Streamlit en `localhost` y sin usuarios. No es una
   herramienta para publicar.
6. **El caso 12 no mide `recall` ni `MRR`.** No puede: no hay evaluaciones
   etiquetadas. Mide la estructura del corpus, que es lo que los datos
   soportan. Cualquier cifra con nombre de métrica estándar sería inventada.
7. **`colisiones_estimadas` es una cota superior**, no una medida (§8.bis).
8. **Los vecinos se exportan hasta el rango 5.** Analizar más allá exige
   cambiar `TOP_K` en el adaptador y volver a exportar.

---

## 14. Costos y licencias

| Componente | Licencia | Coste |
| :--- | :--- | :--- |
| Streamlit | Apache 2.0 | Gratuito |
| Polars | MIT | Gratuito |
| Esta capa | La del repositorio | Gratuito |

No hay servicio en la nube, ni cuenta, ni límite de filas, ni licencia por
usuario. Es la diferencia más visible frente a Power BI, Tableau y Qlik.

---

## 15. Resolución de errores

| Síntoma | Causa | Solución |
| :--- | :--- | :--- |
| `No hay ninguna exportación todavía` | Nunca se ejecutó `export` | `python -m analytics.streamlit.cli export --sample` |
| `el contenedor 'social-bot-dest-fastapi' no está en marcha` | El caso 04 está apagado | `docker-compose --profile case04 up -d` |
| `ModuleNotFoundError: No module named 'analytics'` | Se lanzó `app.py` con `python` en vez de `streamlit run` | Usa `streamlit run analytics/streamlit/app.py` |
| `las columnas [...] no coinciden con el contrato` | La exportación es de otra versión | Vuelve a exportar |
| `checksum distinto` al validar | El CSV se editó a mano | Vuelve a exportar; no edites las exportaciones |
| `el lector del caso 04 emitió una línea que no es JSON` | La imagen del receptor cambió de intérprete | Revisa que `python` siga disponible en el contenedor |

---

## 16. Fuentes oficiales

- Streamlit — <https://docs.streamlit.io/>
- Polars — <https://docs.pola.rs/>
- SQLite, URI de conexión y `mode=ro` — <https://www.sqlite.org/uri.html>
- Docker `exec` — <https://docs.docker.com/reference/cli/docker/container/exec/>

---

## Documentos relacionados

- [INTEGRATIONS_MATRIX.md](INTEGRATIONS_MATRIX.md) — qué herramienta va en qué caso y por qué.
- [POWER_BI_INTEGRATION.md](POWER_BI_INTEGRATION.md) — el patrón de referencia.
- [DOCKER_RESOURCES.md](DOCKER_RESOURCES.md) — consumo y limpieza segura.
