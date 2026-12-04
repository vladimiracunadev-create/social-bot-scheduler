"""Pruebas del guardia de recursos Docker.

Qué se prueba aquí y por qué
----------------------------
El guardia existe para que una limpieza no destruya datos —ni los del
laboratorio ni los de otros proyectos de la máquina—. Esa promesa solo vale si
está verificada, así que estas pruebas cubren tres familias:

1. **Ámbito.** Todo comando que sale del guardia lleva el filtro de etiqueta
   del proyecto, y :func:`assert_scoped` rechaza cualquier poda global.
2. **No destructividad por defecto.** ``clean`` no emite ningún comando que
   borre volúmenes o imágenes, y los borrados irreversibles exigen
   autorización explícita.
3. **Medición.** El informe de consumo parsea los formatos de tamaño que la
   CLI de Docker emite en sus distintas configuraciones regionales.

Nada de esto toca Docker: ``FakeCLI`` registra los ``argv`` y devuelve salidas
preparadas, de modo que las pruebas corren en CI sin demonio.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import docker_guard as dg  # noqa: E402
from _fakes import LABEL, PROJECT, guard  # noqa: E402

# ---------------------------------------------------------------------------
# Nombre del proyecto
# ---------------------------------------------------------------------------


def test_project_name_prefiere_el_valor_explicito():
    assert dg.project_name("Mi-Proyecto") == "mi-proyecto"


def test_project_name_usa_la_variable_de_compose(monkeypatch):
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "Lab_Social")
    assert dg.project_name() == "lab_social"


def test_project_name_cae_al_nombre_del_directorio(monkeypatch, tmp_path):
    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    carpeta = tmp_path / "Social Bot Scheduler"
    carpeta.mkdir()
    # Compose normaliza a minúsculas y descarta lo que no es [a-z0-9_-].
    assert dg.project_name(repo_root=carpeta) == "socialbotscheduler"


def test_project_name_rechaza_un_nombre_vacio(monkeypatch):
    """Un directorio cuyo nombre no deja ningún carácter válido es un error."""
    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    with pytest.raises(ValueError):
        dg.project_name(repo_root=Path("/tmp/###"))


# ---------------------------------------------------------------------------
# Red de seguridad: ámbito de los comandos
# ---------------------------------------------------------------------------


def test_rechaza_system_prune_siempre():
    with pytest.raises(dg.UnscopedCommand, match="todo el demonio"):
        dg.assert_scoped(["docker", "system", "prune", "-f"], PROJECT)


def test_rechaza_system_prune_a_volumes():
    """El comando exacto que documentaba el repositorio como 'make nuke'."""
    with pytest.raises(dg.UnscopedCommand):
        dg.assert_scoped(
            ["docker", "system", "prune", "-a", "-f", "--volumes"], PROJECT
        )


@pytest.mark.parametrize(
    "argv",
    [
        ["docker", "volume", "prune", "-f"],
        ["docker", "image", "prune", "-a", "-f"],
        ["docker", "network", "prune", "-f"],
        ["docker", "builder", "prune", "-a"],
    ],
)
def test_rechaza_podas_sin_filtro_de_proyecto(argv):
    with pytest.raises(dg.UnscopedCommand, match="sin filtro de proyecto"):
        dg.assert_scoped(argv, PROJECT)


def test_acepta_una_poda_con_filtro_de_proyecto():
    dg.assert_scoped(["docker", "volume", "prune", "-f", "--filter", LABEL], PROJECT)


def test_rechaza_poda_con_filtro_pero_con_bandera_global():
    """`-a` ignora el filtro de etiqueta, así que la combinación no vale."""
    with pytest.raises(dg.UnscopedCommand, match="ignora el filtro"):
        dg.assert_scoped(
            ["docker", "image", "prune", "-a", "-f", "--filter", LABEL], PROJECT
        )


def test_rechaza_un_borrado_sin_objetivos():
    """`docker rm $(docker ps -aq)` con lista vacía queda sin ámbito."""
    with pytest.raises(dg.UnscopedCommand, match="no nombra ningún objetivo"):
        dg.assert_scoped(["docker", "container", "rm", "--force"], PROJECT)


def test_acepta_un_borrado_con_objetivos_nombrados():
    dg.assert_scoped(["docker", "rm", "--force", "n8n", "db-mysql"], PROJECT)


# ---------------------------------------------------------------------------
# Enumeración: todo lleva el filtro del proyecto
# ---------------------------------------------------------------------------


def test_la_enumeracion_siempre_filtra_por_proyecto():
    g, cli = guard()
    g.containers()
    g.volumes()
    g.networks()
    g.images()
    assert len(cli.calls) == 4
    for argv in cli.argv_strings():
        assert LABEL in argv, argv


def test_containers_parsea_estado_y_servicio():
    g, _ = guard(
        {
            "ps": "n8n\tn8n\trunning\tUp 2 minutes\ndb-mysql\tdb-mysql\texited\tExited (0)\n"
        }
    )
    containers = g.containers()
    assert [c.name for c in containers] == ["n8n", "db-mysql"]
    assert containers[0].running is True
    assert containers[1].running is False


def test_images_solo_reporta_las_del_proyecto():
    g, _ = guard({"images": "abc123\tsocial-bot/dest-php\tlatest\t128MB\n"})
    images = g.images()
    assert len(images) == 1
    assert images[0].size_bytes == 128 * 1024**2


# ---------------------------------------------------------------------------
# Limpieza segura
# ---------------------------------------------------------------------------


def test_clean_no_borra_volumenes_ni_imagenes():
    g, cli = guard(
        {
            "ps": "n8n\tn8n\trunning\tUp\n",
            "network ls": "social-bot-scheduler_bot-network\n",
            "volume ls": "social-bot-scheduler_mysql-data\n",
        }
    )
    resultado = g.clean()
    assert resultado["containers"] == ["n8n"]
    assert resultado["networks"] == ["social-bot-scheduler_bot-network"]
    assert resultado["orphaned_volumes"] == []
    emitidos = cli.argv_strings()
    # `rm --force` (sin `-v`): elimina el contenedor y deja intactos sus volúmenes.
    assert "rm --force n8n" in emitidos
    assert not any("-v" in argv.split() for argv in emitidos)
    # La promesa del comando: ningún borrado de datos ni de capas.
    assert not any("volume rm" in argv for argv in emitidos)
    assert not any("rmi" in argv for argv in emitidos)
    assert not any("prune" in argv for argv in emitidos)


def test_clean_sin_contenedores_no_emite_borrados():
    g, cli = guard()
    resultado = g.clean()
    assert resultado == {"containers": [], "networks": [], "orphaned_volumes": []}
    assert not any(
        argv.startswith(("rm", "rmi", "volume rm")) for argv in cli.argv_strings()
    )


def test_stop_detiene_solo_los_servicios_pedidos():
    g, cli = guard(
        {
            "ps": (
                "n8n\tn8n\trunning\tUp\n"
                "db-mysql\tdb-mysql\trunning\tUp\n"
                "dest-php\tdest-php\trunning\tUp\n"
            )
        }
    )
    detenidos = g.stop(["db-mysql", "dest-php"])
    assert detenidos == ["db-mysql", "dest-php"]
    # n8n sigue arriba: el núcleo se reutiliza entre casos.
    assert "stop db-mysql dest-php" in cli.argv_strings()


def test_stop_ignora_los_contenedores_ya_parados():
    g, _ = guard({"ps": "db-mysql\tdb-mysql\texited\tExited (0)\n"})
    assert g.stop() == []


# ---------------------------------------------------------------------------
# Operaciones irreversibles
# ---------------------------------------------------------------------------


def test_purge_volumes_exige_autorizacion():
    g, cli = guard({"volume ls": "social-bot-scheduler_mysql-data\n"})
    with pytest.raises(dg.AuthorizationRequired, match="destruye los datos"):
        g.purge_volumes()
    assert not any("volume rm" in argv for argv in cli.argv_strings())


def test_purge_volumes_autorizado_borra_solo_los_del_proyecto():
    g, cli = guard(
        {
            "volume ls": "social-bot-scheduler_mysql-data\nsocial-bot-scheduler_n8n-data\n"
        }
    )
    borrados = g.purge_volumes(authorized=True)
    assert borrados == [
        "social-bot-scheduler_mysql-data",
        "social-bot-scheduler_n8n-data",
    ]
    assert (
        "volume rm --force social-bot-scheduler_mysql-data social-bot-scheduler_n8n-data"
        in cli.argv_strings()
    )


def test_purge_images_exige_autorizacion():
    g, cli = guard({"images": "abc\tsocial-bot/dest-php\tlatest\t128MB\n"})
    with pytest.raises(dg.AuthorizationRequired, match="reconstruirlas"):
        g.purge_images()
    assert not any("rmi" in argv for argv in cli.argv_strings())


def test_purge_images_autorizado_usa_identificadores():
    g, cli = guard({"images": "abc\tsocial-bot/dest-php\tlatest\t128MB\n"})
    assert g.purge_images(authorized=True) == ["social-bot/dest-php:latest"]
    assert "rmi --force abc" in cli.argv_strings()


# ---------------------------------------------------------------------------
# Medición
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("0B", 0),
        ("512MB", 512 * 1024**2),
        ("1.5GB", int(1.5 * 1024**3)),
        ("1,25GiB", int(1.25 * 1024**3)),  # configuración regional con coma
        ("48.5kB", int(48.5 * 1024)),
        ("basura", 0),
        ("", 0),
    ],
)
def test_parse_size(texto, esperado):
    assert dg.parse_size(texto) == esperado


def test_human_bytes_es_legible():
    assert dg.human_bytes(0) == "0 B"
    assert dg.human_bytes(1536) == "1.5 KB"
    assert dg.human_bytes(2 * 1024**3) == "2.0 GB"


def test_usage_cruza_volumenes_memoria_e_imagenes():
    g, _ = guard(
        {
            "ps": "n8n\tn8n\trunning\tUp\ndb-mysql\tdb-mysql\texited\tExited\n",
            "stats": "n8n\t980MiB / 1GiB\n",
            "volume ls": "social-bot-scheduler_n8n-data\n",
            "system df": (
                "social-bot-scheduler_n8n-data\t240MB\n"
                "otro-proyecto_datos\t9GB\n"  # no es nuestro: debe quedar fuera
            ),
            "images": "abc\tsocial-bot/dest-php\tlatest\t128MB\n",
            "network ls": "social-bot-scheduler_bot-network\n",
        }
    )
    usage = g.usage()
    assert usage.containers_total == 2
    assert usage.containers_running == 1
    assert usage.memory_bytes == 980 * 1024**2
    assert usage.volume_bytes == 240 * 1024**2
    assert usage.image_bytes == 128 * 1024**2
    assert usage.disk_bytes == usage.volume_bytes + usage.image_bytes
    assert usage.networks == ["social-bot-scheduler_bot-network"]
    # El volumen de otro proyecto no entra en el informe ni en los totales.
    assert "otro-proyecto_datos" not in usage.volumes


def test_usage_sin_contenedores_no_pide_estadisticas():
    g, cli = guard()
    usage = g.usage()
    assert usage.memory_bytes == 0
    assert not any(argv.startswith("stats") for argv in cli.argv_strings())


def test_usage_as_dict_es_serializable():
    g, _ = guard({"ps": "n8n\tn8n\trunning\tUp\n", "stats": "n8n\t100MiB / 1GiB\n"})
    import json

    datos = json.loads(json.dumps(g.usage().as_dict()))
    assert datos["project"] == PROJECT
    assert datos["memory_human"].endswith("MB")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_sin_comando_muestra_ayuda(capsys):
    assert dg.main([]) == 0
    assert "docker_guard.py" in capsys.readouterr().out


def test_cli_simular_no_ejecuta_docker(capsys):
    assert dg.main(["--simular", "limpiar"]) == 0
    salida = capsys.readouterr().out
    assert "docker ps --all" in salida
    assert "conservados" in salida


def test_cli_borrado_sin_autorizacion_devuelve_codigo_3(capsys):
    assert dg.main(["--simular", "borrar-volumenes"]) == 3
    assert "no autorizada" in capsys.readouterr().err


def test_cli_consumo_json(capsys):
    assert dg.main(["--simular", "--json", "consumo"]) == 0
    import json

    # En simulación todo viene vacío, pero la forma del informe debe ser válida.
    # En simulación la CLI hace eco de los comandos de Docker (que llevan
    # plantillas `{{...}}`), así que el JSON empieza en la primera línea que
    # abre un objeto por sí sola.
    salida = capsys.readouterr().out
    inicio_del_json = "{" + "\n"
    datos = json.loads(salida[salida.index(inicio_del_json) :])
    assert "disk_human" in datos
