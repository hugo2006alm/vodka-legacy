<#
.SYNOPSIS
    Ready-to-run interactive launcher for LARP No-Mesh Edition (Volta / Pascal / RDNA 1).
    - Double-click `Play-LARP-NoMesh.cmd` (or run this script directly): on first run,
      drag & drop your game folder (or `game_scarlett_master.exe`) into the window!
    - Saves your choices in `vodka-nomesh-config.json` beside `vodka.exe` (delete it or
      pass `-Reconfigure` to run setup again).
    - Automatically creates persistent `data`, `cache`, and `logs` folders beside
      `vodka.exe` and auto-wires `shader-replace` and `fidelityfx` if present.
.EXAMPLE
    .\Launch-LARP-NoMesh.ps1
.EXAMPLE
    .\Launch-LARP-NoMesh.ps1 -GameExe "D:\Games\GTA6\game_scarlett_master.exe"
.EXAMPLE
    .\Launch-LARP-NoMesh.ps1 -DebugDred
#>
param(
    [string]$GameExe = '',
    [string]$LarpExe = (Join-Path $PSScriptRoot 'vodka.exe'),
    [string]$Adapter = '',
    [ValidateSet('series-s', 'series-x')]
    [string]$Console = 'series-s',
    [ValidatePattern('^(0|far|1|keep=[0-9]+)$')]
    [string]$ShadowMode = '',
    [ValidateSet('auto', 'xbox', 'ps', 'playstation', 'keys')]
    [string]$Prompts = '',
    [string]$Resolution = '',
    [ValidateSet('windowed', 'borderless')]
    [string]$DisplayMode = '',
    [int]$StreamBudget = 0,
    [ValidateRange(0, 1048576)]
    [int]$CardBudget = 0,
    [ValidateRange(-1, 60000)]
    [int]$PipelineWaitMs = -1,
    [switch]$DebugDred,
    [switch]$ViewLightTest,
    [switch]$Reconfigure
)

$ErrorActionPreference = 'Stop'

if (-not $ShadowMode -and $env:LARP_SKIP_SHADOW_MESH) { $ShadowMode = $env:LARP_SKIP_SHADOW_MESH }
if (-not $Prompts -and $env:LARP_PROMPTS) { $Prompts = $env:LARP_PROMPTS }
if (-not $Resolution -and $env:LARP_RESOLUTION) { $Resolution = $env:LARP_RESOLUTION }
if (-not $DisplayMode -and $env:LARP_DISPLAY_MODE) { $DisplayMode = $env:LARP_DISPLAY_MODE }

if (-not (Test-Path -LiteralPath $LarpExe -PathType Leaf)) {
    Write-Host "[ERROR] vodka.exe not found at: $LarpExe" -ForegroundColor Red
    Write-Host "Make sure you extracted the ENTIRE release zip and kept Play-LARP-NoMesh.cmd beside vodka.exe." -ForegroundColor Yellow
    exit 1
}

$LarpExe = (Resolve-Path -LiteralPath $LarpExe).ProviderPath
$larpDir = Split-Path -Parent $LarpExe
$configPath = Join-Path $larpDir 'vodka-nomesh-config.json'

function Resolve-GameExecutable([string]$rawInput) {
    $cleaned = $rawInput.Trim().Trim('"').Trim("'")
    if (-not $cleaned) { return $null }
    if (Test-Path -LiteralPath $cleaned -PathType Container) {
        $candidate = Join-Path $cleaned 'game_scarlett_master.exe'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return (Resolve-Path -LiteralPath $candidate).ProviderPath }
        return $null
    }
    if (Test-Path -LiteralPath $cleaned -PathType Leaf) {
        return (Resolve-Path -LiteralPath $cleaned).ProviderPath
    }
    return $null
}

# Load saved config if present
$saved = $null
if ((-not $Reconfigure) -and (Test-Path -LiteralPath $configPath -PathType Leaf)) {
    try {
        $saved = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        $saved = $null
    }
}

# Interactive first-run setup when -GameExe was not passed and no valid config exists
$resolvedGame = if ($GameExe) { Resolve-GameExecutable $GameExe } elseif ($saved -and $saved.gameExe) { Resolve-GameExecutable $saved.gameExe } else { $null }

if ($GameExe -and -not $resolvedGame) {
    throw "Game executable not found at the explicit path: $GameExe"
}

if (-not $resolvedGame -or $Reconfigure) {
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host "  LARP No-Mesh Edition - First-Time Setup" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host ""

    # Detect GPUs for helpful VRAM hint
    try {
        $gpus = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch 'Basic Display|Microsoft' }
        if ($gpus) {
            Write-Host "Detected GPU(s):" -ForegroundColor Gray
            foreach ($g in $gpus) {
                $vramGb = if ($g.AdapterRAM -gt 0) { [math]::Round($g.AdapterRAM / 1GB, 1) } else { '?' }
                Write-Host "  - $($g.Name)" -ForegroundColor White
            }
            Write-Host ""
        }
    } catch {}

    while (-not $resolvedGame) {
        Write-Host "Drag and drop your GAME FOLDER (or game_scarlett_master.exe) into this window, then press Enter:" -ForegroundColor Yellow
        $userPath = Read-Host "Game path"
        $resolvedGame = Resolve-GameExecutable $userPath
        if (-not $resolvedGame) {
            Write-Host "[!] Could not find game_scarlett_master.exe at that path. Please try again." -ForegroundColor Red
            Write-Host ""
        }
    }

    if ($Reconfigure -and -not $ShadowMode) {
        Write-Host ""
        Write-Host "Shadow quality preset:" -ForegroundColor Yellow
        Write-Host "  [1] 0    (Full shadows, recommended for correct lighting)"
        Write-Host "  [2] far  (Performance: skips distant cascades; may produce missing shadows)"
        Write-Host "  [3] 1    (Skip all shadow meshes, fastest)"
        $sChoice = (Read-Host "Choose 1/2/3 [default: 1]").Trim()
        $ShadowMode = switch ($sChoice) {
            '2' { 'far' }
            '3' { '1' }
            default { '0' }
        }
    }

    if ($Reconfigure -and -not $PSBoundParameters.ContainsKey('StreamBudget')) {
        Write-Host ""
        Write-Host "Optional streaming budget (MiB). Leave automatic for a baseline:" -ForegroundColor Yellow
        Write-Host "  Press Enter for auto, or enter an explicit positive budget for a controlled comparison."
        $vChoice = (Read-Host "Stream budget MB [Enter = auto]").Trim()
        $parsedBudget = 0
        if ([int]::TryParse($vChoice, [ref]$parsedBudget) -and $parsedBudget -gt 0) {
            $StreamBudget = $parsedBudget
        } elseif ($vChoice) {
            Write-Warning "Invalid streaming budget; using automatic."
        }
    }

    if (-not $ShadowMode) { $ShadowMode = '0' }
    if (-not $Prompts) { $Prompts = 'auto' }

    $cfgObj = [ordered]@{
        gameExe      = $resolvedGame
        shadowMode   = $ShadowMode
        resolution   = $Resolution
        streamBudget = $StreamBudget
        displayMode  = $DisplayMode
        prompts      = $Prompts
        console      = $Console
    }
    $cfgObj | ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding UTF8
    Write-Host ""
    Write-Host "Saved settings to: $configPath" -ForegroundColor Green
    Write-Host "(You can edit resolution/streamBudget anytime in that JSON file, or run with -Reconfigure.)" -ForegroundColor Gray
    Write-Host ""
} else {
    if (-not $ShadowMode) { $ShadowMode = if ($saved -and $saved.shadowMode) { [string]$saved.shadowMode } else { '0' } }
    if (-not $Prompts)    { $Prompts    = if ($saved -and $saved.prompts)    { [string]$saved.prompts }    else { 'auto' } }
    if (-not $DisplayMode -and $saved -and $saved.displayMode -in @('windowed', 'borderless')) { $DisplayMode = [string]$saved.displayMode }
    if (-not $Resolution -and $saved -and $saved.resolution) { $Resolution = [string]$saved.resolution }
    if (-not $PSBoundParameters.ContainsKey('Console') -and $saved -and $saved.console -in @('series-s', 'series-x')) {
        $Console = [string]$saved.console
    }
    if (-not $PSBoundParameters.ContainsKey('StreamBudget') -and $saved -and $saved.streamBudget) {
        $parsedBudget = 0
        if ([int]::TryParse([string]$saved.streamBudget, [ref]$parsedBudget) -and $parsedBudget -ge 0) {
            $StreamBudget = $parsedBudget
        } else {
            Write-Warning "Invalid saved streaming budget; using automatic."
        }
    }
}

$gameDir = Split-Path -Parent $resolvedGame

# Ensure persistent home / save data / shader cache / logs directories beside vodka.exe
$dataDir  = if ([string]::IsNullOrWhiteSpace($env:LARP_DATA_DIR)) { Join-Path $larpDir 'data' } else { $env:LARP_DATA_DIR }
$cacheDir = if ([string]::IsNullOrWhiteSpace($env:LARP_CACHE_DIR)) { Join-Path $larpDir 'cache' } else { $env:LARP_CACHE_DIR }
$logsDir  = Join-Path $larpDir 'logs'
foreach ($dir in @($dataDir, $cacheDir, $logsDir)) {
    [System.IO.Directory]::CreateDirectory($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($dir)) | Out-Null
}

$env:LARP_HOME = $larpDir
$env:LARP_DATA_DIR = $dataDir
$env:LARP_CACHE_DIR = $cacheDir
$env:LARP_GAME_DIR = $gameDir

# Auto-wire bundled runtime folders if present beside vodka.exe
$shaderReplace = Join-Path $larpDir 'shader-replace'
if ((Test-Path -LiteralPath $shaderReplace -PathType Container) -and [string]::IsNullOrWhiteSpace($env:LARP_SHADER_REPLACE)) { $env:LARP_SHADER_REPLACE = $shaderReplace }

$fsrDir = Join-Path $larpDir 'fsr'
if ((Test-Path -LiteralPath $fsrDir -PathType Container) -and [string]::IsNullOrWhiteSpace($env:LARP_FSR_PATH)) { $env:LARP_FSR_PATH = $fsrDir }


if ($Adapter) { $env:LARP_ADAPTER = $Adapter }
if ($Resolution) { $env:LARP_RESOLUTION = $Resolution }
if ($DisplayMode) { $env:LARP_DISPLAY_MODE = $DisplayMode }
if ([string]::IsNullOrWhiteSpace($env:LARP_ALLOW_NO_RT)) { $env:LARP_ALLOW_NO_RT = '1' }
$env:LARP_SKIP_SHADOW_MESH = $ShadowMode
$env:LARP_PROMPTS = $Prompts
if ([string]::IsNullOrWhiteSpace($env:LARP_DSP_REVERB)) { $env:LARP_DSP_REVERB = '1' }

if ($PipelineWaitMs -ge 0) { $env:LARP_PIPELINE_WAIT_MS = [string]$PipelineWaitMs }

if ($ViewLightTest) {
    $env:LARP_AMBIENT_WORLD_CACHE = '1'
    $env:LARP_FRAME_GENERATION = 'off'
}

if ($DebugDred) {
    $env:LARP_D3D12_DRED = '1'
    $env:LARP_D3D12_DEBUG = '1'
}

$argList = @('run', '--execute', '--console', $Console)
if ($StreamBudget -gt 0) {
    $argList += @('--stream-budget', "$StreamBudget")
}
if ($CardBudget -gt 0) {
    $argList += @('--card-budget', "$CardBudget")
}
$argList += $resolvedGame

$stamp = '{0}-{1}' -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'), $PID
$logPrefix = if ($DebugDred) { 'dred' } else { 'larp' }
$logFile = Join-Path $logsDir "$logPrefix-$stamp.log"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Launching Vodka No-Mesh" -ForegroundColor Cyan
Write-Host "  Game    : $resolvedGame"
Write-Host "  Saves   : $dataDir"
Write-Host "  Cache   : $cacheDir"
Write-Host "  Log     : $logFile"
Write-Host "  Shadows : $ShadowMode | Console: $Console | StreamBudget: $(if ($StreamBudget -gt 0) { "$StreamBudget MB" } else { 'auto' })"
Write-Host "  CardBudget: $(if ($CardBudget -gt 0) { "$CardBudget MB" } else { 'auto' }) | PipelineWait: $(if ($env:LARP_PIPELINE_WAIT_MS) { "$env:LARP_PIPELINE_WAIT_MS ms" } else { 'default' })"
if ($ViewLightTest) { Write-Host "  Experiment: world light cache only (FG off)" -ForegroundColor Yellow }
Write-Host "  Keys    : F10=Settings, F9=FPS Overlay, F7=First-Person; Alt+Enter=Fullscreen"
Write-Host "============================================================" -ForegroundColor Cyan

# Always record stderr/stdout to logs\ so crashes never leave an empty logs folder (#13)
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $LarpExe @argList 2>&1 | Tee-Object -LiteralPath $logFile
$exitCode = $LASTEXITCODE
$ErrorActionPreference = $prevEap

if ($exitCode -ne 0) {
    Write-Host ""
    Write-Host "[!] vodka.exe exited with code $exitCode" -ForegroundColor Red
    Write-Host "    Full log saved to: $logFile" -ForegroundColor Yellow
    if (-not $DebugDred) {
        Write-Host "    To capture a GPU crash DRED log, run: .\Play-LARP-NoMesh.cmd -DebugDred" -ForegroundColor Yellow
    }
    exit $exitCode
}
