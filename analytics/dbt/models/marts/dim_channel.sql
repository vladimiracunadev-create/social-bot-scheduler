-- ==================================================================================================
-- Dimensión de canal.
--
-- Grano: **un canal**. Contiene lo que una herramienta de BI necesita saber de
-- un canal sin tener que recorrer el detalle: desde cuándo existe, cuánto
-- volumen lleva y qué proporción de sus publicaciones se programan.
--
-- Por qué una dimensión y no un `group by` en cada informe: porque la regla de
-- qué cuenta como "canal activo" (haber recibido algo en los últimos 7 días)
-- debe estar escrita **una vez** y no repetida en cada herramienta que
-- consulte, que es como dos informes acaban diciendo cosas distintas.
-- ==================================================================================================

with posts as (

    select * from {{ ref('stg_case10_posts') }}

),

por_canal as (

    select
        channel,
        count(*) as posts_totales,
        count(*) filter (where is_scheduled) as posts_programados,
        min(created_at) as primera_publicacion,
        max(created_at) as ultima_publicacion,
        count(distinct created_date) as dias_con_actividad
    from posts
    group by channel

)

select
    channel,

    -- Etiqueta de presentación: el canal normalizado con la inicial en
    -- mayúscula, salvo la etiqueta del canal ausente, que se deja tal cual.
    case
        when channel = '(sin canal)' then channel
        else initcap(channel)
    end as channel_label,

    posts_totales,
    posts_programados,
    round(100.0 * posts_programados / nullif(posts_totales, 0), 1)
        as porcentaje_programados,
    primera_publicacion,
    ultima_publicacion,
    dias_con_actividad,

    -- Regla de "canal activo", escrita una sola vez para todo el laboratorio.
    (ultima_publicacion >= now() - interval '7 days') as esta_activo

from por_canal
order by posts_totales desc, channel
