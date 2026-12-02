param(
    [string]$InputFolder = "",
    [int]$Workers = 1,
    [switch]$Debug,
    [switch]$Help
)

# ---------------------------------------------------------
# HELP
# ---------------------------------------------------------
if ($Help) {
    Write-Host ""
    Write-Host "PupilFear Gaze Fixation Correction"
    Write-Host "=============================================================="
    Write-Host ""
    Write-Host "DESCRIPTION:"
    Write-Host "  Recursively scans a directory for '*_physio.tsv.gz' files"
    Write-Host "  and runs:"
    Write-Host "     pupilfear fix-gaze <file>"
    Write-Host ""
    Write-Host "  Files are corrected in-place."
    Write-Host "  If the output file equals the input file,"
    Write-Host "  the BIDS sidecar JSON will be updated with a Processing entry."
    Write-Host ""
    Write-Host "USAGE:"
    Write-Host "  ./pf_fix_gaze.ps1 -InputFolder <path> [-Workers <n>] [-Debug]"
    Write-Host ""
    Write-Host "OPTIONS:"
    Write-Host "  -Workers   Number of parallel workers (PowerShell 7+ only)"
    Write-Host "  -Debug     Print commands but do not execute"
    Write-Host ""
    Write-Host "EXAMPLE:"
    Write-Host "  ./pf_fix_gaze.ps1 -InputFolder 'C:\PupilFear\Converted Datasets\LSOA' -Workers 4"
    Write-Host ""
    Write-Host "=============================================================="
    Write-Host ""
    exit 0
}

# ---------------------------------------------------------
# VALIDATION
if ([string]::IsNullOrWhiteSpace($InputFolder)) {
    Write-Host "ERROR: -InputFolder is required." -ForegroundColor Red
    exit 1
}

if (!(Test-Path $InputFolder)) {
    Write-Host "ERROR: Path does not exist: $InputFolder" -ForegroundColor Red
    exit 1
}

$resolvedPath = (Resolve-Path $InputFolder).Path
$isFile = Test-Path $resolvedPath -PathType Leaf
$isDir  = Test-Path $resolvedPath -PathType Container

Write-Host ""
Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host " PupilFear Gaze Fixation Correction" -ForegroundColor Cyan
Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host ""

Write-Host "Input path  : " -NoNewline
Write-Host $resolvedPath -ForegroundColor White

Write-Host "Workers     : " -NoNewline
Write-Host $Workers -ForegroundColor White
Write-Host ""

# ---------------------------------------------------------
# FIND FILES
$files = @()

if ($isFile) {
    # If user passed a qc_summary.tsv, read it and pick input_file where apply_fix == True
    $leaf = [System.IO.Path]::GetFileName($resolvedPath)

    if ($leaf -ieq "qc_summary.tsv") {
        Write-Host "Detected qc_summary.tsv. Selecting rows where apply_fix == True ..."
        $qcDir = Split-Path -Parent $resolvedPath

        $rows = Import-Csv -Path $resolvedPath -Delimiter "`t"

        if (-not $rows) {
            Write-Host "No rows found in qc_summary.tsv."
            exit 0
        }

        # Handle possible header casing (apply_fix vs Apply_fix) robustly
        $selected = $rows | Where-Object {
            $af = $_.apply_fix
            if ($null -eq $af) { $af = $_.Apply_fix }
            if ($null -eq $af) { $af = $_.APPLY_FIX }
            # Accept True/TRUE/true/1/$true
            ($af -is [bool] -and $af) -or
            ($af -isnot [bool] -and ($af.ToString().Trim() -match '^(?i:true|1|yes|y)$'))
        }

        # Extract input_file column robustly
        $paths = $selected | ForEach-Object {
            $p = $_.input_file
            if ($null -eq $p) { $p = $_.Input_file }
            if ($null -eq $p) { $p = $_.INPUT_FILE }
            $p
        } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Unique

        if ($paths.Count -eq 0) {
            Write-Host "No rows with apply_fix == True (or missing input_file)."
            exit 0
        }

        # Resolve relative paths against qc_summary.tsv directory; keep only existing files
        foreach ($p in $paths) {
            $pTrim = $p.Trim()
            $full = if ([System.IO.Path]::IsPathRooted($pTrim)) {
                $pTrim
            } else {
                Join-Path $qcDir $pTrim
            }

            if (Test-Path $full -PathType Leaf) {
                $files += Get-Item $full
            } else {
                Write-Host "WARNING: input_file does not exist (skipping): $full" -ForegroundColor Yellow
            }
        }

        if ($files.Count -eq 0) {
            Write-Host "No existing files to process after filtering."
            exit 0
        }

        Write-Host "Selected $($files.Count) files from qc_summary.tsv."
        Write-Host ""
    }
    else {
        Write-Host "ERROR: If you pass a file, it must be named qc_summary.tsv" -ForegroundColor Red
        exit 1
    }
}
elseif ($isDir) {
    # Original behavior: recurse for *_physio.tsv.gz
    $InputFolder = $resolvedPath
    $files = Get-ChildItem -Path $InputFolder -Recurse -Filter "*_physio.tsv.gz"

    if ($files.Count -eq 0) {
        Write-Host "No *_physio.tsv.gz files found."
        exit 0
    }

    Write-Host "Found $($files.Count) files."
    Write-Host ""
}
else {
    Write-Host "ERROR: Input path is neither a file nor a directory: $resolvedPath" -ForegroundColor Red
    exit 1
}

# ---------------------------------------------------------
# PARALLEL OR SEQUENTIAL
# ---------------------------------------------------------
$useParallel = ($Workers -gt 1) -and ($PSVersionTable.PSVersion.Major -ge 7)

if ($useParallel) {

    $files | ForEach-Object -Parallel {

        param($Debug)

        $file = $_.FullName
        $cmd = "pupilfear fix-gaze `"$file`""

        if ($Debug) {
            Write-Host "[DEBUG] $cmd"
        } else {
            Write-Host "Processing: $file"
            & pupilfear fix-gaze "$file"
        }

    } -ThrottleLimit $Workers -ArgumentList $Debug

} else {

    foreach ($f in $files) {

        $file = $f.FullName
        $cmd = "pupilfear fix-gaze `"$file`""

        if ($Debug) {
            Write-Host "[DEBUG] $cmd"
            continue
        }

        Write-Host "Processing: $file"
        pupilfear fix-gaze "$file"
    }
}

Write-Host ""
Write-Host "Done."
