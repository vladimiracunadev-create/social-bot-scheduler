# ==================================================================================================
# Case 01 — Dest PHP con la extensión pdo_mysql instalada (la imagen base no la trae).
#
# Corrige "DB Connection Error: could not find driver" al persistir en MySQL.
# La imagen `php:8.4-apache` incluye `pdo` y `pdo_sqlite`, pero NO `pdo_mysql`,
# así que `new PDO("mysql:...")` lanzaba una PDOException que el receptor
# capturaba para seguir escribiendo en el log: el caso parecía funcionar —
# respondía 200— mientras la tabla `social_posts` no llegaba a existir.
#
# Es el mismo defecto que la auditoría v4.9.0 corrigió en el caso 06 (allí
# faltaba phpredis), con la misma solución: una imagen propia que instala la
# extensión y un `build:` en lugar de `image:` en el compose.
# ==================================================================================================
FROM php:8.4-apache
RUN docker-php-ext-install pdo_mysql \
    && a2enmod headers
