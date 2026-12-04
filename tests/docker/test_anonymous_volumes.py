"""Pruebas del hallazgo de volúmenes anónimos.

Contexto del hallazgo
---------------------
Diecisiete servicios con estado del laboratorio (MySQL, MariaDB, PostgreSQL,
MongoDB, Redis, Cassandra, SQL Server, ClickHouse, Kafka, Neo4j, InfluxDB,
CockroachDB, TimescaleDB, pgvector, PostgREST, Mosquitto y el emulador de
Firestore) **no declaran un volumen nombrado** para su directorio de datos en
``docker-compose.yml``. Docker les crea entonces un volumen *anónimo* atado al
contenedor: al recrear el contenedor, el volumen viejo queda huérfano y el
servicio arranca con uno nuevo y vacío.

Es decir: esos casos **nunca fueron persistentes**, ni con la limpieza antigua
ni con la actual. El guardia no lo arregla —arreglarlo exige cambiar el compose
y, con ello, el comportamiento de los casos, que es justo lo que el repositorio
prohíbe—, pero sí lo **mide y lo informa**, para que ``consumo`` cuente ese
disco y ``limpiar`` avise en vez de prometer una preservación inexistente.

Medición real que motivó estas pruebas: con el caso 01 levantado, el volumen
anónimo de ``social-bot-db-mysql`` ocupaba **210,3 MB** y no aparecía en ningún
informe del repositorio.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import docker_guard as dg  # noqa: E402
from _fakes import guard  # noqa: E402

MYSQL_PS = "social-bot-db-mysql\tdb-mysql\trunning\tUp\n"
MYSQL_INSPECT = "/social-bot-db-mysql\tb84420ba3548 \n"


def test_detecta_el_volumen_anonimo_de_un_servicio_con_estado():
    g, _ = guard({"ps": MYSQL_PS, "volume ls": "", "inspect": MYSQL_INSPECT})
    assert g.anonymous_volumes() == {"b84420ba3548": ["social-bot-db-mysql"]}


def test_un_volumen_nombrado_no_se_cuenta_como_anonimo():
    """Grafana sí declara `grafana_data`: no debe aparecer como anónimo."""
    g, _ = guard(
        {
            "ps": "social-bot-grafana\tgrafana\trunning\tUp\n",
            "volume ls": "social-bot-scheduler_grafana_data\n",
            "inspect": "/social-bot-grafana\tsocial-bot-scheduler_grafana_data \n",
        }
    )
    assert g.anonymous_volumes() == {}


def test_sin_contenedores_no_se_consulta_inspect():
    g, cli = guard()
    assert g.anonymous_volumes() == {}
    assert not any(argv.startswith("inspect") for argv in cli.argv_strings())


def test_un_volumen_compartido_lista_todos_sus_contenedores():
    g, _ = guard(
        {
            "ps": "a\tdb\trunning\tUp\nb\tapp\trunning\tUp\n",
            "volume ls": "",
            "inspect": "/a\tvol1 \n/b\tvol1 \n",
        }
    )
    assert g.anonymous_volumes() == {"vol1": ["a", "b"]}


def test_clean_avisa_de_los_huerfanos_sin_borrarlos():
    g, cli = guard({"ps": MYSQL_PS, "inspect": MYSQL_INSPECT})
    resultado = g.clean()
    assert resultado["orphaned_volumes"] == ["b84420ba3548"]
    # Avisar no es borrar: el volumen sigue existiendo tras la limpieza.
    assert not any("volume rm" in argv for argv in cli.argv_strings())


def test_usage_suma_el_disco_de_los_volumenes_anonimos():
    g, _ = guard(
        {
            "ps": MYSQL_PS,
            "stats": "social-bot-db-mysql\t400MiB / 512MiB\n",
            "inspect": MYSQL_INSPECT,
            "system df": "b84420ba3548\t210MB\n",
        }
    )
    usage = g.usage()
    assert usage.anonymous == {"b84420ba3548": 210 * 1024**2}
    assert usage.volume_bytes == 210 * 1024**2
    datos = usage.as_dict()
    assert datos["anonymous_volumes"]["count"] == 1
    assert datos["anonymous_volumes"]["human"] == "210.0 MB"


def test_el_informe_de_estado_marca_los_datos_no_persistentes():
    g, _ = guard({"ps": MYSQL_PS, "inspect": MYSQL_INSPECT})
    texto = dg.render_status(g)
    assert "Volúmenes anónimos:     1" in texto
    assert "NO persistentes" in texto
