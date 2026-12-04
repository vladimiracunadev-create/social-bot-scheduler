-- ==================================================================================================
-- Prueba singular: ninguna publicación puede tener el cuerpo vacío.
--
-- Qué hueco cubre
-- ---------------
-- La validación del receptor Ktor exige que `text` no sea nulo **ni esté en
-- blanco**, pero esa comprobación vive en el código del caso. Esta prueba la
-- comprueba sobre los datos ya persistidos, que es donde se vería un fallo de
-- esa validación o una escritura que la esquivara.
--
-- Una prueba de dbt pasa cuando devuelve CERO filas: lo que se escribe es la
-- consulta que encuentra los contraejemplos.
-- ==================================================================================================

select
    id,
    channel,
    created_at,
    text_length
from {{ ref('stg_case10_posts') }}
where text_length = 0
