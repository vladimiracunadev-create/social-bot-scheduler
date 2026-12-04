<#
.SYNOPSIS
    Ejecuta dbt contra el PostgreSQL del caso 10 en un contenedor TEMPORAL.

.DESCRIPTION
    Por qué un contenedor y no una instalación local:

    El servicio `db-postgres-10` NO publica su puerto en el anfitrión, y
    publicarlo cambiaría la superficie de red del caso, cosa que esta capa no
    puede hacer. La alternativa que no toca nada es unir un contenedor
    temporal a la red del proyecto, donde el nombre `db-postgres-10` resuelve.

    `docker run --rm` lo borra al terminar: esta capa **no añade ningún
    servicio permanente** ni entra en ningún perfil del compose. Entre
    ejecuciones, el coste en memoria y en CPU es cero.

    Si prefieres instalar dbt localmente (`pip install dbt-postgres`) y tienes
    el puerto publicado, exporta DBT_PG_HOST y DBT_PG_PORT y ejecuta `dbt`
    directamente desde esta carpeta: el proyecto es el mismo.

.PARAMETER Comando
    Orden de dbt a ejecutar. Por defecto `build`, que corre modelos y pruebas
    en orden de dependencias y se detiene en el primer fallo de calidad.

.EXAMPLE
    ./run_dbt.ps1                 # modelos + pruebas
    ./run_dbt.ps1 test            # sólo las pruebas
    ./run_dbt.ps1 "source freshness"
#>
param(
    [string]$Comando = "build",
    [string]$Imagen = "ghcr.io/dbt-labs/dbt-postgres:1.9.latest",
    [string]$Red = "social-bot-scheduler_bot-network"
)

$ErrorActionPreference = "Stop"
$Proyecto = Split-Path -Parent $MyInvocation.MyCommand.Path

# La contraseña sale del entorno o del valor por defecto del laboratorio, igual
# que en docker-compose.yml. Nunca se escribe en el repositorio.
if (-not $env:CASE10_DB_PASSWORD) {
    $env:CASE10_DB_PASSWORD = "change-me-case10-local"
}

Write-Host "Ejecutando 'dbt $Comando' en un contenedor temporal..." -ForegroundColor Cyan
Write-Host "  proyecto: $Proyecto"
Write-Host "  red:      $Red"
Write-Host ""

docker run --rm `
    --network $Red `
    -v "${Proyecto}:/usr/app" `
    -v "${Proyecto}:/root/.dbt" `
    -e DBT_PG_PASSWORD=$env:CASE10_DB_PASSWORD `
    -w /usr/app `
    $Imagen `
    $Comando.Split(" ")

if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "dbt terminó con código $LASTEXITCODE." -ForegroundColor Red
    Write-Host "Si el fallo es una prueba de calidad, las filas que la rompen quedan" -ForegroundColor Yellow
    Write-Host "en el esquema 'analytics_case10_fallos' de la base del caso." -ForegroundColor Yellow
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "Listo. Los modelos viven en el esquema 'analytics_case10'." -ForegroundColor Green
Write-Host "Para deshacerlo todo: DROP SCHEMA analytics_case10 CASCADE;" -ForegroundColor Gray
