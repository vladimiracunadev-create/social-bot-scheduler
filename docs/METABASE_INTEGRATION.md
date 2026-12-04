# 📊 Integración con Metabase

> **Casos cubiertos:** **01 — Python → n8n → PHP + MySQL 8** y
> **02 — Python → n8n → Go + MariaDB 10.11**.
>
> **Qué es:** BI de **autoservicio** sobre el motor vivo del caso. Quien no
> programa abre el navegador, elige una tabla y construye su pregunta, sin
> pasar por una exportación ni esperar a que alguien le escriba una consulta.

---

## Tabla de contenidos

1. [Qué hace y qué no hace](#1-qué-hace-y-qué-no-hace)
2. [Por qué estos dos casos](#2-por-qué-estos-dos-casos)
3. [Fundamentos y terminología](#3-fundamentos-y-terminología)
4. [Arquitectura](#4-arquitectura)
5. [Seguridad: la conexión de solo lectura](#5-seguridad-la-conexión-de-solo-lectura)
6. [Instalación y ejecución](#6-instalación-y-ejecución)
7. [Las cinco preguntas, explicadas](#7-las-cinco-preguntas-explicadas)
8. [MySQL frente a MariaDB: lo que divergió](#8-mysql-frente-a-mariadb-lo-que-divergió)
9. [Rendimiento y recursos](#9-rendimiento-y-recursos)
10. [Comparación con las otras capas](#10-comparación-con-las-otras-capas)
11. [Pruebas y estado de verificación](#11-pruebas-y-estado-de-verificación)
12. [Defectos encontrados en los casos](#12-defectos-encontrados-en-los-casos)
13. [Limitaciones](#13-limitaciones)
14. [Costos y licencias](#14-costos-y-licencias)
15. [Resolución de errores](#15-resolución-de-errores)
16. [Fuentes oficiales](#16-fuentes-oficiales)

---

## 1. Qué hace y qué no hace

**Hace:**

- Levanta Metabase como **contenedor opcional** (puerto 3001), fuera del perfil
  `full` y fuera del `docker-compose.yml` principal.
- Crea en el motor del caso un usuario con **únicamente `SELECT`**.
- Da de alta la conexión y publica **cinco preguntas y un panel** versionados,
  por API y de forma idempotente.
- Comprueba, con una escritura real, que el motor rechaza cualquier
  modificación desde esa conexión.

**No hace:**

- No modifica el emisor, el receptor, el workflow de n8n, el esquema, los
  puertos ni los contratos de ningún caso.
- No entra en el perfil `full`: si no lo pides, no existe.
- No exporta datos a ningún sitio: pregunta contra el motor vivo.

---

## 2. Por qué estos dos casos

| Caso | Motor | Qué aporta Metabase aquí |
| :---: | :--- | :--- |
| **01** | MySQL 8 | El terreno natural de la BI de autoservicio: esquema relacional estable, conector nativo y datos que crecen. |
| **02** | MariaDB 10.11 | El **experimento**: Metabase no tiene conector de MariaDB, usa el de MySQL. Esta integración existe para comprobar si eso basta y documentar dónde divergen. |

Los dos comparten **un solo contenedor** de Metabase. Una herramienta puede
servir a varios casos sin replicar su infraestructura: lo que se añade por caso
es una conexión y una colección, no un servicio.

El caso 10 (PostgreSQL) es el siguiente candidato natural —cerraría el circuito
con dbt, que certifica y publica los marts sobre los que Metabase preguntaría—
pero **todavía no está conectado**. `SUPPORTED_CASES` dice exactamente qué lo
está.

---

## 3. Fundamentos y terminología

| Término | Qué significa aquí |
| :--- | :--- |
| **BI de autoservicio** | Quien consulta construye su propia pregunta, sin intermediario técnico. |
| **Pregunta guardada** | Una consulta con nombre, descripción y visualización, reutilizable. |
| **Colección** | Carpeta de preguntas. Aquí hay una por caso. |
| **Base de aplicación** | La base propia de Metabase (sus preguntas y usuarios). H2 en un volumen; **no** es la base de ningún caso. |
| **Sincronización de esquema** | El barrido con el que Metabase descubre tablas y columnas. |
| **Aprovisionamiento** | Dejar la instancia configurada por API en vez de a mano. |

---

## 4. Arquitectura

```
┌────────────────────────────────┐
│ Caso 01 / 02  (sin cambios)    │
│   emisor → n8n → receptor      │
│   └── social_posts             │  MySQL 8 / MariaDB 10.11
└──────────────┬─────────────────┘
               │  SELECT, con usuario metabase_ro_NN
               │  (red interna de Docker; la BD no publica puerto)
               ▼
┌────────────────────────────────┐
│ Metabase  (overlay opcional)   │  puerto 3001
│   · conexión por caso          │
│   · colección por caso         │
│   · 5 preguntas versionadas    │
└────────────────────────────────┘
               ▲
               │ aprovisionado por API desde
               │ analytics/metabase/{provision,queries,readonly}.py
```

Lo que distingue a esta capa de las anteriores: **no hay exportación**. Power
BI y Streamlit leen un CSV con su manifiesto; Metabase consulta el motor en el
momento en que alguien hace clic.

---

## 5. Seguridad: la conexión de solo lectura

Metabase guarda las credenciales de la conexión y permite escribir SQL
arbitrario desde el navegador. Darle las credenciales de administrador
convertiría la BI en una consola con permisos totales sobre el caso. Por eso la
capa crea su propio usuario:

```sql
CREATE USER IF NOT EXISTS 'metabase_ro_01'@'%' IDENTIFIED BY '<clave generada>';
GRANT SELECT ON `social_bot`.* TO 'metabase_ro_01'@'%';
```

`SELECT` y nada más, y **sólo sobre la base del caso** (nunca `*.*`).

**La promesa está verificada, no declarada.** `cli.py verify` lee las
concesiones y además **intenta una escritura real**:

```text
Concesiones de 'metabase_ro_01':
  GRANT USAGE ON *.* TO `metabase_ro_01`@`%`
  GRANT SELECT ON `social_bot`.* TO `metabase_ro_01`@`%`

El motor rechazó la escritura, como debe:
  ERROR 1142 (42000) at line 1: CREATE command denied to user
  'metabase_ro_01'@'127.0.0.1' for table 'metabase_ro_canario'
```

> `GRANT USAGE ON *.*` no es un privilegio: es la fila que MySQL siempre crea
> para registrar que el usuario existe. No concede acceso a nada.

Otras decisiones de seguridad:

| Riesgo | Control |
| :--- | :--- |
| Hash de la clave en `SHOW GRANTS` (MariaDB) | `redact_grant()` lo sustituye por `<redactado>` antes de imprimirlo |
| Credenciales en el repositorio | Ninguna. La clave se genera (32 caracteres) o sale de `METABASE_RO_PASSWORD_NN`. Nunca se imprime. |
| Contraseña visible en la tabla de procesos | Viaja por `docker exec -e`, sin valor en `argv`. |
| Inyección al construir el `GRANT` | Los identificadores se validan (sólo `[a-z0-9_]`) y la clave no puede contener comillas, barras ni `;`. |
| Acciones de escritura desde la interfaz | `database-enable-actions: false`, además del usuario sin privilegios. |
| Telemetría | `MB_ANON_TRACKING_ENABLED=false`, `MB_CHECK_FOR_UPDATES=false`. |
| Exposición en red | Escucha en `127.0.0.1:3001`. |

Para retirarlo todo: `DROP USER 'metabase_ro_01'@'%'`.

---

## 6. Instalación y ejecución

```powershell
# 1. Levantar el caso y Metabase (overlay opcional, no entra en `full`)
python -m analytics.metabase.cli up --caso 01

# 2. Crear el usuario de solo lectura y aprovisionar la instancia
python -m analytics.metabase.cli provision --caso 01

# 3. Comprobar que la conexión no puede escribir
python -m analytics.metabase.cli verify --caso 01

# 4. Apagar sin perder las preguntas guardadas
python -m analytics.metabase.cli down
```

Para ver el SQL de las preguntas sin levantar nada:

```powershell
python -m analytics.metabase.cli queries --sql
```

El aprovisionamiento es **idempotente**: ejecutarlo dos veces actualiza la
conexión y las preguntas en vez de duplicarlas.

---

## 7. Las cinco preguntas, explicadas

Viven en `analytics/metabase/queries.py`, se versionan y **se prueban**. Están
pensadas para medir salud de la integración, no vanidad.

| Pregunta | Qué mide | Por qué importa |
| :--- | :--- | :--- |
| **Salud de la integración** | Volumen, canales, cobertura de programación y minutos desde la última recepción | Lo primero que se mira para saber si el caso recibe tráfico |
| **Volumen por canal** | Publicaciones y cuota por canal | El canal se normaliza: sin eso, `twitter`, `Twitter ` y ` TWITTER` serían tres canales |
| **Actividad diaria** | Publicaciones por día | La serie **no** rellena días vacíos: eso exige un calendario, que es trabajo de dbt, no de una consulta sobre el motor vivo |
| **Programaciones pendientes** | Lo que está en cola ahora mismo | La pregunta operativa del caso |
| **Reintentos del emisor** | Cuerpos repetidos con identificadores distintos | El receptor deduplica por `id`; un emisor que reintenta con `id` nuevo entra dos veces y sólo esto lo ve |

### El panel

Las cinco preguntas se publican además en un **panel**, que es el equivalente
al informe de la capa de Power BI: una sola pantalla que se mira de un vistazo.

La colocación está en `DASHBOARD_LAYOUT` (`provision.py`) y **no es
decorativa**: arriba el estado general a lo ancho, debajo las dos lecturas que
se comparan entre sí, y al final los dos detalles operativos. Dos pruebas
comprueban que las tarjetas no se solapan y que caben en la rejilla de 24
columnas de Metabase.

Al reaprovisionar se **reemplaza** la lista completa de tarjetas en vez de
añadir: acumular duplicados es el modo de fallo típico de un panel configurado
por API.

> **Por qué el SQL vive en código y no sólo dentro de Metabase.** Una pregunta
> creada a mano existe únicamente en el volumen de la instancia: no se revisa en
> un *pull request*, no se reproduce en otra instalación y desaparece si alguien
> borra el volumen. Esto no sustituye al uso normal de la herramienta —su valor
> es que alguien haga la pregunta que nadie previó— sino que da un punto de
> partida que no depende de la memoria de nadie.

---

## 8. MySQL frente a MariaDB: lo que divergió

El caso 02 existe en esta capa para responder una pregunta concreta: *¿basta el
conector de MySQL para MariaDB?* La respuesta corta es **sí**, con una
diferencia práctica:

| Aspecto | Caso 01 (MySQL 8) | Caso 02 (MariaDB 10.11) |
| :--- | :--- | :--- |
| Conector de Metabase | `mysql` | `mysql` (no hay uno propio) |
| Plugin de autenticación | `caching_sha2_password` | `mysql_native_password` |
| Opciones JDBC necesarias | `allowPublicKeyRetrieval=true&useSSL=false` | `useSSL=false` |
| Cliente dentro del contenedor | `mysql` | `mariadb` |
| SQL de las cinco preguntas | Idéntico | Idéntico |

**La divergencia relevante es la autenticación.** MySQL 8 cifra la contraseña
con la clave pública RSA del servidor; sin TLS, el driver necesita pedirla, y
sin `allowPublicKeyRetrieval` se niega con *"RSA public key is not available
client side"*. La alternativa habitual es degradar el usuario a
`mysql_native_password`, un hash más débil y retirado en MySQL 8.4. Aquí se
prefiere conservar el plugin fuerte: `allowPublicKeyRetrieval` sólo es un
riesgo frente a un intermediario activo, y este tráfico no sale de la red
*bridge* de Docker porque la base no publica puerto.

MariaDB no necesita nada de eso.

---

## 9. Rendimiento y recursos

| Concepto | Medida |
| :--- | :--- |
| Contenedores añadidos | **1**, compartido por los dos casos |
| RAM de Metabase | 1 024 MB de límite; ~700 MB en uso real |
| Imagen en disco | ~1,53 GB |
| Arranque | ~60–90 s (JVM + migraciones de H2) |
| ¿Entra en `full`? | **No** |
| ¿Sobrevive a `hub.py clean`? | Las preguntas sí: viven en el volumen `metabase_data` |

Es la capa **más cara** de la matriz en memoria. A cambio es la única que no
exige programar para obtener una respuesta nueva.

---

## 10. Comparación con las otras capas

| Aspecto | Power BI (09,13,16) | Streamlit (04,12) | dbt (10) | **Metabase (01,02)** |
| :--- | :--- | :--- | :--- | :--- |
| Cómo llega al dato | Exportación CSV | Exportación CSV | Dentro del motor | **Conexión viva** |
| Quién hace la pregunta nueva | Quien edita el `.pbix` | Quien programa | Quien escribe SQL | **Cualquiera, en el navegador** |
| ¿Hace falta programar? | No, pero sí la herramienta | Sí | Sí | **No** |
| Coste en reposo | Ninguno | Ninguno | Ninguno | **~700 MB mientras está arriba** |
| Artefacto versionable | No (binario) | Sí | Sí | Sí (las preguntas, por API) |

Las cuatro son complementarias. Metabase es la única que responde a una
pregunta que **nadie previó**, y por eso justifica su coste en memoria.

---

## 11. Pruebas y estado de verificación

| Qué | Dónde | Estado |
| :--- | :--- | :--- |
| Usuario de solo lectura, redacción y consultas (51 pruebas) | `tests/metabase/test_readonly_and_queries.py` | 🟢 Real |
| Aprovisionamiento por API y panel (23 pruebas) | `tests/metabase/test_provision.py` | 🟢 Real |
| Caso 01 contra MySQL 8 levantado | §11.1 | 🟢 Real |
| Caso 02 contra MariaDB 10.11 levantado | §11.2 | 🟢 Real |
| Caso 10 (PostgreSQL) | — | ⚪ Pendiente |

Total de la capa: **74 pruebas**.

Ninguna prueba abre un socket ni toca Docker: el cliente HTTP y el ejecutor de
comandos están sustituidos por dobles, así que la suite corre en CI en segundos.

### 11.1 Caso 01 — MySQL 8

Verificado el 2026-12-04 **desde cero**: Docker vacío, imágenes descargadas de
nuevo, instancia de Metabase recién instalada y usuario de solo lectura creado
en el momento.

| Paso | Resultado |
| :--- | :--- |
| `up --caso 01` | 5 contenedores; MySQL aceptó conexiones a los 64 s |
| 30 publicaciones por `POST /` | **30 de 30 persistidas** en `social_posts` |
| `provision --caso 01` | Conexión id 2, colección id 5, **5 preguntas** y **1 panel** publicados |
| `verify --caso 01` | El motor rechazó la escritura: `ERROR 1142` |
| Consumo | 4 contenedores, 1,3 GB de RAM, 940 MB de disco del proyecto |

**El panel del caso 01, con datos reales.** Es la pantalla que resume el caso:

![Panel del caso 01 en Metabase](images/metabase/08-caso01-panel.jpg)

Arriba, las siete cifras de *Salud de la integración*. En el medio, volumen por
canal y actividad diaria. Abajo, las programaciones que siguen en cola y los
reintentos del emisor: `pub-dup-a` y `pub-dup-b`, dos identificadores distintos
con el mismo cuerpo.

![Aprovisionamiento y verificación del caso 01](images/metabase/01-caso01-cli.png)

**La colección publicada**, tal como la ve quien entra:

![Colección del caso 01 en Metabase](images/metabase/02-caso01-coleccion.jpg)

**Una pregunta ejecutándose contra MySQL vivo** (190 ms):

![Volumen por canal del caso 01](images/metabase/03-caso01-volumen-por-canal.jpg)

Lo que esa gráfica demuestra: `twitter` suma **14** publicaciones porque el
emisor las mandó como `twitter`, `Twitter ` y ` TWITTER`, y la normalización de
la consulta las unió. Sin ella serían tres canales con 5, 5 y 4. Lo mismo con
`linkedin` (8, de `linkedin` y `LinkedIn`).

Resultados obtenidos a través de la propia API de Metabase:

```text
Salud de la integración
publicaciones=30  canales=4  con_programacion=30  pct_programadas=100.0

Volumen por canal
twitter 14 (46,7 %) · linkedin 8 (26,7 %) · mastodon 4 (13,3 %) · bluesky 4 (13,3 %)

Reintentos del emisor
"Aviso de mantenimiento programado"  veces=2  ids=pub-dup-a, pub-dup-b
```

### 11.2 Caso 02 — MariaDB 10.11

Verificado el 2026-12-04, también **desde cero** y con Docker limpiado entre un
caso y el otro.

| Paso | Resultado |
| :--- | :--- |
| `up --caso 02` | 4 contenedores; MariaDB aceptó conexiones a los 40 s |
| 26 mensajes por `POST /webhook` | **26 de 26 persistidos** en `social_posts` |
| `provision --caso 02` | Conexión id 2, colección id 5, **5 preguntas** y **1 panel** publicados |
| `verify --caso 02` | El motor rechazó la escritura: `ERROR 1142` |

![Aprovisionamiento y verificación del caso 02](images/metabase/07-caso02-cli.png)

**El panel del caso 02, con datos reales de MariaDB:**

![Panel del caso 02 en Metabase](images/metabase/09-caso02-panel.jpg)

**La colección del caso 02.** Es la misma instancia de Metabase que sirvió al
caso 01: una herramienta, dos casos, un contenedor.

![Colección del caso 02 en Metabase](images/metabase/04-caso02-coleccion.jpg)

**Volumen por canal sobre MariaDB vivo** (504 ms). `twitter` suma 12 porque el
emisor mandó `twitter`, `Twitter ` y ` TWITTER`:

![Volumen por canal del caso 02](images/metabase/05-caso02-volumen-por-canal.jpg)

**Salud de la integración**, con sus siete columnas:

![Salud de la integración del caso 02](images/metabase/06-caso02-salud-integracion.jpg)

### 11.3 Sobre las capturas

Las dos capturas de panel se tomaron **en la máquina donde corre el
laboratorio**, con la ventana del navegador y la barra de tareas de Windows 11
a la vista, para que se pueda comprobar su procedencia.

Para abrirlas sin pedir credenciales se creó un **enlace público temporal** de
Metabase (`enable-public-sharing`), y se **revocó inmediatamente después**: el
ajuste volvió a `false` y la URL dejó de servir el panel. No es la forma de
publicar un panel de verdad; fue sólo el modo de capturar la pantalla sin
exponer una sesión administrativa.

### 11.4 Dos cosas que sólo se vieron mirando la interfaz

**1. MariaDB filtra el hash de la contraseña.** `SHOW GRANTS` devuelve en
MariaDB `... IDENTIFIED BY PASSWORD '*C28C98...'`; MySQL 8 no incluye nada
parecido. El hash no es la contraseña, pero con `mysql_native_password` sirve
para autenticarse sin conocer el original, así que `verify` lo redacta antes de
imprimirlo. Sin esa redacción habría quedado en la captura de pantalla de este
mismo documento.

**2. La visualización `scalar` mostraba una sola celda.** *Salud de la
integración* devuelve siete columnas y Metabase enseñaba únicamente la primera
(`26`). Se cambió a `table`. No lo dijo ninguna documentación: se vio abriendo
la pregunta.

---

## 12. Defectos encontrados en los casos

Conectar una capa analítica a un caso obliga a leer lo que el caso **realmente**
guardó, no lo que dice que guarda. Eso destapó tres defectos que llevaban
tiempo invisibles porque los receptores respondían `200` y sólo dejaban rastro
en el log.

| # | Caso | Defecto | Estado |
| :---: | :---: | :--- | :--- |
| 1 | 01 | `php:8.4-apache` no trae `pdo_mysql`. El receptor fallaba con *"could not find driver"* y **nunca** persistió en MySQL: la tabla `social_posts` no llegaba a existir. | ✅ Corregido: `Dockerfile` propio, mismo patrón que la auditoría v4.9.0 usó en el caso 06 |
| 2 | 02 | El DSN de Go no nombraba la base y el `USE` posterior no sobrevive al *pool* de `database/sql`. Cada `INSERT` daba *"Error 1046: No database selected"*. **Nunca** persistió en MariaDB. | ✅ Corregido: se reconecta con la base en el DSN |
| 3 | 01 | El receptor devuelve `200` aunque la persistencia falle (motor no listo, `scheduled_at` vacío rechazado por `STRICT_TRANS_TABLES`). El emisor no puede distinguir una publicación guardada de una perdida. | ⚠️ **Documentado, no corregido**: cambiarlo altera el contrato HTTP del caso |

El defecto 3 se ve en los datos: si se envían 30 publicaciones con el motor
recién arrancado, el receptor contesta `200` treinta veces y la tabla contiene
menos filas. La pregunta *Salud de la integración* lo delata comparando lo
recibido con lo esperado.

---

## 13. Limitaciones

1. **Dos casos.** El 10 queda pendiente.
2. **Es la capa más cara.** ~700 MB de RAM mientras está arriba. Por eso es un
   overlay opcional y no entra en `full`.
3. **Arranque lento.** 60–90 s antes de responder.
4. **Sin TLS hacia la base.** El tráfico no sale de la red *bridge* de Docker.
   Para un despliegue real habría que activar TLS en el motor.
5. **Una sola cuenta de administrador.** No se configuran grupos ni permisos
   por colección: para un laboratorio local no aporta y complicaría el
   aprovisionamiento.
6. **Las preguntas creadas a mano no se versionan.** Sólo las de
   `queries.py` se reproducen con `provision`.

---

## 14. Costos y licencias

| Componente | Licencia | Coste |
| :--- | :--- | :--- |
| Metabase Open Source | AGPL v3 | Gratuito |
| Metabase Pro / Cloud | Comercial | **No se usa** |

Todo lo de esta integración es la edición open source, en local. Sin cuenta,
sin servicio en la nube, sin límite de filas ni de usuarios.

---

## 15. Resolución de errores

| Síntoma | Causa | Solución |
| :--- | :--- | :--- |
| `RSA public key is not available client side` | MySQL 8 sin la opción JDBC | Ya resuelto por `jdbc_options`; si lo ves, la conexión se creó a mano |
| `La ruta /api/setup solo se puede usar para crear el primer usuario` | Se intentó el alta en una instancia ya configurada | Resuelto: se inicia sesión primero |
| `Metabase no descubrió la tabla 'social_posts'` | El receptor aún no la creó, o no persiste | Comprueba que la tabla exista en el motor; ver §12 |
| `El contenedor ... no está en marcha` | El caso está apagado | `python -m analytics.metabase.cli up --caso NN` |
| Metabase no responde al arrancar | La JVM tarda | Espera 90 s; el `healthcheck` tiene `start_period` de 90 s |
| Puerto 3001 ocupado | Otro servicio | Está registrado en [PORTS.md](PORTS.md) y lo comprueba `validate_ports.py` |

---

## 16. Fuentes oficiales

- Metabase — <https://www.metabase.com/docs/latest/>
- API de Metabase — <https://www.metabase.com/docs/latest/api-documentation>
- MySQL, `caching_sha2_password` — <https://dev.mysql.com/doc/refman/8.0/en/caching-sha2-pluggable-authentication.html>
- MariaDB, compatibilidad con MySQL — <https://mariadb.com/kb/en/mariadb-vs-mysql-compatibility/>

---

## Documentos relacionados

- [INTEGRATIONS_MATRIX.md](INTEGRATIONS_MATRIX.md) — qué herramienta va en qué caso y por qué.
- [DBT_INTEGRATION.md](DBT_INTEGRATION.md) — transformación y calidad (caso 10).
- [STREAMLIT_INTEGRATION.md](STREAMLIT_INTEGRATION.md) — analítica interactiva (casos 04 y 12).
- [POWER_BI_INTEGRATION.md](POWER_BI_INTEGRATION.md) — el patrón de referencia.
