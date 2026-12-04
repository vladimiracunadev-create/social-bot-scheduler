-- ==================================================================================================
-- Capa de staging: una lectura limpia y tipada de `public.social_posts`.
--
-- Qué hace, y por qué cada cosa:
--
-- * **Normaliza el canal.** El receptor acepta cualquier cadena, así que llegan
--   canales con espacios sobrantes y en mayúsculas distintas. Sin normalizar,
--   `Twitter`, `twitter ` y `TWITTER` serían tres canales en cualquier recuento.
-- * **Hace visible el canal ausente.** Una cadena vacía pasa a la etiqueta
--   `(sin canal)` en lugar de quedarse como un valor que los agrupamientos
--   esconden.
-- * **Tipa la fecha programada.** El caso la guarda como TEXT; aquí se
--   convierte a `timestamptz` de forma tolerante: un valor ilegible da NULL en
--   vez de hacer fallar la transformación entera.
-- * **No toca el texto.** El truncado es cosa de la capa de exportación, no de
--   la de transformación: aquí todavía puede hacer falta completo.
--
-- Materializa como VISTA: la capa de limpieza no debe duplicar el almacén del
-- caso, sólo reinterpretarlo.
-- ==================================================================================================

with origen as (

    select * from {{ source('case10', 'social_posts') }}

),

limpio as (

    select
        id,
        text,

        -- Canal normalizado y con el vacío etiquetado.
        case
            when coalesce(btrim(channel), '') = '' then '(sin canal)'
            else lower(btrim(channel))
        end as channel,

        -- `scheduled_at` es TEXT en el caso. PostgreSQL no tiene TRY_CAST, así
        -- que el macro comprueba la forma antes de convertir: una marca
        -- ilegible da NULL en vez de abortar el modelo entero.
        {{ safe_timestamp('btrim(scheduled_at)') }} as scheduled_at,

        created_at,
        (created_at at time zone 'UTC')::date as created_date,
        length(text) as text_length,

        -- Marca de si el emisor declaró programación. Se calcula una vez aquí
        -- para que los marts no repitan la regla.
        coalesce(btrim(scheduled_at), '') <> '' as is_scheduled

    from origen

)

select * from limpio
