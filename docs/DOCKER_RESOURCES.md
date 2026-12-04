# 🐳 Análisis de Recursos Docker (Total vs. Actual)

> [!CAUTION]
> **`make nuke` fue retirado.** Ejecutaba `docker system prune -a -f --volumes`,
> que **no distingue este proyecto de los demás del computador**: borraba
> imágenes, volúmenes y caché de cualquier otro proyecto Docker de la máquina.
> Toda la limpieza pasa ahora por un guardia acotado al proyecto. Lee
> [Limpieza segura](#-limpieza-segura-y-liberación-de-recursos) antes de borrar nada.

### 🧰 Los cuatro comandos que necesitas

| Comando | Qué hace | ¿Borra datos? |
| :--- | :--- | :---: |
| `python hub.py consumo` | Mide disco y memoria **de este proyecto** | No |
| `python scripts/docker_guard.py estado` | Lista contenedores, volúmenes y redes del proyecto | No |
| `python hub.py clean` | Elimina contenedores y redes del proyecto | **No** |
| `python hub.py clean --volumenes --si-quiero-borrar-datos` | Además borra los volúmenes del proyecto | **Sí** |

Este documento detalla el consumo de recursos (Disco y RAM) del proyecto **Social Bot Scheduler**.
 Se ha ajustado para reflejar la diferencia entre el estado actual de tu entorno y el potencial total del repositorio para que reclutadores y novatos tomen decisiones informadas.

## 🏁 Estado del Entorno Docker

> [!WARNING]
> Tu entorno actual puede estar "incompleto" si solo has descargado algunos servicios. Para ejecutar el laboratorio completo, debes considerar el **Tamaño Real Total**.

### 🧹 Gestión de Recursos y Limpieza
Dada la alta demanda técnica de este repositorio (múltiples bases de datos simultáneas), es vital saber cómo liberar recursos:
- Consulta el [Reporte de Recursos Docker](DOCKER_REPORT.md) para ver el uso real de imágenes, volúmenes y caché de build.
- Usa `make clean` o `python hub.py clean` para la limpieza ordinaria: elimina los
  contenedores y las redes **de este proyecto** y **conserva los volúmenes y las imágenes**.
- Para borrar datos o imágenes hay comandos aparte que exigen autorización explícita
  (`--si-quiero-borrar-datos`). Ver [Limpieza segura](#-limpieza-segura-y-liberación-de-recursos).
- **Nunca** ejecutes `docker system prune -a --volumes` en una máquina con otros
  proyectos Docker: borra sus imágenes y volúmenes sin preguntar.

Este documento detalla el consumo de recursos (Disco y RAM) del proyecto **Social Bot Scheduler**. Se ha ajustado para reflejar la diferencia entre el estado actual de tu entorno y el potencial total del repositorio para que reclutadores y novatos tomen decisiones informadas.

## 🏁 Estado del Entorno Docker

> [!WARNING]
> Tu entorno actual puede estar "incompleto" si solo has descargado algunos servicios. Para ejecutar el laboratorio completo, debes considerar el **Tamaño Real Total**.

| Escenario | Almacenamiento (Disco) | RAM Sugerida | Notas |
|-----------|------------------------|--------------|-------|
| **Estado Parcial** | Variable (~600 MB - 1 GB) | 4 GB | Solo servicios básicos o un caso individual. |
| **Núcleo (9 casos)** | **~8.0 GB** | **16 GB** | Los servicios del núcleo, sus bases de datos externas, 1 gateway con DuckDB y observabilidad. La matriz completa de 19 casos añade más motores (Kafka, ClickHouse, CockroachDB, Neo4j, TimescaleDB, etc.) — ver la tabla de RAM **medida por caso** más abajo. |

---

## 🏗️ Desglose Exhaustivo de Almacenamiento (Potential)

Si decides hacer un `docker-compose --profile full pull`, este es el impacto en disco:

### 🖼️ Imágenes (Total: ~6.8 GB)
| Categoría | Imágenes | Tamaño Est. |
|-----------|----------|-------------|
| **Orquestación** | n8n (v2.7.5) | 580 MB |
| **Bases de Datos Pesadas** | MSSQL (2022) + Cassandra (4.1) | 2.8 GB |
| **Bases de Datos Medias** | MySQL, MariaDB, MongoDB, Postgres | 2.0 GB |
| **Observabilidad** | Prometheus, Grafana, cAdvisor | 650 MB |
| **Microservicios (Destinos)** | PHP, Alpine, Node, Python, Ruby, Go | 800 MB |

### 💾 Volúmenes y Persistencia (Total: ~1.2 GB)
- **Caché de Construcción**: ~500 MB (Capas intermedias de Dockerfiles personalizados).
- **Datos de DBs**: ~550 MB (Espacio reservado para persistencia de los motores externos del núcleo y DuckDB embebida).
- **Configuración**: ~200 MB (Logs, n8n workflows, grafana dashboards).

---

## 📊 Consumo de RAM por Caso (Activación Selectiva)

> [!TIP]
> Cada caso se levanta con `docker-compose --profile caseXX up -d`. Las cifras incluyen el **núcleo siempre activo** (`n8n` 1 GB + `master-dashboard` 128 MB ≈ **1.13 GB**). Si ya tienes el núcleo arriba, súmale solo la columna *Δ Caso*.

| Caso | Receptor | Δ Receptor | Base de Datos | Δ DB | **Δ Caso** | **Total con núcleo** | Categoría |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **01** | PHP | 128 MB | MySQL | 512 MB | **640 MB** | ~1.75 GB | 🟢 Ligero |
| **02** | Go | 64 MB | MariaDB | 256 MB | **320 MB** | ~1.45 GB | 🟢 Ligero |
| **03** | Node.js | 128 MB | PostgreSQL | 256 MB | **384 MB** | ~1.5 GB | 🟢 Ligero |
| **04** | FastAPI | 128 MB | SQLite (embebida) | 0 MB | **128 MB** | ~1.25 GB | 🟢 Ligero |
| **05** | React + Node | 128 MB | MongoDB | 256 MB | **384 MB** | ~1.5 GB | 🟢 Ligero |
| **06** | Symfony | 128 MB | Redis | 64 MB | **192 MB** | ~1.3 GB | 🟢 Ligero |
| **07** | Ruby | 128 MB | Cassandra | **2 GB** | **2.13 GB** | ~3.25 GB | 🔴 Pesado |
| **08** | Flask | 128 MB | SQL Server | **2 GB** | **2.13 GB** | ~3.25 GB | 🔴 Pesado |
| **09** | FastAPI Gateway | 256 MB | DuckDB (embebida) | 0 MB | **256 MB** | ~1.4 GB | 🟢 Ligero |
| **10** | Kotlin/Ktor (JVM) | 512 MB | PostgreSQL 16 | 256 MB | **768 MB** | ~2.15 GB | 🟡 Medio |
| **11** | Erlang/Cowboy | 256 MB | Mnesia (embebida) | 0 MB | **256 MB** | ~1.4 GB | 🟢 Ligero |
| **12** | FastAPI RAG | 256 MB | pgvector | 256 MB | **512 MB** | ~1.65 GB | 🟢 Ligero |
| **13** | Go consumer | 128 MB | Kafka + ClickHouse | ~2 GB | **~1.6 GB** | ~2.75 GB | 🟡 Medio |
| **14** | Node receiver + PostgREST | 192 MB | Postgres | 256 MB | **448 MB** | ~1.6 GB | 🟢 Ligero |
| **15** | Go gRPC + Python | 256 MB | CockroachDB | 512 MB | **768 MB** | ~2.0 GB | 🟡 Medio |
| **16** | Hasura + receiver | 448 MB | TimescaleDB | 512 MB | **960 MB** | ~1.9 GB | 🟡 Medio |
| **17** | Node + Mosquitto | 160 MB | InfluxDB 1.8 | 512 MB | **672 MB** | ~1.85 GB | 🟡 Medio |
| **18** | Crystal/Kemal | 128 MB | Neo4j 5 | 1 GB | **1.13 GB** | ~2.3 GB | 🟡 Medio |
| **20** | Dart/Shelf | 128 MB | Firestore emulator | 1 GB | **1.13 GB** | ~2.3 GB | 🟡 Medio |

> [!NOTE]
> **19 de 20 casos** implementados (Lotes 1–4, `v4.5.0`–`v4.8.0`); sólo resta el **19**. El **11** no añade contenedor de BD (Mnesia vive en el runtime BEAM); **13** (Kafka), **18** (Neo4j) y **20** (emulador Firestore) son los más pesados. Los límites `deploy.resources` son valores del `docker-compose.yml`.

> [!IMPORTANT]
> **Casos 07 y 08** son los únicos "pesados" del laboratorio: cada uno consume **~3.25 GB** por culpa de Cassandra/SQL Server. Si tu máquina tiene <8 GB de RAM disponibles, evita ejecutarlos en paralelo con otros casos.

### 🎯 Combinaciones recomendadas según RAM disponible

| RAM libre | Combinación sugerida | Total estimado |
| :---: | :--- | :---: |
| **2 GB** | Solo núcleo + 1 caso ligero (ej. case04) | ~1.25 GB |
| **4 GB** | Núcleo + 3-4 casos ligeros (01, 02, 04, 06) | ~2.5 GB |
| **8 GB** | Núcleo + todos los ligeros (01-06, 09) | ~4 GB |
| **16 GB** | `--profile full` (incluye 07/08 y observabilidad) | ~10 GB |

### 🚧 Estimación para el único caso planificado (19)

> [!WARNING]
> Cifra estimada, sin medición real (el caso 19 aún no está verificado end-to-end). Ver [PLANNED_CASES.md](PLANNED_CASES.md).

| Caso | Stack resumido | Δ Caso (est.) | Total con núcleo (est.) |
| :---: | :--- | :---: | :---: |
| **19** | F# + Clojure + XTDB | ~1.5 GB | ~2.65 GB 🟡 |

**Implementar el caso 19 restante** requeriría ~2.65 GB de RAM adicionales sobre el `--profile full` actual.

---

### ➕ Componentes opcionales

| Servicio | RAM | Cuándo se añade |
| :--- | :---: | :--- |
| Prometheus | 256 MB | `--profile observability` o `full` |
| Grafana | 512 MB | `--profile observability` o `full` |
| cAdvisor | 128 MB | `--profile observability` o `full` |
| Caddy edge proxy | ~80 MB | `--profile edge` |

> [!NOTE]
> El [caso planificado 19](PLANNED_CASES.md) no se contabiliza aquí (no tiene perfil aún). Estimación bruta si se implementara: **+2.65 GB adicionales** por la incorporación de XTDB (F#/Clojure).

---

## 🚦 Decisión de Implementación: ¿Todo o Caso a Caso?

Para usuarios con recursos limitados, recomendamos la **Activación por Perfiles** (`profiles`):

1.  **Novato (Ligero)**: `docker-compose --profile case01 up -d`
    *   *Consumo*: ~1.2 GB Disco / 1.5 GB RAM Total.
    *   Si solo quieres el core del laboratorio, `make up-secure` deja fuera observabilidad y casos pesados.
2.  **Reclutador (Estándar)**: Casos 01 al 06.
    *   *Consumo*: ~4.0 GB Disco / 8 GB RAM.
3.  **Senior (Full Lab)**: Todos los casos + Infraestructura.
    *   *Consumo*: ~8.0 GB Disco / 16 GB RAM.
4.  **Edge Controlado**: `make up-edge` además del modo base.
    *   *Consumo*: añade ~50-100 MB de RAM para Caddy y no sustituye el hardening de producción.

---

## 🏁 Reporte de Prueba de Estrés (Stress Test - Feb 2026)

Se realizó una ejecución del stack completo (`--profile full`) en el hardware actual, resultando en los siguientes hallazgos críticos:

| Hallazgo | Impacto | Causa Raíz |
| :--- | :--- | :--- |
| **Estabilidad General** | **17/20 Servicios OK** | Los servicios clave (n8n, Dashboard, DBs ligeras) operan sin problemas. |
| **Falla en Cassandra** | **Cerrado Forzoso (OOM)** | Alcanzó el límite de 2GB de RAM configurado, provocando un exit (137). |
| **Falla en Case 07/08** | **Inestabilidad en Ruby/Flask** | Al caer Cassandra y subir el consumo general, los emisores/receptores dependientes fallaron. |
| **Consumo de Disco** | **~8.5 GB** | Incluye imágenes descargadas y capas de construcción de Dockerfiles. |

> [!IMPORTANT]
> **Conclusión**: El hardware actual es ideal para el **Perfil Óptimo** (Casos 01-06). Para el **Perfil Experto** (Todo el repo), se recomienda una máquina con al menos 16-24 GB de RAM (ej: Mac Mini con Silicon) para evitar la caída de servicios pesados como Cassandra.

---

## 🧹 Limpieza segura y liberación de recursos

Antes de apagar el sistema o migrar de máquina conviene devolver disco y memoria al
sistema operativo. Lo que hace este repositorio **y lo que se niega a hacer** está
implementado en [`scripts/docker_guard.py`](../scripts/docker_guard.py) y verificado en
[`tests/docker/test_docker_guard.py`](../tests/docker/test_docker_guard.py).

### El problema que resuelve el guardia

Docker no tiene una noción de "mi proyecto" en sus comandos de poda. `docker system
prune -a --volumes` recorre **todo el demonio** y borra cuanto no esté en uso por un
contenedor activo: imágenes base, volúmenes con datos y caché de build, **de todos los
proyectos del computador**. En una máquina de desarrollo con otros repositorios eso no
libera espacio: destruye trabajo ajeno a este laboratorio.

Compose, en cambio, etiqueta todo lo que crea con `com.docker.compose.project`. El
guardia usa esa etiqueta como **único criterio de pertenencia**: enumera y borra por
nombre, nunca por poda. Un recurso sin esa etiqueta —cualquier imagen base compartida,
cualquier volumen de otro proyecto— es intocable por construcción.

### Las tres garantías

| Garantía | Cómo se cumple |
| :--- | :--- |
| **Ámbito del proyecto** | Todo comando lleva `--filter label=com.docker.compose.project=<proyecto>`. `assert_scoped()` inspecciona el `argv` antes de ejecutarlo y **rechaza** cualquier `prune` global o borrado sin objetivos. |
| **No destructivo por defecto** | `clean` elimina contenedores y redes. Los volúmenes (datos) y las imágenes **se conservan**: el siguiente arranque reutiliza las bases de datos tal como quedaron. |
| **Autorización explícita** | Borrar volúmenes o imágenes exige `--si-quiero-borrar-datos`. Sin la bandera, la operación se niega y dice exactamente qué habría borrado. |

### Evidencia de la verificación

Las capturas siguientes son la salida **real** de los comandos, con el caso 01
levantado en la máquina de desarrollo (Docker 29.10.1, Windows 11).

**1. El laboratorio en marcha** — caso 01 levantado con `docker-compose --profile case01 up -d`:

![Dashboard maestro con el caso 01 activo](images/docker/01-dashboard-maestro-caso01-activo.png)

**2. Medición del consumo** — `python hub.py consumo`, que ahora cuenta también
el disco de los volúmenes anónimos que antes no aparecía en ningún informe:

![Informe de consumo del proyecto](images/docker/02-consumo-proyecto.png)

**3. Estado de los recursos** — `python scripts/docker_guard.py estado`:

![Estado de los recursos del proyecto](images/docker/03-estado-proyecto.png)

**4. Las operaciones irreversibles se niegan por defecto** — sin
`--si-quiero-borrar-datos` no se borra nada, y el mensaje dice exactamente qué
se habría borrado:

![Negativa a borrar sin autorización explícita](images/docker/04-negativa-sin-autorizacion.png)

**5. La limpieza segura** — `python hub.py clean` elimina 4 contenedores y 1
red, conserva volúmenes nombrados e imágenes, y avisa de los huérfanos:

![Limpieza segura](images/docker/05-limpieza-segura.png)

**6. Lo que importa: los demás proyectos sobreviven** — tras la limpieza, las
imágenes ajenas a este laboratorio siguen en la máquina. Con el `make nuke`
anterior habrían desaparecido:

![Imágenes de otros proyectos intactas](images/docker/06-otros-proyectos-intactos.png)

### Medir antes de borrar

```bash
python hub.py consumo             # tabla legible
python hub.py consumo --json      # para registrarlo en un informe
```

Informa de contenedores activos, memoria sumada de los activos, tamaño de los volúmenes
del proyecto y de las imágenes que el proyecto construyó. Las imágenes base de terceros
quedan fuera a propósito: no son del proyecto y pueden estar compartidas.

### Apagar sin borrar

```bash
docker-compose --profile case01 stop          # detiene un caso, deja el núcleo arriba
python scripts/docker_guard.py detener n8n    # detiene un servicio concreto
python hub.py clean                           # elimina contenedores y redes del proyecto
```

`clean` es la limpieza ordinaria y es **reversible**: `docker-compose --profile caseNN up -d`
vuelve a levantar el caso con sus datos intactos.

### Borrar datos (irreversible)

```bash
python hub.py clean --volumenes --si-quiero-borrar-datos   # borra los datos de las BBDD
python hub.py clean --imagenes  --si-quiero-borrar-datos   # obliga a reconstruir imágenes
```

Vía Makefile, las mismas operaciones piden confirmación:

```bash
make clean-volumenes CONFIRMAR=si
make clean-imagenes  CONFIRMAR=si
```

### ⚠️ Hallazgo: los datos de los casos nunca fueron persistentes

Al verificar el guardia contra Docker real apareció algo que el repositorio no
documentaba. El bloque `volumes:` de `docker-compose.yml` declara **tres**
volúmenes nombrados (`grafana_data`, `caddy_data`, `caddy_config`), pero hay
**diecisiete servicios con estado** que no declaran ninguno:

> MySQL, MariaDB, PostgreSQL (03, 10, 14), MongoDB, Redis, Cassandra, SQL Server,
> ClickHouse, Kafka, Neo4j, InfluxDB, CockroachDB, TimescaleDB, pgvector,
> PostgREST, Mosquitto y el emulador de Firestore.

Para su directorio de datos, Docker les crea un **volumen anónimo** atado al
contenedor. Consecuencia: al recrear el contenedor —cualquier `up` después de un
`down` o un `clean`— el volumen viejo queda **huérfano** y el servicio arranca
con uno nuevo y vacío. Es decir, **esos casos nunca fueron persistentes**, ni con
la limpieza antigua ni con la actual, y además cada ciclo dejaba basura en disco.

Medición real con el caso 01 levantado:

```text
$ python scripts/docker_guard.py estado
Volúmenes nombrados:    0
Volúmenes anónimos:     1  <- datos NO persistentes: se pierden al recrear el contenedor
  b84420ba3548… montado por social-bot-db-mysql

$ python hub.py consumo
Volúmenes:     210.3 MB (0 nombrados + 1 anónimos)
```

**Qué hace el guardia al respecto.** No lo arregla: arreglarlo exige declarar
volúmenes nombrados en el compose, y eso **cambiaría el comportamiento de los
casos** (las bases de datos empezarían a conservar datos entre ejecuciones, lo
que afecta a las pruebas de idempotencia). Lo que sí hace es dejar de mentir:

- `estado` marca los volúmenes anónimos como datos no persistentes;
- `consumo` cuenta su disco, que antes no aparecía en ningún informe;
- `clean` avisa de cuántos quedarán huérfanos en vez de prometer preservación.

**Propuesta pendiente de decisión** (no aplicada): declarar un volumen nombrado
por servicio con estado, lo que daría persistencia real, haría los datos
visibles para `consumo` y eliminaría la acumulación de volúmenes huérfanos, a
cambio de revisar las pruebas de idempotencia de los casos afectados.

### Lo que este repositorio ya no hace

| Comando retirado | Por qué |
| :--- | :--- |
| `docker system prune -a -f --volumes` (`make nuke`) | Alcance global: borra imágenes y volúmenes de otros proyectos de la máquina. |
| `docker-compose down -v --rmi all` | El `-v` borraba los datos de **todas** las bases de datos del laboratorio en una limpieza que se presentaba como ordinaria. |
| `docker system prune -f` tras cada limpieza | Poda sin filtro: alcanza la caché de build y las redes de otros proyectos. |

Si realmente quieres dejar la máquina como nueva, eso es una decisión sobre **tu
Docker**, no sobre este repositorio: hazlo tú a mano, a sabiendas de que afecta a todo
lo demás que tengas instalado.
