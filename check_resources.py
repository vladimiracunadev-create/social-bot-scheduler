import os
import shutil
import json
import platform
import subprocess


def get_cpu_info():
    try:
        return os.cpu_count() or 0
    except:
        return 0


def _ram_windows():
    """RAM total y libre en Windows, en bytes.

    Se intentan dos vias, en este orden:

    1. `Get-CimInstance Win32_OperatingSystem` por PowerShell.
    2. `wmic`, como ultimo recurso para Windows antiguos.

    El orden importa: `wmic` fue marcado obsoleto y Microsoft lo RETIRO de las
    instalaciones recientes de Windows 11. Cuando no esta, la llamada falla con
    "no se reconoce como un comando", la funcion devolvia (0, 0) y el informe
    declaraba LOW_RESOURCES sin haber medido nada: una advertencia que no
    miraba la maquina. CIM esta disponible en todo Windows con PowerShell.
    """
    intentos = (
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "$os = Get-CimInstance Win32_OperatingSystem; "
            'Write-Output "$($os.TotalVisibleMemorySize) $($os.FreePhysicalMemory)"',
        ],
        ["wmic", "OS", "get", "FreePhysicalMemory,TotalVisibleMemorySize", "/Value"],
    )
    for argv in intentos:
        try:
            salida = subprocess.check_output(
                argv, stderr=subprocess.DEVNULL, timeout=30
            ).decode(errors="replace")
        except Exception:
            continue
        if argv[0] == "wmic":
            total = libre = 0
            for linea in salida.splitlines():
                linea = linea.strip()
                if linea.startswith("FreePhysicalMemory="):
                    libre = int(linea.split("=")[1]) * 1024
                elif linea.startswith("TotalVisibleMemorySize="):
                    total = int(linea.split("=")[1]) * 1024
            if total:
                return total, libre
            continue
        piezas = salida.split()
        if len(piezas) >= 2 and piezas[0].isdigit() and piezas[1].isdigit():
            # CIM los devuelve en kibibytes.
            return int(piezas[0]) * 1024, int(piezas[1]) * 1024
    raise RuntimeError(
        "no se pudo leer la memoria del sistema (ni PowerShell/CIM ni wmic)"
    )


def get_ram_info():
    try:
        if platform.system() == "Windows":
            return _ram_windows()
        else:
            with open("/proc/meminfo", "r") as f:
                lines = f.readlines()
                total = int(lines[0].split()[1]) * 1024
                free = int(lines[1].split()[1]) * 1024
                return total, free
    except Exception as e:
        print(f"RAM check error: {e}")
        return 0, 0


def get_disk_info():
    try:
        usage = shutil.disk_usage(".")
        return usage.total, usage.free
    except:
        return 0, 0


def main():
    cpu = get_cpu_info()
    total_ram, free_ram = get_ram_info()
    total_disk, free_disk = get_disk_info()

    # Ready if at least 1.5GB free
    min_ram_needed = 1.5 * 1024 * 1024 * 1024

    is_ready = free_ram > min_ram_needed

    data = {
        "cpu_cores": cpu,
        "ram": {
            "total_gb": round(total_ram / (1024**3), 2),
            "free_gb": round(free_ram / (1024**3), 2),
            "percent_free": (
                round((free_ram / total_ram) * 100, 1) if total_ram > 0 else 0
            ),
        },
        "disk": {
            "total_gb": round(total_disk / (1024**3), 2),
            "free_gb": round(free_disk / (1024**3), 2),
        },
        "status": "READY" if is_ready else "LOW_RESOURCES",
        "timestamp": platform.node(),
    }

    with open("resources.json", "w") as f:
        json.dump(data, f, indent=4)

    print(f"Resource check completed. Status: {data['status']}")


if __name__ == "__main__":
    main()
