# 🧩 Caso 01: 🐍 Python -> 🌉 n8n -> 🐘 PHP

[![Language: Python](https://img.shields.io/badge/Language-Python-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Language: PHP](https://img.shields.io/badge/Language-PHP-777BB4?logo=php&logoColor=white)](https://www.php.net/)
[![Database: MySQL](https://img.shields.io/badge/Database-MySQL-4479A1?logo=mysql&logoColor=white)](https://www.mysql.com/)

Este eje tecnológico demuestra la integración fluida entre un script de automatización moderno en **Python** y un receptor web tradicional en **PHP**, orquestados por la potencia de **n8n**.

---

## 🏗️ Arquitectura del Flujo

1.  **📤 Origen**: `bot.py` (Python 3.11 + Pydantic)
2.  **🌉 Puente**: **n8n** (Webhook e Inyección HTTP)
3.  **📥 Destino**: `index.php` (Apache 2.4 + PHP 8.2)
4.  **📁 Persistencia**: **MySQL 8.0**

---

## 🐍 Origen: Python Local Bot

El bot de Python actúa como el cerebro programador del flujo:
- **Lógica**: Lee `posts.json`, valida la estructura con **Pydantic** y dispara hacia n8n.
- **Resiliencia**: Manejo de errores en el envío y logs locales de ejecución.

> [!TIP]
> Para ejecutar este caso de forma aislada:
> ```bash
> docker-compose --profile case01 up -d
> ```

---

## 🐘 Destino: PHP Collector

Un script PHP optimizado para recibir y persistir datos de auditoría:
- **Lógica**: Valida los campos `id`, `text` y `channel`.
- **Motor**: Almacena los resultados en una base de datos **MySQL**.
- **Visualización**: El Dashboard maestro (`:8081`) consulta esta persistencia en tiempo real.

---

## 🛡️ Guardrails (Resiliencia)

Este caso implementa patrones robustos para evitar la pérdida de datos:

- **🔄 Reintentos**: n8n realiza hasta 3 reintentos automáticos con backoff exponencial.
- **📥 DLQ (Dead Letter Queue)**: Si el destino falla tras los reintentos, el mensaje se deriva a una tabla de errores para inspección.
- **✅ Idempotencia**: El sistema verifica el `post_hash` para evitar publicaciones duplicadas.

---

## 🚦 Verificación y Acceso

- **🌐 Dashboard**: [http://localhost:8081](http://localhost:8081)
- **⚙️ API Endpoint**: `POST /index.php`
- **📂 Logs**: Mapeados en el volumen `dest/logs/`

---

*Desarrollado como parte del Social Bot Scheduler v4.0*


---

## 📊 Metabase (opcional)

Este caso es el terreno natural de la **BI de autoservicio**: un esquema
relacional estable sobre MySQL 8, conector nativo y datos que crecen. A
diferencia de Power BI —que exporta a CSV y se abre en el escritorio—, Metabase
consulta el **motor vivo**, así que quien no programa puede construir su propia
pregunta sin esperar a nadie.

```powershell
# 1. Levantar el caso y Metabase (overlay opcional, NO entra en el perfil `full`)
python -m analytics.metabase.cli up --caso 01

# 2. Crear el usuario de solo lectura y publicar conexión, preguntas y panel
python -m analytics.metabase.cli provision --caso 01

# 3. Comprobar que la conexión no puede escribir
python -m analytics.metabase.cli verify --caso 01
```

Queda publicado un **panel con cinco preguntas** sobre `social_posts`: salud de
la integración, volumen por canal, actividad diaria, programaciones pendientes y
reintentos del emisor.

![Panel del caso 01 en Metabase](../../docs/images/metabase/08-caso01-panel.jpg)

**La conexión es de solo lectura por construcción.** Metabase usa el usuario
`metabase_ro_01`, con `SELECT` sobre `social_bot` y nada más; no las
credenciales de administrador del motor. Y no es una promesa: `verify` intenta
una escritura real y el servidor la rechaza con `ERROR 1142`. Para retirarlo
todo basta un `DROP USER 'metabase_ro_01'@'%'`.

> **MySQL 8 y la clave pública RSA.** Con `caching_sha2_password` y sin TLS, el
> driver necesita `allowPublicKeyRetrieval=true`. Se prefiere esa opción antes
> que degradar el usuario a `mysql_native_password`, un hash más débil retirado
> en MySQL 8.4.

Guía completa: [docs/METABASE_INTEGRATION.md](../../docs/METABASE_INTEGRATION.md).

---

## 🐛 Defecto corregido: la persistencia no funcionaba

Conectar la capa analítica obligó a leer lo que este caso **realmente** guardaba,
y destapó que **nunca había persistido en MySQL**. La imagen `php:8.4-apache` no
trae la extensión `pdo_mysql`, así que `new PDO("mysql:...")` fallaba con
*"could not find driver"*; el receptor capturaba la excepción, seguía
escribiendo en el log y respondía `200`. La tabla `social_posts` no llegaba a
existir.

Se corrigió con un [`Dockerfile`](dest/Dockerfile) propio que instala la
extensión, y el compose pasó de `image:` a `build:`. Es el mismo patrón que la
auditoría v4.9.0 aplicó al caso 06, donde faltaba `phpredis`.

> ⚠️ **Limitación conocida, no corregida.** El receptor devuelve `200` aunque la
> persistencia falle —por ejemplo si MySQL aún no acepta conexiones, o si
> `scheduled_at` llega vacío y `STRICT_TRANS_TABLES` rechaza `''` en un
> `DATETIME`—. El emisor no puede distinguir una publicación guardada de una
> perdida. Cambiarlo alteraría el contrato HTTP del caso, así que queda
> documentado. La pregunta *Salud de la integración* lo hace visible comparando
> lo recibido con lo esperado.
