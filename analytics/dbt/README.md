# dbt — transformación y calidad de datos del caso 10

> **Documentación completa:** [`docs/DBT_INTEGRATION.md`](../../docs/DBT_INTEGRATION.md).
> Este fichero es la referencia rápida de la carpeta.

## Qué hay aquí

```
analytics/dbt/
├── dbt_project.yml      configuración del proyecto; fija el esquema de destino
├── profiles.yml         conexión; sin credenciales, todo por variables de entorno
├── run_dbt.ps1          ejecuta dbt en un contenedor TEMPORAL (no añade servicios)
├── macros/
│   └── safe_timestamp.sql   conversión tolerante de marcas temporales
├── models/
│   ├── sources.yml          la tabla del caso 10, declarada de SOLO LECTURA
│   ├── staging/             limpieza y tipado (vistas)
│   └── marts/               producto para BI (tablas)
└── tests/                   tres pruebas singulares escritas a mano
```

## Dónde escribe

En el esquema **`analytics_case10`** de la base del caso 10. El esquema
`public`, donde vive `social_posts`, se declara como *source* y **nunca** se
escribe: dbt materializa modelos, y una fuente no es un modelo.

Deshacerlo todo:

```sql
DROP SCHEMA analytics_case10 CASCADE;
DROP SCHEMA analytics_case10_fallos CASCADE;
```

## Cómo se ejecuta

```powershell
docker-compose --profile case10 up -d
./analytics/dbt/run_dbt.ps1
```

`run_dbt.ps1` lanza `docker run --rm` unido a la red del proyecto. No hay
servicio permanente, no entra en ningún perfil del compose, y entre ejecuciones
el coste en memoria y CPU es cero.

## Qué comprueba

| Tipo | Dónde | Qué detecta |
| :--- | :--- | :--- |
| `unique`, `not_null` | `sources.yml`, `staging.yml`, `marts.yml` | Identificadores repetidos o columnas obligatorias vacías, **en el origen**. |
| `relationships` | `marts.yml` | Un canal en el hecho que no exista en la dimensión. |
| `unique` sobre el grano | `marts.yml` | Que el hecho no duplique filas `(día, canal)`. |
| `assert_no_empty_text` | `tests/` | Publicaciones con el cuerpo vacío. |
| `assert_scheduled_after_created` | `tests/` | Programaciones anteriores a la recepción: relojes desalineados o reenvíos. |
| `assert_daily_totals_match_detail` | `tests/` | Que el hecho diario sume exactamente lo mismo que el detalle. |

Una prueba de dbt pasa cuando su consulta devuelve **cero filas**. Las que
fallan dejan las filas culpables en `analytics_case10_fallos`.
