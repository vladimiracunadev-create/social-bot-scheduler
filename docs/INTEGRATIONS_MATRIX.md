# 🧩 Matriz de integraciones tecnológicas transversales

> **Qué es este documento.** El mapa que decide **qué herramienta analítica se
> incorpora a qué caso existente y por qué**. Es el paso previo a escribir
> código: sin él, la tentación es añadir un dashboard a cada caso porque
> técnicamente se puede, y el resultado serían veinte dashboards idénticos que
> no demuestran nada.
>
> **Regla estructural del repositorio:** no se crean casos numerados nuevos. La
> matriz de 20 casos es fija. La expansión es **horizontal**: capas que
> consumen las fuentes existentes sin alterarlas, igual que ya hace
> [Power BI](POWER_BI_INTEGRATION.md).

---

## Tabla de contenidos

1. [El patrón: qué se copia de Power BI y qué no](#1-el-patrón-qué-se-copia-de-power-bi-y-qué-no)
2. [Casos intocables](#2-casos-intocables)
3. [Criterios de selección](#3-criterios-de-selección)
4. [Matriz caso ↔ herramienta](#4-matriz-caso--herramienta)
5. [Matriz inversa: herramienta ↔ casos](#5-matriz-inversa-herramienta--casos)
6. [Herramientas evaluadas y descartadas](#6-herramientas-evaluadas-y-descartadas)
7. [Arquitectura transversal](#7-arquitectura-transversal)
8. [Estado de implementación](#8-estado-de-implementación)

---

## 1. El patrón: qué se copia de Power BI y qué no

La integración de Power BI (casos 09, 13 y 16) dejó una arquitectura de cinco
capas que **sí** se reutiliza:

```
motor del caso  →  adaptador de solo lectura  →  redacción  →  contrato tipado  →  herramienta
   (vivo)            (paginado, docker exec)      (columnas      (nombre, orden,     (externa u
                                                   prohibidas)    tipo, grano)        opcional)
```

Lo que se reutiliza literalmente, importándolo —no copiándolo:

| Pieza | Módulo canónico | Por qué se reutiliza |
| :--- | :--- | :--- |
| Reglas de redacción | `analytics/powerbi/redaction.py` | La lista de columnas prohibidas (hashes, tokens, credenciales) no depende de la herramienta de destino. |
| Guardia de solo lectura | `analytics/powerbi/transport.py` | `assert_read_only()` es la garantía de que una capa analítica no puede escribir en un caso. |
| Escritura y manifiesto | `analytics/powerbi/writer.py` | CSV reproducible + `manifest.json` con SHA-256 y conteo de filas: lo que hace auditable cualquier exportación. |
| Forma del contrato | `analytics/powerbi/contracts.py` | `DatasetContract`/`Column` describen un dataset con nombre, orden y tipo estables. |

Lo que **no** se repite:

- **El `.pbix` y el DAX.** Son específicos de Power BI. Cada herramienta nueva
  trae su propio artefacto (un modelo dbt, una app Streamlit, un JSON de
  dashboard de Grafana, un HTML con ECharts).
- **El modelo en estrella conformado.** `dim_case`/`fact_events` existe porque
  Power BI necesita un esquema en estrella para sus medidas. Una serie temporal
  en Grafana o un grafo en Cytoscape no se benefician de él y no lo usan.
- **La elección de tecnología.** Power BI es el **patrón de integración**, no
  la respuesta. Repetir Power BI en veinte casos sería el fracaso del ejercicio.

---

## 2. Casos intocables

| Caso | Motor | Estado | Motivo |
| :---: | :--- | :--- | :--- |
| **09** | DuckDB | ✅ Resuelto con Power BI | Caso de referencia de la integración analítica y de su documentación. No se modifica. |
| **13** | ClickHouse | ✅ Resuelto con Power BI | Ya cuenta con adaptador, contratos, exportación y `.pbix`. No se modifica. |
| **16** | TimescaleDB | ✅ Resuelto con Power BI | Ídem. No se modifica. |
| **19** | XTDB | 🚧 Planificado (`status: planned`) | El caso todavía no existe end-to-end: una capa analítica sobre él sería documentación sin sustento. |

Los tres primeros son la prueba de que el patrón funciona; tocarlos para
"mejorarlos" pondría en riesgo lo único ya verificado. El 19 queda fuera hasta
que el caso esté implementado.

Esto tiene una consecuencia práctica sobre el reparto de herramientas: **el
único TimescaleDB del laboratorio es el del caso 16**, así que Apache Superset
—cuyo encaje natural es PostgreSQL + TimescaleDB— se implementa sobre
PostgreSQL (caso 03) y su valor en hypertables se documenta sin ocupar el 16.

---

## 3. Criterios de selección

Una herramienta entra en un caso solo si cumple **los cinco**:

1. **Capacidad nueva comprobable.** Aporta algo que el caso no podía hacer, y se
   puede demostrar ejecutándolo (no solo describiéndolo).
2. **Problema distinto.** No es "otro dashboard": resuelve una necesidad
   diferente a la que ya cubre Power BI o otra capa del laboratorio.
3. **Afinidad real con el motor.** Hay un conector oficial, un driver
   compatible o una exportación documentada. No se inventan conectores.
4. **Coste de recursos aceptable.** Preferencia por ejecución local, procesos
   temporales y exportaciones sobre contenedores permanentes. Nada entra en el
   perfil `full` por obligación.
5. **Cero cambios en el caso.** Emisores, receptores, workflows n8n,
   persistencia, rutas HTTP, puertos y contratos existentes se conservan.

---

## 4. Matriz caso ↔ herramienta

| Caso | Stack | Motor | Herramienta incorporada | Problema distinto que resuelve | Ejecución |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **01** | Python → PHP | MySQL 8 | **Metabase** + modelado SQL | BI de autoservicio en SQL **sobre el motor vivo**, sin paso de exportación: preguntas ad-hoc de quien no programa. | Contenedor opcional y aislado |
| **02** | Python → Go | MariaDB 10.11 | **Metabase** (conector verificado) + modelado SQL | Comprobar que el conector MySQL de Metabase sirve a MariaDB, y documentar dónde divergen. | Contenedor opcional |
| **03** | Go → Node.js | PostgreSQL 15 | **Apache Superset** + pgModeler | SQL Lab con filtros y series temporales guardadas como activos versionables; comparativa frente a Power BI. | Contenedor opcional |
| **04** | Node.js → FastAPI | SQLite (embebida) | **Streamlit + Polars** | Análisis interactivo **sin ningún contenedor**: la BD es un fichero y Polars la lee en memoria. | Local, proceso temporal |
| **05** | Laravel → React | MongoDB 6 | **Apache ECharts** | Visualización web embebida en el receptor, alimentada por su propia API: documentos agregados, no tablas. | Estático, sin servicio nuevo |
| **06** | Go → Symfony | Redis 7 | **Grafana** (reutilizado) | Observabilidad de estructuras efímeras: distinguir **métrica técnica** (memoria, hits) de **indicador de negocio** (publicaciones en cola). | Grafana existente |
| **07** | Rust → Ruby | Cassandra 4.1 | **Tableau** (dataset exportado) | BI empresarial sobre un motor **sin conector nativo**: el contrato de datos es la integración. | Externa (licencia) |
| **08** | C# → Flask | SQL Server 2022 | **SSMS** + modelado | Administración y modelado relacional, **no** BI: una categoría distinta de herramienta. | Externa |
| **09** | Python → Gateway | DuckDB | *Power BI* ✅ | — (referencia, no se modifica) | — |
| **10** | Java → Kotlin | PostgreSQL 16 | **dbt** + **Metabase** | Transformación versionada con **pruebas de calidad de datos** (`not_null`, `unique`, `accepted_values`): calidad analítica, no visualización. | Local (dbt-core) |
| **11** | Elixir → Erlang | Mnesia (BEAM) | **Plotly** | Análisis gráfico interactivo de un almacén que vive **dentro del runtime**, sin puerto SQL. | Estático / notebook |
| **12** | Python → RAG | pgvector 16 | **Streamlit + Polars** | Análisis de **recuperación**: distribución de similitudes, solapamiento de chunks. Sin asumir evaluaciones etiquetadas. | Local, proceso temporal |
| **13** | Node+Kafka → Go | ClickHouse 24 | *Power BI* ✅ | — (referencia, no se modifica) | — |
| **14** | Next.js → Supabase | PostgreSQL | **Looker Studio** | BI **en la nube** sin exponer la base: exportación compatible (CSV / Sheets / BigQuery) y credenciales fuera del código. | Externa (SaaS) |
| **15** | gRPC Go → Python | CockroachDB 24 | **Tableau** (export + wire-compat) | BI sobre SQL **distribuido**: qué se gana y qué se rompe frente a un PostgreSQL de un solo nodo. | Externa (licencia) |
| **16** | GraphQL → Hasura | TimescaleDB | *Power BI* ✅ | — (referencia, no se modifica) | — |
| **17** | Rust MQTT → Node | InfluxDB 1.8 | **Grafana** (reutilizado) | Telemetría IoT: dashboards de series temporales con la agregación en el motor, no en el cliente. | Grafana existente |
| **18** | Zig → Crystal | Neo4j 5 | **Cytoscape.js** | Exploración de **grafos**: ninguna herramienta de BI de esta matriz representa relaciones navegables. | Estático |
| **19** | F# → Clojure | XTDB | 🚧 pendiente | El caso está planificado, no implementado. | — |
| **20** | Swift → Dart | Firestore (emulador) | **Apache ECharts** | Visualización de colecciones documentales del emulador vía API del receptor. | Estático |

### Por qué estas asignaciones y no otras

- **Metabase en 01/02/10 y no en 03.** Metabase brilla donde hay un esquema
  relacional estable y usuarios que preguntan en SQL. Poner también Superset en
  esos casos sería redundante; Superset va al 03 para poder **comparar las dos
  BI de código abierto** sobre motores equivalentes.
- **Streamlit en 04 y 12, con objetivos distintos.** En el 04 demuestra
  analítica de coste cero (SQLite + Polars, sin contenedor). En el 12 demuestra
  algo que ninguna BI hace: inspeccionar la calidad de una **recuperación
  vectorial**.
- **Grafana reutilizado, nunca duplicado.** Los casos 06 y 17 añaden
  *datasources* y dashboards al Grafana que ya existe en el perfil
  `observability`. Un Grafana por caso sería un desperdicio de 512 MB por caso.
- **Tres librerías de visualización, una por caso.** ECharts (web), Plotly
  (análisis interactivo) y Cytoscape.js (grafos) se reparten según la forma del
  dato, y **no se instalan las tres en ningún caso**.
- **Herramientas externas sin Docker.** Tableau, Looker Studio, SSMS y los
  modeladores son aplicaciones de escritorio o SaaS. Intentar meterlas en un
  contenedor sería un error técnico; su integración es el **contrato de datos**
  más la documentación de licencia y conectividad.

---

## 5. Matriz inversa: herramienta ↔ casos

| Herramienta | Casos | Categoría | Infraestructura |
| :--- | :---: | :--- | :--- |
| Power BI | 09, 13, 16 | BI de escritorio | Externa (ya integrada) |
| Metabase | 01, 02, 10 | BI de autoservicio | 1 contenedor opcional, compartido entre los tres |
| Apache Superset | 03 | BI / exploración SQL | 1 contenedor opcional |
| dbt | 10 | Transformación y calidad | Local (`dbt-core`), sin contenedor |
| Streamlit + Polars | 04, 12 | Analítica interactiva | Local, proceso temporal |
| Grafana | 06, 17 | Observabilidad | Reutiliza el Grafana existente |
| Apache ECharts | 05, 20 | Visualización web | Estática |
| Plotly | 11 | Análisis gráfico | Estática / notebook |
| Cytoscape.js | 18 | Exploración de grafos | Estática |
| Tableau | 07, 15 | BI empresarial | Externa (licencia) |
| Looker Studio | 14 | BI en la nube | Externa (SaaS) |
| Modelado/administración SQL | 01, 02, 03, 08, 10 | Modelado y DBA | Externa (escritorio) |

Una tecnología sirve a varios casos **sin replicar su infraestructura**: el
contenedor de Metabase es uno, y se le añade una conexión por caso.

---

## 6. Herramientas evaluadas y descartadas

Se evaluaron y **no** se implementan, con el motivo explícito:

| Herramienta | Encaje teórico | Por qué se descarta |
| :--- | :--- | :--- |
| **Qlik Sense** | BI empresarial sobre 01/03/10 | Solapa funcionalmente con Power BI y Tableau sin aportar una capacidad distinta. Licencia propietaria y sin modo verificable sin cuenta. |
| **Microsoft Fabric** | Lakehouse sobre los exports | Requiere tenant de Azure con capacidad asignada: ninguna demostración sería reproducible por quien clone el repositorio. |
| **Azure Data Factory** | ELT de los exports a la nube | Mismo problema de tenant, y el laboratorio ya demuestra ELT local con dbt. |
| **Apache Airflow** | Orquestar las exportaciones | El laboratorio **ya tiene un orquestador**: n8n. Añadir Airflow duplicaría la responsabilidad central del repositorio, que es precisamente lo que la regla 6 prohíbe. |
| **Apache NiFi** | Ingesta por flujos | Ídem que Airflow, con ~2 GB de RAM añadidos. |
| **Airbyte** | Replicación motor → almacén | Requiere varios contenedores permanentes (servidor, worker, temporal, BD propia) para replicar lo que un adaptador de 150 líneas ya hace de forma auditable. |
| **Amazon QuickSight** | BI en la nube sobre 14 | Looker Studio cubre la misma categoría (BI SaaS) con una vía de conexión gratuita y verificable. |

El criterio común: **si una herramienta no puede demostrarse de forma
reproducible por alguien que clone el repositorio, o duplica una
responsabilidad existente, no entra.**

---

## 7. Arquitectura transversal

```
analytics/
├── common/          # reexporta las piezas reutilizables de la capa Power BI
├── powerbi/        # existente: casos 09, 13, 16 — no se modifica
├── metabase/        # casos 01, 02, 10
├── superset/        # caso 03
├── dbt/             # caso 10
├── streamlit/       # casos 04, 12
├── grafana/         # casos 06, 17 (datasources + dashboards del Grafana existente)
├── visualizations/  # casos 05, 11, 18, 20 (ECharts, Plotly, Cytoscape.js)
├── tableau/         # casos 07, 15 (contratos + exportación)
├── looker_studio/   # caso 14 (exportación + conexión documentada)
└── modeling/        # casos 01, 02, 03, 08, 10 (DDL, diagramas, scripts)
```

Reglas que cumple cada módulo nuevo:

1. **Declara explícitamente sus casos compatibles** en una constante, igual que
   `SUPPORTED_CASES` en Power BI.
2. **Importa** redacción, transporte y escritura desde `analytics.common`; no
   reimplementa ninguna de las tres.
3. **No crea carpetas vacías.** Una carpeta de esta lista existe en el
   repositorio solo cuando hay implementación y pruebas detrás.
4. **No altera el caso.** Las lecturas son `SELECT` validados por
   `assert_read_only()`; las escrituras van a `analytics/<tool>/exports/`.

---

## 8. Estado de implementación

Leyenda de verificación, igual que en la documentación de Power BI:

- 🟢 **Probado con tecnología real** — se ejecutó contra el motor del caso levantado.
- 🟡 **Probado con datos sintéticos** — lógica verificada sin levantar el motor.
- 🔵 **Verificado parcialmente** — parte del camino comprobado.
- ⚪ **Pendiente por licencia / credenciales / recursos**.

| Caso | Herramienta | Estado | Verificación |
| :---: | :--- | :--- | :--- |
| 09, 13, 16 | Power BI | ✅ Completo | 🟢 Real (ver [POWER_BI_INTEGRATION.md](POWER_BI_INTEGRATION.md)) |
| — | Guardia de recursos Docker | ✅ Completo | 🟢 Real |
| — | `analytics/common` | ✅ Completo | 🟢 Real |
| **04** | **Streamlit + Polars** | **✅ Completo** | 🟢 Real (ver [STREAMLIT_INTEGRATION.md](STREAMLIT_INTEGRATION.md)) |
| **12** | **Streamlit + Polars** | **✅ Completo** | 🟢 Real (ver [STREAMLIT_INTEGRATION.md](STREAMLIT_INTEGRATION.md)) |
| **01** | **Metabase** | **✅ Completo** | 🟢 Real (ver [METABASE_INTEGRATION.md](METABASE_INTEGRATION.md)) |
| **02** | **Metabase** | **✅ Completo** | 🟢 Real (ver [METABASE_INTEGRATION.md](METABASE_INTEGRATION.md)) |
| 10 | Metabase | 🚧 Pendiente | — |
| 03 | Apache Superset | 🚧 Pendiente | — |
| **10** | **dbt** | **✅ Completo** | 🟢 Real (ver [DBT_INTEGRATION.md](DBT_INTEGRATION.md)) |
| 06, 17 | Grafana | 🚧 Pendiente | — |
| 05, 20 | Apache ECharts | 🚧 Pendiente | — |
| 11 | Plotly | 🚧 Pendiente | — |
| 18 | Cytoscape.js | 🚧 Pendiente | — |
| 07, 15 | Tableau | 🚧 Pendiente | — |
| 14 | Looker Studio | 🚧 Pendiente | — |
| 01, 02, 03, 08, 10 | Modelado SQL | 🚧 Pendiente | — |

Esta tabla es el **registro de funcionalidades implementadas y pendientes**: se
actualiza al cerrar cada caso, nunca por adelantado. Una integración que solo
tiene documentación y datos de ejemplo **no** se declara completa.

---

## Documentos relacionados

- [POWER_BI_INTEGRATION.md](POWER_BI_INTEGRATION.md) — el patrón de referencia.
- [STREAMLIT_INTEGRATION.md](STREAMLIT_INTEGRATION.md) — analítica interactiva de los casos 04 y 12.
- [DBT_INTEGRATION.md](DBT_INTEGRATION.md) — transformación y calidad de datos del caso 10.
- [METABASE_INTEGRATION.md](METABASE_INTEGRATION.md) — BI de autoservicio sobre los casos 01 y 02.
- [DOCKER_RESOURCES.md](DOCKER_RESOURCES.md) — consumo y limpieza segura.
- [CASES_INDEX.md](CASES_INDEX.md) — los 20 casos de la matriz.
- [LIMITATIONS.md](LIMITATIONS.md) — límites conocidos del laboratorio.
