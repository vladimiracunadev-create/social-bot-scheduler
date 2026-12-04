# 🧪 Integración con dbt

> **Caso cubierto:** **10 — Java (Spring Boot) → n8n → Kotlin (Ktor) + PostgreSQL 16**.
>
> **Qué es:** la capa que responde *"¿me puedo fiar de estos datos?"*, que es
> una pregunta anterior a *"¿cómo se ven?"*. Su producto no es un gráfico sino
> tablas derivadas versionadas y **pruebas de calidad que fallan** cuando los
> datos dejan de cumplir lo que se afirma de ellos.

---

## Tabla de contenidos

1. [Qué hace y qué no hace](#1-qué-hace-y-qué-no-hace)
2. [Por qué el caso 10 y por qué dbt](#2-por-qué-el-caso-10-y-por-qué-dbt)
3. [Fundamentos y terminología](#3-fundamentos-y-terminología)
4. [Arquitectura](#4-arquitectura)
5. [Dónde escribe, y cómo se deshace](#5-dónde-escribe-y-cómo-se-deshace)
6. [Instalación y ejecución](#6-instalación-y-ejecución)
7. [Los modelos, explicados](#7-los-modelos-explicados)
8. [Las pruebas de calidad, explicadas](#8-las-pruebas-de-calidad-explicadas)
9. [Seguridad](#9-seguridad)
10. [Rendimiento y recursos](#10-rendimiento-y-recursos)
11. [Comparación con Power BI y con Streamlit](#11-comparación-con-power-bi-y-con-streamlit)
12. [Pruebas y estado de verificación](#12-pruebas-y-estado-de-verificación)
13. [Limitaciones](#13-limitaciones)
14. [Costos y licencias](#14-costos-y-licencias)
15. [Resolución de errores](#15-resolución-de-errores)
16. [Fuentes oficiales](#16-fuentes-oficiales)

---

## 1. Qué hace y qué no hace

**Hace:**

- Declara `public.social_posts` del caso 10 como **fuente de solo lectura**.
- Construye una capa de *staging* (vistas) que limpia y tipa esos datos.
- Construye dos *marts* (tablas) listos para cualquier herramienta de BI.
- Ejecuta **doce pruebas de calidad** sobre origen y derivados, y **falla** la
  ejecución cuando alguna no se cumple.
- Documenta cada columna en el propio proyecto, de modo que la documentación
  no puede desincronizarse del modelo.

**No hace:**

- No modifica `public.social_posts` ni ninguna otra cosa del caso 10.
- No añade ningún servicio al `docker-compose.yml` ni a ningún perfil.
- No dibuja gráficos: eso es trabajo de la herramienta que consuma los marts.

---

## 2. Por qué el caso 10 y por qué dbt

### Por qué el caso 10

| Condición que pide dbt | El caso 10 la cumple |
| :--- | :--- |
| Un motor relacional con esquemas | PostgreSQL 16 |
| Datos con historia (no un estado momentáneo) | `social_posts` acumula con `created_at` |
| Dos relojes distintos que comparar | `scheduled_at` lo pone el **emisor**, `created_at` el **receptor** |
| Espacio para escribir sin molestar | Un esquema nuevo junto a `public` |

Esa tercera fila es la decisiva: el caso 10 es el único del laboratorio donde
**dos sistemas distintos escriben dos marcas temporales de la misma
publicación**. Ahí es donde una capa de calidad de datos tiene algo real que
comprobar y una capa de visualización no.

### Por qué dbt y no SQL suelto

Las vistas y las tablas se pueden crear con un `.sql` y un `psql`. Lo que dbt
añade, y es justo lo que falta en un script:

1. **Orden de dependencias automático.** `ref()` construye el grafo; nadie
   mantiene a mano el orden de ejecución.
2. **Pruebas como parte del despliegue.** `dbt build` corre modelo → pruebas →
   siguiente modelo, y **se detiene** si una prueba falla. Una tabla que
   incumple su contrato no llega a publicarse.
3. **Documentación junto al modelo.** La descripción de cada columna vive en el
   mismo fichero que su prueba; no hay un documento aparte que se quede viejo.
4. **Las filas culpables se guardan.** `store_failures` deja en un esquema
   aparte exactamente qué filas rompieron cada prueba.

---

## 3. Fundamentos y terminología

| Término | Qué significa |
| :--- | :--- |
| **Fuente (`source`)** | Una tabla que dbt **lee y nunca escribe**. Se declara en `sources.yml`. |
| **Modelo** | Un `SELECT` en un `.sql` que dbt materializa como vista o tabla. |
| **`ref()`** | Referencia a otro modelo. Construye el grafo de dependencias. |
| **Materialización** | Cómo se persiste un modelo: `view` (no copia datos) o `table` (sí). |
| **Staging** | Capa de limpieza: una lectura tipada y normalizada del origen. |
| **Mart** | Capa de producto: tablas con el grano que consume la BI. |
| **Grano** | Qué representa **una fila** de un modelo. |
| **Prueba genérica** | `unique`, `not_null`, `accepted_values`, `relationships`: se declaran en YAML. |
| **Prueba singular** | Una consulta SQL escrita a mano; **pasa si devuelve cero filas**. |
| **`dbt build`** | Ejecuta modelos y pruebas en orden de dependencias. |

---

## 4. Arquitectura

```
┌───────────────────────────────────┐
│ Caso 10 (sin cambios)             │
│  receptor Ktor → PostgreSQL 16    │
│  esquema `public`                 │
│    └── social_posts               │  ← declarada como SOURCE (solo lectura)
└──────────────┬────────────────────┘
               │  SELECT
               ▼
┌───────────────────────────────────┐
│ staging  (VISTAS)                 │
│  stg_case10_posts                 │  canal normalizado, fecha tipada,
└──────────────┬────────────────────┘  columnas derivadas
               │  ref()
               ▼
┌───────────────────────────────────┐
│ marts  (TABLAS)                   │
│  dim_channel      fct_posts_daily │  esquema `analytics_case10`
└──────────────┬────────────────────┘
               │
               ▼
      cualquier herramienta de BI
```

El contenedor que ejecuta dbt es **temporal**: `docker run --rm` unido a la red
del proyecto, que desaparece al terminar.

---

## 5. Dónde escribe, y cómo se deshace

Esta es la pregunta importante de cualquier herramienta que **escribe**, así
que se responde explícitamente:

| Objeto | Esquema | Lo toca dbt |
| :--- | :--- | :---: |
| `social_posts` | `public` | **No** (es *source*) |
| `stg_case10_posts` | `analytics_case10` | Sí (vista) |
| `dim_channel`, `fct_posts_daily` | `analytics_case10` | Sí (tablas) |
| Filas que rompen una prueba | `analytics_case10_fallos` | Sí |

Deshacer todo lo que esta capa ha hecho:

```sql
DROP SCHEMA analytics_case10 CASCADE;
DROP SCHEMA analytics_case10_fallos CASCADE;
```

Después de eso, la base del caso 10 queda exactamente como estaba.

---

## 6. Instalación y ejecución

### Vía recomendada: contenedor temporal

```powershell
docker-compose --profile case10 up -d
./analytics/dbt/run_dbt.ps1
```

`db-postgres-10` **no publica su puerto** en el anfitrión, y publicarlo
cambiaría la superficie de red del caso. Por eso dbt se ejecuta en un
contenedor unido a la red del proyecto, donde el nombre `db-postgres-10`
resuelve. `docker run --rm` lo borra al terminar.

### Vía alternativa: dbt instalado localmente

```powershell
pip install "dbt-postgres>=1.9,<2.0"
$env:DBT_PG_HOST = "localhost"; $env:DBT_PG_PORT = "5432"
dbt build --project-dir analytics/dbt --profiles-dir analytics/dbt
```

Requiere que el puerto esté accesible desde el anfitrión, cosa que el
laboratorio no hace por defecto.

### Órdenes útiles

```powershell
./analytics/dbt/run_dbt.ps1 build               # modelos + pruebas (lo normal)
./analytics/dbt/run_dbt.ps1 test                # sólo las pruebas
./analytics/dbt/run_dbt.ps1 "source freshness"  # ¿sigue llegando tráfico?
```

---

## 7. Los modelos, explicados

### `stg_case10_posts` (vista)

Lectura limpia del origen. Cuatro decisiones, cada una con su motivo:

- **Normaliza el canal** a minúsculas y sin espacios: sin eso, `Twitter`,
  `twitter ` y `TWITTER` serían tres canales en cualquier recuento.
- **Etiqueta el canal ausente** como `(sin canal)`: un valor vacío desaparece
  de los agrupamientos y se lleva sus filas con él.
- **Tipa `scheduled_at`** con el macro `safe_timestamp`. PostgreSQL no tiene
  `TRY_CAST`: un `::timestamptz` sobre una cadena mala **aborta la consulta
  entera**. El macro comprueba la forma con una expresión regular y convierte
  sólo lo que la cumple; lo demás da `NULL`.
- **No toca el texto.** Truncar es cosa de la capa de exportación.

Es una **vista** a propósito: la capa de limpieza no debe duplicar el almacén
del caso.

### `dim_channel` (tabla)

Una fila por canal: volumen, ventana temporal, porcentaje de programados y la
regla de **canal activo** (`última publicación ≥ hoy − 7 días`).

Por qué una dimensión y no un `GROUP BY` en cada informe: porque esa regla debe
estar escrita **una vez**. Repetida en cada herramienta es como dos informes
acaban diciendo cosas distintas sobre lo mismo.

### `fct_posts_daily` (tabla)

Grano: **un día y un canal**. Con ese grano, una BI puede sumar por día, por
canal o por ambos sin volver al detalle.

El calendario se rellena sin huecos: un día sin publicaciones aparece con cero.
Es la misma decisión que toma la capa de Streamlit, tomada aquí **una sola vez
para todas las herramientas** que consuman el mart.

Incluye `posts_repetidos` = publicaciones que repiten un cuerpo ya visto ese día
en ese canal. El `ON CONFLICT (id)` del receptor deduplica por identificador,
no por contenido, así que un emisor que reintenta con un identificador nuevo
entra dos veces y sólo este indicador lo ve.

### El macro `safe_timestamp`

Acepta ISO-8601 (`2026-12-05T09:00:00`, con o sin zona o milisegundos) y
**rechaza a propósito** los formatos regionales (`05/12/2026`): aceptarlos
obligaría a adivinar si el primer número es el día o el mes, y una analítica
que adivina es peor que una que marca el dato como ilegible.

---

## 8. Las pruebas de calidad, explicadas

### Pruebas genéricas (declaradas en YAML)

| Prueba | Dónde | Qué detecta |
| :--- | :--- | :--- |
| `unique` + `not_null` sobre `id` | **en la fuente** | Identificadores repetidos o vacíos **en el origen**, no tres pasos más abajo. |
| `not_null` sobre `text`, `channel`, `created_at` | fuente y staging | Columnas obligatorias que llegan vacías. |
| `unique` sobre `(día, canal)` | `fct_posts_daily` | Que la rejilla del calendario no haya duplicado filas. |
| `relationships` canal → `dim_channel` | `fct_posts_daily` | Un canal en el hecho que no existe en la dimensión. |
| `accepted_values` sobre `esta_activo` | `dim_channel` | Un booleano que dejó de serlo. |
| `freshness` sobre `created_at` | fuente | Avisa (no rompe) si el caso lleva más de 24 h sin recibir tráfico. |

Declarar `unique` y `not_null` **en la fuente** es la decisión que más valor
aporta: si el emisor empieza a mandar identificadores repetidos, la ejecución
falla señalando el origen y no una tabla derivada.

### Pruebas singulares (SQL escrito a mano)

Una prueba singular **pasa cuando devuelve cero filas**: lo que se escribe es la
consulta que busca los contraejemplos.

**`assert_no_empty_text`** — publicaciones con el cuerpo vacío. La validación
del receptor exige `text` no nulo ni en blanco, pero esa comprobación vive en el
código del caso; esta prueba la verifica sobre los datos persistidos.

**`assert_scheduled_after_created`** — programaciones anteriores a la
recepción, con un minuto de tolerancia. `scheduled_at` lo declara el **emisor**
y `created_at` lo sella el **receptor**: si la primera queda por detrás, hay
relojes desalineados, reenvíos de publicaciones antiguas, o una zona horaria
distinta de la que alguien cree. Ninguna de las tres la detecta una
comprobación de tipos: hace falta comparar dos columnas que vienen de dos
relojes distintos.

**`assert_daily_totals_match_detail`** — conciliación. El hecho diario debe
sumar exactamente lo mismo que el detalle del que sale. Esta prueba existe
porque la rejilla `días × canales` tiene un modo de fallo silencioso: si el
`LEFT JOIN` se duplica, los totales se inflan y **nadie lo nota**, porque la
tabla sigue teniendo buena pinta y las cifras siguen siendo plausibles.

> **Esto es lo que justifica dbt en la matriz:** ni Power BI ni Streamlit
> pueden *fallar un despliegue* porque dos cifras no cuadren.

---

## 9. Seguridad

| Riesgo | Control |
| :--- | :--- |
| Escribir en la tabla del caso | Se declara como `source`; dbt materializa modelos, y una fuente no lo es. |
| Credenciales en el repositorio | `profiles.yml` sólo lee variables de entorno, con valores por defecto que son los del laboratorio local. |
| Contraseña visible en la tabla de procesos | Se pasa con `docker run -e NOMBRE=$valor` desde el entorno del script, nunca en el `argv` de dbt. |
| Dependencias externas de dbt | **Ninguna**: no hay `packages.yml`. Las pruebas que normalmente vendrían de `dbt_utils` están escritas a mano. |
| Servicio permanente expuesto | No hay: el contenedor es `--rm`. |

---

## 10. Rendimiento y recursos

| Concepto | Medida |
| :--- | :--- |
| Servicios añadidos al compose | **0** |
| RAM en reposo | **0** (no hay proceso entre ejecuciones) |
| RAM durante una ejecución | ~250 MB del contenedor temporal |
| Imagen de dbt en disco | ~450 MB, **compartida** entre ejecuciones y borrable |
| Escritura en la base del caso | Dos esquemas nuevos; `public` intacto |

**Escalabilidad.** Las vistas de staging no copian datos, así que crecen a coste
cero. Los marts se reconstruyen enteros en cada ejecución: con millones de filas
habría que pasarlos a materialización incremental, que dbt soporta sin cambiar
el resto del proyecto.

---

## 11. Comparación con Power BI y con Streamlit

| Aspecto | Power BI (09, 13, 16) | Streamlit + Polars (04, 12) | **dbt (10)** |
| :--- | :--- | :--- | :--- |
| Qué produce | Un informe | Una aplicación | **Tablas y un veredicto de calidad** |
| Dónde corre el cálculo | En la herramienta | En el anfitrión | **En la base de datos** |
| ¿Escribe en el caso? | No | No | **Sí, en un esquema aparte** |
| ¿Puede fallar un despliegue? | No | No | **Sí: una prueba que falla lo detiene** |
| Público | Analista de negocio | Quien desarrolla | Quien hace ingeniería de datos |
| Artefacto versionable | No (binario) | Sí | Sí |
| Documentación del modelo | Aparte | En el código | **En el mismo fichero que las pruebas** |

Las tres capas son complementarias, no alternativas: dbt prepara y certifica, y
Power BI o Streamlit presentan.

---

## 12. Pruebas y estado de verificación

Verificado el 2026-12-04 contra el caso 10 levantado (PostgreSQL 16, Docker
29.10.1), con 20 órdenes enviadas por `POST /webhook`.

### 12.1 La ejecución en verde

`dbt build` ejecuta 1 vista, 2 tablas y 27 pruebas: **30 de 30 en verde**.

![dbt build en verde](images/dbt/01-dbt-build-verde.png)

### 12.2 Los marts resultantes

![Marts producidos por dbt](images/dbt/03-marts-resultantes.png)

Tres cosas que se leen en esas dos tablas y que justifican la capa:

| Lo que se ve | Por qué importa |
| :--- | :--- |
| `twitter` tiene 8 publicaciones | Se enviaron como `twitter` **y** `Twitter ` (con mayúscula y espacio). La normalización del staging las unió; sin ella serían dos canales. |
| `linkedin` tiene 6 | Lo mismo con `LINKEDIN` y `linkedin`. |
| `(sin canal)` tiene 3 | Las publicaciones con el canal vacío **se ven** en vez de desaparecer del agrupamiento. |
| `posts_repetidos = 1` en twitter | Los dos envíos con el mismo cuerpo e identificador distinto (`ord-9001`, `ord-9002`). El `ON CONFLICT (id)` del receptor no los dedujo; este indicador sí. |

### 12.3 La ejecución que **falla**, que es la demostración

Con una orden cuya `scheduled_at` era anterior a su `created_at` —plantada a
propósito—, `dbt build` **se detiene** y no publica los marts:

![dbt detiene el despliegue](images/dbt/02-dbt-build-falla.png)

`PASS=13 ERROR=1 SKIP=16`: las trece pruebas sobre la fuente y el staging
pasaron, la prueba de relojes falló, y los dieciséis trabajos que dependían de
ella **se saltaron**. Los marts quedaron sin reconstruir, con sus datos
anteriores intactos.

La fila culpable queda guardada:

```text
    id    | channel |          created_at           |      scheduled_at      |          desfase
----------+---------+-------------------------------+------------------------+---------------------------
 ord-2007 | twitter | 2026-12-04 01:31:22.541425+00 | 2020-01-01 00:00:00+00 | 2529 days 01:31:22.541425
```

**Esto es lo que ninguna de las otras capas puede hacer.** Power BI habría
dibujado la fila. Streamlit la habría contado. dbt se niega a publicar una
tabla construida sobre ella, y dice exactamente cuál es.

### 12.4 Estado

| Qué | Estado |
| :--- | :--- |
| 27 pruebas de calidad contra PostgreSQL real | 🟢 Real |
| Las dos rutas (verde y fallo) ejercitadas | 🟢 Real |
| `dbt parse` sin base de datos | 🟢 Real |
| Casos 03 y 14 (también PostgreSQL) | ⚪ Pendiente, por decisión: ver §13 |

---

## 13. Limitaciones

1. **Un solo caso.** El proyecto cubre el caso 10. El 03 y el 14 también usan
   PostgreSQL y podrían añadirse, pero cada uno necesita su fuente y sus
   pruebas: copiar el modelo no aportaría nada.
2. **Escribe en la base del caso.** Es inherente a dbt. Se acota a dos esquemas
   propios y se documenta cómo deshacerlo (§5), pero no es una capa de solo
   lectura como las demás.
3. **Materialización completa.** Los marts se reconstruyen enteros en cada
   ejecución. Con volúmenes grandes habría que pasar a incremental.
4. **Sin `dbt docs serve`.** La documentación navegable de dbt exige levantar un
   servidor; aquí se prefiere este documento, que no requiere nada.
5. **El contenedor necesita la red del proyecto.** Si el caso 10 no está
   levantado, no hay red a la que unirse y `run_dbt.ps1` falla con un mensaje
   claro.

---

## 14. Costos y licencias

| Componente | Licencia | Coste |
| :--- | :--- | :--- |
| dbt-core | Apache 2.0 | Gratuito |
| dbt-postgres | Apache 2.0 | Gratuito |
| dbt Cloud | Comercial | **No se usa** |

Todo lo de esta integración es dbt-core, que corre en local. No hay cuenta, ni
servicio en la nube, ni límite de filas.

---

## 15. Resolución de errores

| Síntoma | Causa | Solución |
| :--- | :--- | :--- |
| `could not translate host name "db-postgres-10"` | El caso 10 no está levantado o el contenedor no está en la red del proyecto | `docker-compose --profile case10 up -d` |
| `network social-bot-scheduler_bot-network not found` | La red aún no existe | Levanta cualquier caso primero |
| `password authentication failed` | `CASE10_DB_PASSWORD` no coincide con la del compose | Exporta la misma variable que usa `docker-compose.yml` |
| Una prueba falla y no se sabe por qué | Es el comportamiento correcto | Mira las filas en `analytics_case10_fallos` |
| `relation "social_posts" does not exist` | El receptor Ktor aún no arrancó y no creó la tabla | Espera a que `social-bot-dest-ktor-10` esté sano |

---

## 16. Fuentes oficiales

- dbt — <https://docs.getdbt.com/>
- Pruebas en dbt — <https://docs.getdbt.com/docs/build/data-tests>
- Fuentes y *freshness* — <https://docs.getdbt.com/docs/build/sources>
- PostgreSQL, conversión de tipos — <https://www.postgresql.org/docs/16/sql-expressions.html>

---

## Documentos relacionados

- [INTEGRATIONS_MATRIX.md](INTEGRATIONS_MATRIX.md) — qué herramienta va en qué caso y por qué.
- [STREAMLIT_INTEGRATION.md](STREAMLIT_INTEGRATION.md) — la capa de analítica interactiva.
- [POWER_BI_INTEGRATION.md](POWER_BI_INTEGRATION.md) — el patrón de referencia.
