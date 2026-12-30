param(
    [switch]$Check
)

$ErrorActionPreference = "Stop"

# Every user-facing or reference document built from LaTeX.
$targets = @(
    @{ Dir = $PSScriptRoot; Name = "user-guide" },
    @{ Dir = (Join-Path $PSScriptRoot "templates"); Name = "userguide" }
)

foreach ($t in $targets) {
    $tex = Join-Path $t.Dir ($t.Name + ".tex")
    $pdf = Join-Path $t.Dir ($t.Name + ".pdf")

    if (-not (Test-Path $tex)) {
        throw "$tex is missing"
    }

    if ($Check) {
        if (-not (Test-Path $pdf)) {
            throw "$pdf is missing; run .\docs\build.ps1"
        }
        if ((Get-Item $pdf).LastWriteTimeUtc -lt (Get-Item $tex).LastWriteTimeUtc) {
            throw "$pdf is older than $tex; run .\docs\build.ps1"
        }
        continue
    }

    Push-Location $t.Dir
    $previous = $ErrorActionPreference
    try {
        # Native tools write progress to stderr; do not let that terminate the
        # build. The exit code is the authority.
        $ErrorActionPreference = "Continue"
        $log = latexmk -pdf -interaction=nonstopmode -halt-on-error ($t.Name + ".tex") 2>&1
        $code = $LASTEXITCODE
        if ($code -ne 0) {
            $log | Out-Host
        }
    }
    finally {
        $ErrorActionPreference = $previous
        Pop-Location
    }
    if ($code -ne 0) {
        throw "latexmk failed for $tex"
    }
}

if ($Check) {
    Write-Host "docs up to date"
}
else {
    Write-Host "built docs"
}
