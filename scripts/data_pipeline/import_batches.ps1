<#
.SYNOPSIS
    Importa los lotes de un manifiesto con la CLI existente backend/scripts/import_tickets.py
    (ejecutada con Docker Compose). Dry-run por defecto.

.DESCRIPTION
    - Verifica el SHA-256 y el tamaño de cada lote contra el manifiesto antes de importar.
    - Dry-run salvo que se indique -Apply.
    - Sin indexación (--no-index) y con el proveedor de embeddings desactivado.
    - Un informe JSON independiente por lote en reports/import/<dataset>/.
    - Se detiene ante el primer fallo; el código 3 (registros rechazados) solo se admite con
      -AllowRejections.
    - No escribe en PostgreSQL ni borra bases de datos o volúmenes: solo invoca la CLI.

    Una importación real de varios lotes puede dejar persistidos los lotes anteriores al fallo.
    Repetirla es idempotente (FR-003): los tickets ya importados se omiten.

.EXAMPLE
    .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\pilot-v1\manifest.json
    .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\pilot-v1\manifest.json -Apply
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Manifest,
    [switch]$Apply,
    [switch]$Index,
    [switch]$AllowRejections,
    [string]$ReportDir
)

$ErrorActionPreference = 'Stop'
if ($Index -and -not $Apply) { throw '-Index solo se admite junto con -Apply (el dry-run nunca llama al proveedor).' }
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$DataRoot = Join-Path $RepoRoot 'data'
$ReportsRoot = Join-Path $RepoRoot 'reports'

function ConvertTo-ContainerPath([string]$FullPath, [string]$Root, [string]$ContainerRoot) {
    $prefix = $Root.TrimEnd('\') + '\'
    if (-not $FullPath.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "La ruta '$FullPath' debe estar dentro de '$Root' (montada en el contenedor)."
    }
    return $ContainerRoot + '/' + ($FullPath.Substring($prefix.Length) -replace '\\', '/')
}

$ManifestPath = (Resolve-Path -LiteralPath $Manifest).Path
$manifestDoc = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifestDoc.canonical_schema_version -ne '1.0' -or -not $manifestDoc.batches -or -not $manifestDoc.source_system) {
    throw 'Manifiesto no valido: se esperaba schema 1.0, source_system y al menos un lote.'
}
$BatchDir = Split-Path -Parent $ManifestPath
$null = ConvertTo-ContainerPath $BatchDir $DataRoot '/data'

if (-not $ReportDir) {
    $ReportDir = Join-Path $ReportsRoot ('import\' + (($BatchDir.Substring($DataRoot.Length).Trim('\')) -replace '\\', '-'))
}
New-Item -ItemType Directory -Force -Path $ReportDir | Out-Null
$ReportDir = (Resolve-Path -LiteralPath $ReportDir).Path
$null = ConvertTo-ContainerPath $ReportDir $ReportsRoot '/reports'

function Assert-BatchIntegrity($Batch) {
    $path = Join-Path $BatchDir $Batch.file
    if (-not (Test-Path -LiteralPath $path)) { throw "Falta el lote $($Batch.file)." }
    $item = Get-Item -LiteralPath $path
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($item.Length -ne $Batch.size_bytes -or $hash -ne $Batch.sha256) {
        throw "El lote $($Batch.file) no coincide con el manifiesto (tamano o SHA-256)."
    }
}

foreach ($batch in $manifestDoc.batches) { Assert-BatchIntegrity $batch }
$mode = if ($Apply) { 'apply' } else { 'dry-run' }
$indexing = if ($Index) { 'CON indexacion (proveedor configurado en .env)' } else { 'sin indexacion, embeddings desactivados' }
Write-Host "Hashes verificados para $($manifestDoc.batches.Count) lote(s). Modo: $mode ($indexing)."
if ($Apply) {
    Write-Warning 'Importacion real: si un lote falla, los anteriores ya quedan persistidos; reejecutar es idempotente.'
}

$results = @()
Push-Location $RepoRoot
try {
    foreach ($batch in $manifestDoc.batches) {
        Assert-BatchIntegrity $batch
        $containerBatch = ConvertTo-ContainerPath (Join-Path $BatchDir $batch.file) $DataRoot '/data'
        $reportFile = Join-Path $ReportDir ("$mode-" + [IO.Path]::GetFileNameWithoutExtension($batch.file) + '.json')
        $containerReport = ConvertTo-ContainerPath $reportFile $ReportsRoot '/reports'
        $cliArgs = @('compose', 'run', '--rm')
        if (-not $Index) { $cliArgs += @('-e', 'EMBEDDING_PROVIDER=none', '-e', 'OPENAI_API_KEY=') }
        $cliArgs += @(
            'api', 'python', 'scripts/import_tickets.py',
            '--file', $containerBatch,
            '--source-system', $manifestDoc.source_system,
            '--report-file', $containerReport
        )
        if (-not $Apply) { $cliArgs += '--dry-run' } elseif (-not $Index) { $cliArgs += '--no-index' }

        Write-Host "== $($batch.file) ($($batch.tickets) tickets)"
        & docker @cliArgs
        $code = $LASTEXITCODE
        $results += [pscustomobject]@{ Batch = $batch.file; ExitCode = $code; Report = $reportFile }
        $allowed = ($code -eq 0) -or ($code -eq 3 -and $AllowRejections)
        if (-not $allowed) {
            $results | Format-Table -AutoSize | Out-String | Write-Host
            Write-Host "Detenido en $($batch.file): codigo de salida $code." -ForegroundColor Red
            exit $code
        }
    }
}
finally {
    Pop-Location
}

$results | Format-Table -AutoSize | Out-String | Write-Host
Write-Host "Informes por lote en: $ReportDir"
exit 0
