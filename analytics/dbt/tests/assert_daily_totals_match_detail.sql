-- ==================================================================================================
-- Prueba singular de conciliación: el hecho diario debe sumar exactamente lo
-- mismo que el detalle del que sale.
--
-- Por qué esta prueba y no otra
-- -----------------------------
-- `fct_posts_daily` rellena el calendario con una rejilla `días x canales`. Esa
-- construcción tiene un modo de fallo clásico y silencioso: si el `left join`
-- se duplica, los totales se inflan y **nadie lo nota**, porque la tabla sigue
-- teniendo buena pinta y las cifras siguen siendo plausibles.
--
-- Esta prueba compara el total agregado contra el recuento del detalle. Si no
-- coinciden, devuelve la discrepancia y la ejecución falla antes de que esa
-- tabla llegue a ninguna herramienta de BI.
--
-- Es la clase de comprobación que justifica tener dbt en la matriz: ni Power BI
-- ni Streamlit pueden fallar un despliegue porque dos cifras no cuadren.
-- ==================================================================================================

with detalle as (

    select count(*) as filas from {{ ref('stg_case10_posts') }}

),

hecho as (

    select
        coalesce(sum(posts), 0) as filas,
        coalesce(sum(posts_programados), 0) as programados
    from {{ ref('fct_posts_daily') }}

),

detalle_programados as (

    select count(*) filter (where is_scheduled) as programados
    from {{ ref('stg_case10_posts') }}

)

select
    detalle.filas as filas_en_el_detalle,
    hecho.filas as filas_en_el_hecho,
    detalle_programados.programados as programados_en_el_detalle,
    hecho.programados as programados_en_el_hecho
from detalle, hecho, detalle_programados
where detalle.filas <> hecho.filas
   or detalle_programados.programados <> hecho.programados
