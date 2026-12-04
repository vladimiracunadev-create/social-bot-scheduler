{#
  ==================================================================================================
  safe_timestamp(columna)

  PostgreSQL no tiene `TRY_CAST`: un `::timestamptz` sobre una cadena que no es
  una marca temporal **aborta la consulta entera**. En una capa de transformación
  eso es inaceptable: una sola fila con un valor raro tumbaría todo el modelo.

  Este macro comprueba primero la forma con una expresión regular y sólo
  convierte lo que la cumple. Lo que no la cumple se convierte en NULL, de modo
  que una marca ilegible aparece como "sin programar" —que es información— en
  vez de romper la ejecución.

  La expresión acepta la forma ISO-8601 que emiten los casos:

      2026-12-05T09:00:00        2026-12-05 09:00:00
      2026-12-05T09:00:00Z       2026-12-05T09:00:00+01:00
      2026-12-05T09:00:00.123Z

  Deliberadamente NO acepta formatos regionales (`05/12/2026`): aceptarlos
  obligaría a adivinar si el primer número es el día o el mes, y una analítica
  que adivina es peor que una que marca el dato como ilegible.
  ==================================================================================================
#}

{% macro safe_timestamp(columna) %}
    case
        when {{ columna }} ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]+)?(Z|[+-][0-9]{2}(:?[0-9]{2})?)?$'
            then {{ columna }}::timestamptz
        else null
    end
{% endmacro %}
