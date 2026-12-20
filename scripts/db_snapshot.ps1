<#
.SYNOPSIS
  Snapshots rapidos de la base de datos de un proyecto Docker Compose del asistente.

.DESCRIPTION
  save/restore/list/remove usan bases de datos plantilla de PostgreSQL dentro de la misma
  instancia (CREATE DATABASE ... TEMPLATE ... STRATEGY FILE_COPY): copia a nivel de ficheros,
  segundos para decenas de MB. Los snapshots viven en el volumen del proyecto: `down -v` los borra.

  export/import usan pg_dump/pg_restore (formato custom) contra un fichero del host, para
  conservar datos fuera del volumen o moverlos entre proyectos.

  restore e import guardan antes el estado actual en el snapshot `prerestore` (deshacer con
  `restore prerestore`), salvo -NoBackup. Durante la operacion se paran api y ui si estaban en
  marcha y se vuelven a arrancar al terminar.

.EXAMPLE
  .\scripts\db_snapshot.ps1 save antes-prueba -Project db-dev-synthetic
  .\scripts\db_snapshot.ps1 restore antes-prueba -Project db-dev-synthetic
  .\scripts\db_snapshot.ps1 list -Project db-dev-synthetic
  .\scripts\db_snapshot.ps1 export -Project db-dev-synthetic            # BD actual a data\db_backup\
  .\scripts\db_snapshot.ps1 export antes-prueba -Project db-dev-synthetic # un snapshot a fichero
  .\scripts\db_snapshot.ps1 import -File data\db_backup\x.dump -Project otro
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('save', 'restore', 'list', 'remove', 'export', 'import')]
    [string]$Action,

    [Parameter(Position = 1)]
    [string]$Name,

    # Proyecto Compose (-p). Vacio = proyecto por defecto (entorno de desarrollo).
    [string]$Project,

    # Fichero del host para export/import.
    [string]$File,

    # save: sobrescribe un snapshot existente.
    [switch]$Force,

    # restore/import: no guardar el estado actual en `prerestore`.
    [switch]$NoBackup
)

$ErrorActionPreference = 'Stop'
$SnapPrefix = 'snap__'
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Invoke-Compose {
    $composeArgs = @('compose')
    if ($Project) { $composeArgs += @('-p', $Project) }
    $composeArgs += $args
    # $input reenvia a docker lo que llegue por la tuberia (SQL para psql).
    $input | & docker @composeArgs
    if ($LASTEXITCODE -ne 0) { throw "docker $($composeArgs -join ' ') termino con codigo $LASTEXITCODE" }
}

function Invoke-Psql([string]$Sql) {
    # Se conecta a la BD de mantenimiento `postgres` con el usuario del contenedor.
    $out = "SET client_min_messages = warning;`n$Sql" | Invoke-Compose exec -T db sh -c 'psql -X -q -At -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d postgres'
    return $out
}

function Get-SnapDb([string]$SnapName) {
    if (-not $SnapName) { throw "Falta el nombre del snapshot." }
    if ($SnapName -notmatch '^[a-z0-9_-]{1,40}$') {
        throw "Nombre no valido '$SnapName': usa minusculas, digitos, '_' o '-' (max. 40)."
    }
    return "$SnapPrefix$SnapName"
}

function Test-DbExists([string]$Db) {
    $r = Invoke-Psql "SELECT 1 FROM pg_database WHERE datname = '$Db';"
    return [bool]("$r".Trim())
}

function Stop-Connections([string[]]$Dbs) {
    $list = ($Dbs | ForEach-Object { "'$_'" }) -join ','
    Invoke-Psql "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE datname IN ($list) AND pid <> pg_backend_pid();" | Out-Null
}

function Copy-Db([string]$Source, [string]$Target, [string]$Comment) {
    Stop-Connections @($Source, $Target)
    Invoke-Psql @"
DROP DATABASE IF EXISTS "$Target" WITH (FORCE);
CREATE DATABASE "$Target" TEMPLATE "$Source" STRATEGY FILE_COPY;
COMMENT ON DATABASE "$Target" IS '$Comment';
"@ | Out-Null
}

function Save-Snapshot([string]$SnapName, [bool]$Overwrite) {
    $snapDb = Get-SnapDb $SnapName
    if ((Test-DbExists $snapDb) -and -not $Overwrite) {
        throw "El snapshot '$SnapName' ya existe. Usa -Force para sobrescribirlo."
    }
    $stamp = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK')
    Copy-Db $AppDb $snapDb "snapshot de $AppDb, $stamp"
    Write-Host "Snapshot '$SnapName' guardado ($stamp)."
}

function Invoke-WithAppStopped([scriptblock]$Body) {
    $running = @(Invoke-Compose ps --services --status running) | Where-Object { $_ -in @('api', 'ui') }
    if ($running.Count -gt 0) {
        Write-Host "Parando: $($running -join ', ')"
        Invoke-Compose stop @running | Out-Null
    }
    try { & $Body }
    finally {
        if ($running.Count -gt 0) {
            Write-Host "Arrancando: $($running -join ', ')"
            Invoke-Compose start @running | Out-Null
        }
    }
}

# --- Comprobaciones comunes ---------------------------------------------------------------
$dbRunning = @(Invoke-Compose ps --services --status running) -contains 'db'
if (-not $dbRunning) {
    $p = if ($Project) { "-p $Project " } else { '' }
    throw "El servicio db del proyecto no esta en marcha. Arrancalo con: docker compose ${p}up -d --wait db (con sus puertos, ver docs/entornos-docker.md)."
}
$AppDb = ("$(Invoke-Compose exec -T db printenv POSTGRES_DB)").Trim()
if (-not $AppDb) { throw "No se pudo leer POSTGRES_DB del contenedor db." }
$ProjectLabel = if ($Project) { $Project } else { '(por defecto)' }
Write-Host "Proyecto: $ProjectLabel | BD: $AppDb"

switch ($Action) {
    'list' {
        $rows = Invoke-Psql @"
SELECT substr(datname, $($SnapPrefix.Length + 1)) || ' | ' || pg_size_pretty(pg_database_size(oid)) || ' | ' || coalesce(shobj_description(oid, 'pg_database'), '')
FROM pg_database WHERE datname LIKE '$($SnapPrefix -replace '_', '\_')%' ORDER BY datname;
"@
        if ($rows) { $rows | ForEach-Object { Write-Host $_ } } else { Write-Host 'Sin snapshots.' }
    }
    'save' {
        Invoke-WithAppStopped { Save-Snapshot $Name $Force.IsPresent }
    }
    'restore' {
        $snapDb = Get-SnapDb $Name
        if (-not (Test-DbExists $snapDb)) { throw "No existe el snapshot '$Name'." }
        Invoke-WithAppStopped {
            if (-not $NoBackup -and $Name -ne 'prerestore') { Save-Snapshot 'prerestore' $true }
            Copy-Db $snapDb $AppDb "restaurada desde $Name, $((Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK'))"
            Write-Host "BD '$AppDb' restaurada desde '$Name'."
        }
    }
    'remove' {
        $snapDb = Get-SnapDb $Name
        if (-not (Test-DbExists $snapDb)) { throw "No existe el snapshot '$Name'." }
        Invoke-Psql "DROP DATABASE `"$snapDb`" WITH (FORCE);" | Out-Null
        Write-Host "Snapshot '$Name' eliminado."
    }
    'export' {
        $sourceDb = if ($Name) { Get-SnapDb $Name } else { $AppDb }
        if (-not (Test-DbExists $sourceDb)) { throw "No existe la BD '$sourceDb'." }
        if (-not $File) {
            $label = if ($Project) { $Project } else { 'default' }
            $what = if ($Name) { $Name } else { 'actual' }
            $File = Join-Path $RepoRoot "data\db_backup\$label-$what-$((Get-Date).ToString('yyyyMMddHHmmss')).dump"
        }
        $dir = Split-Path -Parent ([IO.Path]::GetFullPath($File))
        if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
        $tmp = "/tmp/db_snapshot_export.dump"
        Invoke-Compose exec -T db sh -c "pg_dump -Fc -U `$POSTGRES_USER -d $sourceDb -f $tmp"
        Invoke-Compose cp "db:$tmp" ([IO.Path]::GetFullPath($File)) | Out-Null
        Invoke-Compose exec -T db rm -f $tmp
        Write-Host "Exportada '$sourceDb' a $File"
    }
    'import' {
        if (-not $File -or -not (Test-Path $File)) { throw "Indica un fichero existente con -File." }
        $full = (Resolve-Path $File).Path
        $tmp = "/tmp/db_snapshot_import.dump"
        Invoke-WithAppStopped {
            if (-not $NoBackup) { Save-Snapshot 'prerestore' $true }
            Invoke-Compose cp $full "db:$tmp" | Out-Null
            Stop-Connections @($AppDb)
            Invoke-Psql "DROP DATABASE IF EXISTS `"$AppDb`" WITH (FORCE); CREATE DATABASE `"$AppDb`";" | Out-Null
            Invoke-Compose exec -T db sh -c "pg_restore --no-owner --exit-on-error -U `$POSTGRES_USER -d $AppDb $tmp"
            Invoke-Compose exec -T db rm -f $tmp
            Write-Host "BD '$AppDb' reemplazada con $File"
        }
    }
}
