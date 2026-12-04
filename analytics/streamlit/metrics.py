"""Indicadores del caso 04, calculados con Polars.

Por qué el cálculo vive aquí y no en la aplicación
---------------------------------------------------
Si las métricas se calcularan dentro del fichero de Streamlit, nadie podría
comprobarlas sin abrir un navegador. Separándolas:

* la aplicación queda reducida a presentación (leer, llamar, dibujar);
* **cada indicador tiene una prueba** que fija su definición con un ejemplo
  reproducible a mano.

Eso es exactamente lo que una medida DAX dentro de un ``.pbix`` no permite, y
es la ventaja que esta capa aporta frente a Power BI.

Por qué Polars y no pandas
---------------------------
Tres razones concretas para este caso:

1. **Arranque.** La aplicación se abre y se cierra; importar Polars cuesta una
   fracción de lo que cuesta pandas, y eso se nota en un proceso efímero.
2. **Tipos explícitos.** Polars obliga a declarar el esquema al leer el CSV, de
   modo que una columna que cambia de tipo falla al cargar y no en mitad de una
   agregación.
3. **API perezosa.** Las agregaciones se expresan como expresiones y Polars
   decide cómo ejecutarlas, sin que el código tenga que reordenar nada.

Definiciones de los indicadores
-------------------------------
Todas las funciones reciben un ``DataFrame`` con las columnas del contrato
``case04_posts`` y devuelven otro ``DataFrame`` (o un escalar), nunca un objeto
de presentación: así se pueden componer y probar.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from analytics.streamlit.contracts import CASE04_POSTS

# Esquema de lectura del CSV exportado. Las marcas temporales se leen como
# texto y se convierten después: el CSV las trae en ISO-8601, pero una fila
# cuyo origen tuviera un formato raro no debe tumbar la carga entera.
SCHEMA: dict[str, type[pl.DataType]] = {
    "id": pl.String,
    "channel": pl.String,
    "scheduled_at": pl.String,
    "created_at": pl.String,
    "text": pl.String,
}

# Etiqueta que se usa cuando una publicación no declara canal. Tener un valor
# explícito evita que las agregaciones escondan filas con el canal vacío.
SIN_CANAL = "(sin canal)"


class MetricsError(ValueError):
    """Se lanza cuando los datos no tienen la forma del contrato."""


@dataclass(frozen=True)
class Resumen:
    """Cifras de cabecera de la aplicación."""

    publicaciones: int
    canales: int
    programadas: int
    primera: str
    ultima: str

    @property
    def porcentaje_programadas(self) -> float:
        """Proporción de publicaciones con fecha programada, en tanto por ciento."""
        if self.publicaciones == 0:
            return 0.0
        return round(100 * self.programadas / self.publicaciones, 1)


def load(csv_path) -> pl.DataFrame:
    """Carga un CSV exportado comprobando que cumple el contrato.

    El CSV se escribe con BOM (``utf-8-sig``) porque así lo exige Power BI
    Desktop y el escritor es compartido; Polars lo tolera, pero el esquema se
    impone explícitamente para que una columna renombrada falle aquí y no tres
    agregaciones más tarde.
    """
    marco = pl.read_csv(
        csv_path,
        schema_overrides=SCHEMA,
        encoding="utf8-lossy",
        infer_schema_length=0,
    )
    return validate(marco)


def validate(marco: pl.DataFrame) -> pl.DataFrame:
    """Comprueba que ``marco`` trae exactamente las columnas del contrato."""
    esperadas = list(CASE04_POSTS.column_names)
    if list(marco.columns) != esperadas:
        raise MetricsError(
            f"las columnas {list(marco.columns)} no coinciden con el contrato "
            f"{esperadas}"
        )
    return marco


def _con_canal(marco: pl.DataFrame) -> pl.DataFrame:
    """Normaliza el canal: nulos y cadenas vacías pasan a una etiqueta visible."""
    return marco.with_columns(
        pl.when(
            pl.col("channel").is_null() | (pl.col("channel").str.strip_chars() == "")
        )
        .then(pl.lit(SIN_CANAL))
        .otherwise(pl.col("channel"))
        .alias("channel")
    )


def _fecha(columna: str) -> pl.Expr:
    """Extrae el día (``aaaa-mm-dd``) de una marca temporal ISO-8601.

    ``strict=False`` hace que una marca ilegible dé nulo en vez de abortar: una
    fila con formato inesperado se ve como un hueco en la serie, que es
    información, en lugar de hacer fallar todo el informe.
    """
    return (
        pl.col(columna)
        .str.to_datetime(strict=False, time_unit="us")
        .dt.date()
        .alias("dia")
    )


def summarise(marco: pl.DataFrame) -> Resumen:
    """Cifras de cabecera: volumen, cobertura de canales y ventana temporal."""
    validate(marco)
    if marco.height == 0:
        return Resumen(0, 0, 0, "", "")
    normalizado = _con_canal(marco)
    programadas = normalizado.filter(
        pl.col("scheduled_at").is_not_null()
        & (pl.col("scheduled_at").str.strip_chars() != "")
    ).height
    creadas = normalizado.get_column("created_at").drop_nulls().sort()
    creadas = creadas.filter(creadas.str.strip_chars() != "")
    return Resumen(
        publicaciones=normalizado.height,
        canales=normalizado.get_column("channel").n_unique(),
        programadas=programadas,
        primera=creadas[0] if creadas.len() else "",
        ultima=creadas[-1] if creadas.len() else "",
    )


def posts_por_canal(marco: pl.DataFrame) -> pl.DataFrame:
    """Publicaciones por canal, de mayor a menor, con su cuota.

    La cuota se calcula sobre el total de filas del marco, no sobre la suma de
    los canales mostrados: si más adelante se filtra la tabla, los porcentajes
    seguirán sumando 100 solo cuando el filtro no excluya nada, que es la
    lectura correcta.
    """
    validate(marco)
    if marco.height == 0:
        return pl.DataFrame(
            schema={
                "channel": pl.String,
                "publicaciones": pl.UInt32,
                "cuota_pct": pl.Float64,
            }
        )
    total = marco.height
    return (
        _con_canal(marco)
        .group_by("channel")
        .agg(pl.len().alias("publicaciones"))
        .with_columns(
            (100 * pl.col("publicaciones") / total).round(1).alias("cuota_pct")
        )
        .sort(["publicaciones", "channel"], descending=[True, False])
    )


def posts_por_dia(marco: pl.DataFrame) -> pl.DataFrame:
    """Serie diaria de publicaciones, sin huecos entre el primer y el último día.

    Rellenar los días vacíos importa: una serie que solo tiene los días con
    actividad dibuja una línea continua y hace creer que no hubo pausas.
    """
    validate(marco)
    fechas = marco.select(_fecha("created_at")).drop_nulls()
    if fechas.height == 0:
        return pl.DataFrame(schema={"dia": pl.Date, "publicaciones": pl.UInt32})
    conteo = fechas.group_by("dia").agg(pl.len().alias("publicaciones"))
    calendario = pl.DataFrame(
        {
            "dia": pl.date_range(
                conteo.get_column("dia").min(),
                conteo.get_column("dia").max(),
                interval="1d",
                eager=True,
            )
        }
    )
    return (
        calendario.join(conteo, on="dia", how="left")
        .with_columns(pl.col("publicaciones").fill_null(0).cast(pl.UInt32))
        .sort("dia")
    )


def longitud_del_texto(marco: pl.DataFrame) -> pl.DataFrame:
    """Estadísticos de longitud del cuerpo por canal.

    Para qué sirve: en este laboratorio el texto lo compone el emisor, así que
    una longitud media muy distinta entre canales suele delatar una plantilla
    rota o un truncado inesperado, no una decisión editorial.
    """
    validate(marco)
    if marco.height == 0:
        return pl.DataFrame(
            schema={
                "channel": pl.String,
                "publicaciones": pl.UInt32,
                "longitud_media": pl.Float64,
                "longitud_minima": pl.UInt32,
                "longitud_maxima": pl.UInt32,
            }
        )
    return (
        _con_canal(marco)
        .with_columns(pl.col("text").fill_null("").str.len_chars().alias("longitud"))
        .group_by("channel")
        .agg(
            pl.len().alias("publicaciones"),
            pl.col("longitud").mean().round(1).alias("longitud_media"),
            pl.col("longitud").min().cast(pl.UInt32).alias("longitud_minima"),
            pl.col("longitud").max().cast(pl.UInt32).alias("longitud_maxima"),
        )
        .sort("channel")
    )


def duplicados_de_texto(marco: pl.DataFrame) -> pl.DataFrame:
    """Cuerpos repetidos en más de una publicación.

    Por qué este indicador y no otro: el caso 04 usa ``INSERT OR REPLACE`` sobre
    el ``id``, así que un reenvío con el mismo identificador **no** duplica. Un
    mismo texto con identificadores distintos sí entra dos veces, y eso es la
    señal de que el emisor reintentó sin reutilizar el identificador. Es un
    problema de integración que ninguna cifra de volumen deja ver.
    """
    validate(marco)
    vacio = pl.DataFrame(
        schema={"text": pl.String, "veces": pl.UInt32, "identificadores": pl.String}
    )
    if marco.height == 0:
        return vacio
    repetidos = (
        marco.filter(pl.col("text").is_not_null() & (pl.col("text") != ""))
        .group_by("text")
        .agg(
            pl.len().alias("veces"),
            pl.col("id").sort().str.join(", ").alias("identificadores"),
        )
        .filter(pl.col("veces") > 1)
        .sort(["veces", "text"], descending=[True, False])
    )
    return repetidos if repetidos.height else vacio
