param(
    [switch]$Watch
)

$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
$Apps = @('BaixarPort', 'LimparPorts')
$ExcludeFiles = @(
    '*.log', '*.pyc', '*.session', '*.session-journal',
    'telegram_config.json', 'telegram_sources.json',
    '.DS_Store', 'Thumbs.db'
)
$ExcludeDirs = @('__pycache__', '_baixarport_tmp', 'covers')

function Get-SdDriveRoot {
    foreach ($drv in @('D:', 'E:', 'F:', 'G:')) {
        if (Test-Path "$drv\Apps\BaixarPort") {
            return $drv
        }
    }
    return $null
}

function Invoke-SyncApps {
    $sdDrive = Get-SdDriveRoot
    if (-not $sdDrive) {
        Write-Host "[AVISO] Cartao SD Trimui nao encontrado (D:, E:, F:, G:)." -ForegroundColor Yellow
        return $false
    }
    $syncedAny = $false
    foreach ($app in $Apps) {
        $src = "$sdDrive\Apps\$app"
        $dst = Join-Path $RepoRoot "Apps\$app"
        if (-not (Test-Path $src)) {
            continue
        }
        if (-not (Test-Path $dst)) {
            New-Item -ItemType Directory -Path $dst -Force | Out-Null
        }

        $args = @(
            $src, $dst, '/E', '/XO', '/R:1', '/W:1',
            '/NFL', '/NDL', '/NJH', '/NJS', '/NP',
            '/XF'
        ) + $ExcludeFiles + @('/XD') + $ExcludeDirs

        & robocopy @args | Out-Null
        # robocopy exit codes 0..7 mean success (0 = no change, 1+ = files copied)
        if ($LASTEXITCODE -ge 8) {
            Write-Host "[ERRO] Falha ao sincronizar $app (codigo $LASTEXITCODE)" -ForegroundColor Red
        } elseif ($LASTEXITCODE -gt 0) {
            Write-Host "[SYNC] $app atualizado em C:\Projects\Trimui-Ports-Manager\Apps\$app" -ForegroundColor Green
            $syncedAny = $true
        }
    }
    return $syncedAny
}

$sdDrive = Get-SdDriveRoot
Write-Host "Sincronizando $sdDrive\Apps -> $RepoRoot\Apps..." -ForegroundColor Cyan
$changed = Invoke-SyncApps
if (-not $changed) {
    Write-Host "[OK] Tudo ja estava sincronizado." -ForegroundColor Gray
}

if (-not $Watch) {
    exit 0
}

Write-Host ""
Write-Host "Modo automatico ativo! Qualquer alteracao em $sdDrive\Apps\BaixarPort ou LimparPorts sera copiada para C:." -ForegroundColor Cyan
Write-Host "Pressione Ctrl+C para encerrar." -ForegroundColor DarkGray

$watchers = @()
if ($sdDrive) {
    foreach ($app in $Apps) {
        $path = "$sdDrive\Apps\$app"
        if (Test-Path $path) {
            $w = New-Object System.IO.FileSystemWatcher
            $w.Path = $path
            $w.IncludeSubdirectories = $true
            $w.NotifyFilter = [System.IO.NotifyFilters]'FileName, LastWrite, DirectoryName'
            $w.EnableRaisingEvents = $true
            $watchers += $w
        }
    }
}

$lastSync = [DateTime]::MinValue
try {
    while ($true) {
        $pending = $false
        foreach ($w in $watchers) {
            $res = $w.WaitForChanged([System.IO.WatcherChangeTypes]::All, 400)
            if (-not $res.TimedOut) {
                $name = $res.Name
                if ($name -and $name -notmatch '(__pycache__|\.log$|\.pyc$|\.session|covers\\)') {
                    $pending = $true
                }
            }
        }
        if ($pending -and (([DateTime]::Now - $lastSync).TotalSeconds -ge 1.0)) {
            Start-Sleep -Milliseconds 300
            Invoke-SyncApps | Out-Null
            $lastSync = [DateTime]::Now
        }
    }
} finally {
    foreach ($w in $watchers) {
        $w.Dispose()
    }
}
