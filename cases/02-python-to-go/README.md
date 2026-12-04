# 🧩 Caso 02: 🐍 Python -> 🌉 n8n -> 🐹 Go

[![Language: Python](https://img.shields.io/badge/Language-Python-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Language: Go](https://img.shields.io/badge/Language-Go-00ADD8?logo=go&logoColor=white)](https://go.dev/)
[![Database: MariaDB](https://img.shields.io/badge/Database-MariaDB-003545?logo=mariadb&logoColor=white)](https://mariadb.org/)

Este eje tecnológico integra la versatilidad de **Python** para el scripting de automatización con la extrema eficiencia de un receptor compilado en **Go**, enfocado en baja latencia.

---

## 🏗️ Arquitectura del Flujo

1.  **📤 Origen**: `bot.py` (Python 3.11 + Pydantic)
2.  **🌉 Puente**: **n8n** (Orquestación de Eventos)
3.  **📥 Destino**: `main.go` (Compilado en Go 1.21 / Alpine 3.20)
4.  **📁 Persistencia**: **MariaDB 10.11**

---

## 🐍 Origen: Python Event Bus

El bot utiliza el motor de eventos común para detectar y despachar publicaciones programadas:
- **Lógica**: Carga `posts.json` y valida cada entrada antes del envío.
- **Webhook**: Dirigido específicamente al flujo de n8n para receptores Go.

> [!TIP]
> Para levantar este entorno de prueba:
> ```bash
> docker-compose --profile case02 up -d
> ```

---

## 🐹 Destino: Go High-Performance Receptor

El receptor Go destaca por su concurrencia segura y mínima huella de memoria:
- **Tecnología**: Servidor HTTP nativo de Go optimizado.
- **Seguridad de Hilo**: Implementa `sync.Mutex` para garantizar integridad en escrituras concurrentes.
- **Base de Datos**: Persistencia robusta en **MariaDB**.

---

## 🛡️ Guardrails (Resiliencia)

Este caso aprovecha los patrones de n8n para asegurar la entrega:

- **🔄 Reintentos Automáticos**: Hasta 3 intentos ante fallos de red o saturación del servicio Go.
- **📥 Dead Letter Queue (DLQ)**: Si el binario Go no responde, el mensaje se guarda en una cola de errores con el payload original.
- **⚡ Baja Latencia**: Diseñado para procesar ráfagas de eventos sin degradación del servicio.

---

## 🚦 Verificación y Acceso

- **🌐 Dashboard**: [http://localhost:8082](http://localhost:8082)
- **⚙️ API Endpoint**: `POST /webhook`
- **📁 Salud del Binario**: Verificable vía logs internos de Docker.

---

*Desarrollado como parte del Social Bot Scheduler v4.0*


---

## 📊 Metabase (opcional)

Este caso existe en la capa de BI por una razón concreta: **Metabase no tiene
conector de MariaDB**. Usa el de MySQL, y la pregunta era si eso basta. La
respuesta corta es **sí**, con una diferencia práctica que se documenta abajo.

```powershell
# 1. Levantar el caso y Metabase (overlay opcional, NO entra en el perfil `full`)
python -m analytics.metabase.cli up --caso 02

# 2. Crear el usuario de solo lectura y publicar conexión, preguntas y panel
python -m analytics.metabase.cli provision --caso 02

# 3. Comprobar que la conexión no puede escribir
python -m analytics.metabase.cli verify --caso 02
```

El mismo panel de cinco preguntas que el caso 01, con **el mismo SQL**: ésa es
precisamente la comprobación de compatibilidad.

![Panel del caso 02 en Metabase](../../docs/images/metabase/09-caso02-panel.jpg)

**Un solo contenedor de Metabase sirve a los dos casos.** Lo que se añade por
caso es una conexión y una colección, no un servicio.

### MySQL 8 frente a MariaDB 10.11: lo que divergió

| Aspecto | Caso 01 (MySQL 8) | Caso 02 (MariaDB 10.11) |
| :--- | :--- | :--- |
| Conector de Metabase | `mysql` | `mysql` (no hay uno propio) |
| Plugin de autenticación | `caching_sha2_password` | `mysql_native_password` |
| Opciones JDBC | `allowPublicKeyRetrieval=true&useSSL=false` | `useSSL=false` |
| Cliente en el contenedor | `mysql` | `mariadb` |
| SQL de las cinco preguntas | Idéntico | Idéntico |

Hay además una diferencia que sólo se ve al ejecutarlo: **MariaDB incluye el
hash de la contraseña en la salida de `SHOW GRANTS`** y MySQL 8 no. El hash no
es la contraseña, pero con `mysql_native_password` sirve para autenticarse sin
conocer el original, así que `verify` lo redacta antes de imprimirlo.

Guía completa: [docs/METABASE_INTEGRATION.md](../../docs/METABASE_INTEGRATION.md).

---

## 🐛 Defecto corregido: la persistencia no funcionaba

Al conectar la capa analítica se descubrió que este caso **nunca había
persistido en MariaDB**. El DSN no nombraba la base:

```go
// Antes: sin base en el DSN, seguido de un USE
dsn := fmt.Sprintf("%s:%s@tcp(%s:3306)/?charset=utf8mb4...", ...)
db.Exec("USE social_bot")
```

`database/sql` es un **pool** de conexiones: el `USE` afecta sólo a la conexión
concreta que lo ejecutó, y el siguiente `INSERT` sale por otra que no tiene base
seleccionada. El síntoma era un `Error 1046 (3D000): No database selected` en
cada escritura, con el receptor devolviendo `200` igualmente.

La corrección usa **dos DSN**: uno sin base para crearla, y otro que ya la
nombra para todo lo demás, de modo que cualquier conexión del pool la tenga
seleccionada. Ver [`dest/main.go`](dest/main.go).
