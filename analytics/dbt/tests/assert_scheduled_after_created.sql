-- ==================================================================================================
-- Prueba singular: una publicación no puede estar programada para antes de
-- haber sido recibida.
--
-- Qué problema de integración detecta
-- -----------------------------------
-- `scheduled_at` lo declara el **emisor** y `created_at` lo sella el
-- **receptor**. Si la programación queda por detrás de la recepción, hay una de
-- tres cosas, y las tres importan:
--
-- 1. los relojes del emisor y del receptor están desalineados;
-- 2. el emisor está reenviando publicaciones antiguas como si fueran nuevas; o
-- 3. alguien programó en una zona horaria distinta de la que cree.
--
-- Ninguna la detecta una comprobación de tipos ni una de nulos: hace falta
-- comparar dos columnas que vienen de dos relojes distintos. Esto es lo que una
-- capa de calidad de datos aporta sobre una de visualización.
--
-- Tolerancia: se permite un minuto de margen, porque una diferencia de
-- segundos entre dos relojes NTP no es un problema de datos.
-- ==================================================================================================

select
    id,
    channel,
    created_at,
    scheduled_at,
    created_at - scheduled_at as desfase
from {{ ref('stg_case10_posts') }}
where scheduled_at is not null
  and scheduled_at < created_at - interval '1 minute'
