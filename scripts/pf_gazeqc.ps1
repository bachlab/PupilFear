param(
    [string]$InputFolder = "",
    [string]$OutputFolder = "",
    [int]$Workers = 1,
    [switch]$SkipExisting,
    [switch]$Help,
    [switch]$Debug
)


# ---------------------------------------------------------
# HELP MESSAGE
if ($Help) {
    Write-Host ""
    Write-Host "PupilFear GazeQC Runner"
    Write-Host "=============================================================="
    Write-Host ""
    Write-Host "DESCRIPTION:"
    Write-Host "  Recursively scans an input folder for '*_physio.tsv.gz' files"
    Write-Host "  and generates gaze QC plots by calling:"
    Write-Host "    pupilfear gaze-qc --out <png> <tsv.gz>"
    Write-Host ""
    Write-Host "USAGE:"
    Write-Host "  ./pf_gazeqc.ps1 -InputFolder <path> -OutputFolder <path>"
    Write-Host "                 [-Workers <n>]"
    Write-Host "                 [-SkipExisting]"
    Write-Host "                 [-Debug]"
    Write-Host ""
    Write-Host "REQUIRED PARAMETERS:"
    Write-Host "  -InputFolder     Root folder to scan (e.g. a dataset folder)"
    Write-Host "                  Example:"
    Write-Host "                    C:\PupilFear\Converted Datasets\DoxMem2"
    Write-Host ""
    Write-Host "  -OutputFolder    Folder where PNGs will be written."
    Write-Host "                  The folder structure under InputFolder is preserved."
    Write-Host ""
    Write-Host "OPTIONAL PARAMETERS:"
    Write-Host "  -Workers         Parallel workers (PowerShell 7+ only)."
    Write-Host "                  Default: 1 (sequential)."
    Write-Host ""
    Write-Host "  -SkipExisting    If set, skips PNGs that already exist."
    Write-Host ""
    Write-Host "  -Debug           Prints planned commands but does not run python."
    Write-Host ""
    Write-Host "OUTPUT:"
    Write-Host "  For each input file:"
    Write-Host "    <InputFolder>\sub-XX\ses-YY\...\*_physio.tsv.gz"
    Write-Host "  writes:"
    Write-Host "    <OutputFolder>\sub-XX\ses-YY\...\*_physio.png"
    Write-Host ""
    Write-Host "EXAMPLES:"
    Write-Host ""
    Write-Host "  Basic run:"
    Write-Host "    ./pf_gazeqc.ps1 -InputFolder 'C:\PupilFear\Converted Datasets\DoxMem2' -OutputFolder 'C:\PupilFear\GazeQC\DoxMem2'"
    Write-Host ""
    Write-Host "  Skip existing outputs:"
    Write-Host "    ./pf_gazeqc.ps1 -InputFolder 'C:\PupilFear\...\DoxMem2' -OutputFolder 'C:\PupilFear\...\GazeQC\DoxMem2' -SkipExisting"
    Write-Host ""
    Write-Host "  Parallel (PowerShell 7+):"
    Write-Host "    ./pf_gazeqc.ps1 -InputFolder 'C:\PupilFear\...\DoxMem2' -OutputFolder 'C:\PupilFear\...\GazeQC\DoxMem2' -Workers 6"
    Write-Host ""
    Write-Host "=============================================================="
    Write-Host ""
    exit 0
}

# ---------------------------------------------------------
# BASIC VALIDATION
if ([string]::IsNullOrWhiteSpace($InputFolder) -or [string]::IsNullOrWhiteSpace($OutputFolder)) {
    Write-Host "ERROR: -InputFolder and -OutputFolder are required. Use -Help for usage." -ForegroundColor Red
    exit 1
}

if (!(Test-Path $InputFolder)) {
    Write-Host "ERROR: InputFolder does not exist: $InputFolder" -ForegroundColor Red
    exit 1
}

# Resolve input and output
$InputFolder = (Resolve-Path $InputFolder).Path

if (!(Test-Path $OutputFolder)) {
    New-Item -ItemType Directory -Path $OutputFolder -Force | Out-Null
}
$OutputFolder = (Resolve-Path $OutputFolder).Path

Write-Host "Input folder : $InputFolder"
Write-Host "Output folder: $OutputFolder"
Write-Host "Workers      : $Workers"
Write-Host "SkipExisting : $SkipExisting"
Write-Host "Debug        : $Debug"
Write-Host ""

# ---------------------------------------------------------
# HELPERS
function Get-RelativePath([string]$Base, [string]$Full) {
    $b = $Base.TrimEnd('\')
    $f = $Full
    if ($f.StartsWith($b, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $f.Substring($b.Length).TrimStart('\')
    }
    return $Full
}

function Map-ToOutputPng([string]$InputRoot, [string]$OutputRoot, [string]$FileFullName) {
    $rel = Get-RelativePath -Base $InputRoot -Full $FileFullName
    $relPng = $rel -replace "\.tsv\.gz$", ".png"
    return Join-Path $OutputRoot $relPng
}

function Ensure-ParentDir([string]$PathLike) {
    $dir = Split-Path $PathLike -Parent
    if (!(Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
}

function Get-SubSesFromPath([string]$path) {
    $sub = ""
    $ses = ""

    if ($path -match 'sub-([A-Za-z0-9]+)') { $sub = "sub-$($matches[1])" }
    if ($path -match 'ses-([A-Za-z0-9]+)') { $ses = "ses-$($matches[1])" }

    return @{ sub=$sub; ses=$ses }
}

function Strip-Ansi([string]$s) {
    if ($null -eq $s) { return $s }
    $esc = [char]27
    return ($s -replace "$esc\[[0-9;]*m", "")
}

function Parse-QCFromOutput($lines) {
    $textLines = @($lines | ForEach-Object { $_.ToString() })

    $qcLine = $textLines | Where-Object { $_ -match 'QC flag:' } | Select-Object -Last 1

    $flag = "NA"
    $reason = "QC line not found"

    if ($qcLine) {
        $qcLineClean = (Strip-Ansi $qcLine).Trim()

        if ($qcLineClean -match 'QC flag:\s*(True|False)\s*\|\s*reason:\s*(.+)$') {
            $flag = $matches[1]
            $reason = (Strip-Ansi $matches[2]).Trim()
        }
    }

    return @{ flag=$flag; reason=$reason; qcLine=$qcLine }
}

# ---------------------------------------------------------
# FIND FILES
$files = Get-ChildItem -Path $InputFolder -Recurse -Filter "*_physio.tsv.gz"
if ($files.Count -eq 0) {
    Write-Host "No '*_physio.tsv.gz' files found under: $InputFolder" -ForegroundColor Yellow
    exit 0
}

Write-Host "Found $($files.Count) files."
Write-Host ""

# init summary file
$SummaryTsv = Join-Path $OutputFolder "qc_summary.tsv"
if (-not (Test-Path $SummaryTsv)) {
    "subject`tsession`tflag`treason`tinput_file`toutput_png" |
        Out-File -FilePath $SummaryTsv -Encoding utf8
}

# ---------------------------------------------------------
# PROCESSING
foreach ($file in $files) {

    $inFile = $file.FullName

    # basename only
    $baseName = [System.IO.Path]::GetFileNameWithoutExtension(
                    [System.IO.Path]::GetFileNameWithoutExtension($file.Name)
                )

    $outFile = Join-Path $OutputFolder ($baseName + ".png")

    if ($SkipExisting -and (Test-Path $outFile)) {
        Write-Host "Skipping existing: $outFile"
        continue
    }

    Write-Host "IN : $inFile"
    Write-Host "OUT: $outFile"

    if ($Debug) {
        Write-Host "[DEBUG] pupilfear gaze-qc --out `"$outFile`" `"$inFile`""
        continue
    }

    # Capture stdout + stderr
    $lines = & pupilfear gaze-qc --out "$outFile" "$inFile" 2>&1

    # Echo python output to console (so you still see everything)
    $lines | ForEach-Object { Write-Host $_ }

    # Parse IDs + QC
    $ids = Get-SubSesFromPath $inFile
    $qc  = Parse-QCFromOutput $lines

    $sub = $ids.sub
    $ses = $ids.ses
    $flag = $qc.flag
    $reason = $qc.reason

    # Append to summary TSV
    "$sub`t$ses`t$flag`t$reason`t$inFile`t$outFile" |
        Out-File -FilePath $SummaryTsv -Append -Encoding utf8
}


Write-Host ""
Write-Host "Done."
