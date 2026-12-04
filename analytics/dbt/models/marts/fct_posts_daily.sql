-- ==================================================================================================
-- Hecho diario por canal.
--
-- Grano: **un día y un canal**. Esa elección es la decisión de diseño de este
-- modelo, y conviene explicitarla: con este grano, una herramienta de BI puede
-- sumar por día, por canal o por ambos sin volver a tocar el detalle, y la
-- tabla cabe en memoria aunque el detalle crezca a millones de filas.
--
-- El calendario se rellena sin huecos. Un día sin publicaciones aparece con
-- cero, no desaparece: una serie que sólo tiene los días con actividad dibuja
-- una línea continua y hace creer que no hubo pausas. Es la misma decisión que
-- toma la capa de Streamlit, tomada aquí una sola vez para todas las
-- herramientas que consuman este mart.
--
-- Materializa como TABLA: es el producto que consume la BI, y una tabla
-- responde sin recalcular las vistas de staging en cada consulta.
-- ==================================================================================================

with posts as (

    select * from {{ ref('stg_case10_posts') }}

),

-- Rango real cubierto por los datos. Se calcula una vez para no repetir el
-- escaneo en el generate_series.
limites as (

    select
        min(created_date) as primer_dia,
        max(created_date) as ultimo_dia
    from posts

),

calendario as (

    select dia::date as created_date
    from limites,
         lateral generate_series(limites.primer_dia, limites.ultimo_dia, interval '1 day') as dia

),

canales as (

    select distinct channel from posts

),

-- Producto calendario x canales: la rejilla completa que el hecho debe cubrir.
rejilla as (

    select
        calendario.created_date,
        canales.channel
    from calendario
    cross join canales

),

agregado as (

    select
        created_date,
        channel,
        count(*) as posts,
        count(*) filter (where is_scheduled) as posts_programados,
        round(avg(text_length)::numeric, 1) as longitud_media,
        min(text_length) as longitud_minima,
        max(text_length) as longitud_maxima,
        count(distinct text) as textos_distintos
    from posts
    group by created_date, channel

)

select
    rejilla.created_date,
    rejilla.channel,
    coalesce(agregado.posts, 0) as posts,
    coalesce(agregado.posts_programados, 0) as posts_programados,
    agregado.longitud_media,
    agregado.longitud_minima,
    agregado.longitud_maxima,
    coalesce(agregado.textos_distintos, 0) as textos_distintos,

    -- Publicaciones que repiten un cuerpo ya visto ese día en ese canal. Es la
    -- señal de un emisor que reintenta generando un identificador nuevo: el
    -- `ON CONFLICT (id)` del receptor no deduplica eso.
    coalesce(agregado.posts, 0) - coalesce(agregado.textos_distintos, 0)
        as posts_repetidos

from rejilla
left join agregado
    on  rejilla.created_date = agregado.created_date
    and rejilla.channel      = agregado.channel
order by rejilla.created_date, rejilla.channel
