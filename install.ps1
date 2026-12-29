[CmdletBinding()]
param(
    [string]$TargetDir = (Join-Path $env:USERPROFILE ".agents\skills")
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$SkillsDir = Join-Path $RepoRoot "skills"

if (-not (Test-Path -LiteralPath $SkillsDir -PathType Container)) {
    Write-Error "skills directory not found: $SkillsDir"
    exit 1
}

if (-not (Test-Path -LiteralPath $TargetDir -PathType Container)) {
    New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
}

$SkillDirs = Get-ChildItem -LiteralPath $SkillsDir -Directory | Where-Object {
    Test-Path -LiteralPath (Join-Path $_.FullName "SKILL.md") -PathType Leaf
} | Sort-Object Name

$Failed = $false

foreach ($Skill in $SkillDirs) {
    $SourcePath = [System.IO.Path]::GetFullPath($Skill.FullName)
    $LinkPath = Join-Path $TargetDir $Skill.Name

    if (Test-Path -LiteralPath $LinkPath) {
        $Existing = Get-Item -LiteralPath $LinkPath -Force
        $IsLink = ($Existing.LinkType -eq "Junction") -or ($Existing.LinkType -eq "SymbolicLink")
        if (-not $IsLink) {
            Write-Host "[FAIL] $($Skill.Name): $LinkPath already exists and is not a junction/symlink" -ForegroundColor Red
            $Failed = $true
            continue
        }
        $ExistingTarget = @($Existing.Target)[0]
        if ($null -eq $ExistingTarget -or ([System.IO.Path]::GetFullPath($ExistingTarget) -ne $SourcePath)) {
            Write-Host "[FAIL] $($Skill.Name): $LinkPath points to '$ExistingTarget' instead of '$SourcePath'" -ForegroundColor Red
            $Failed = $true
            continue
        }
        $Action = "OK (existing)"
    } else {
        New-Item -ItemType Junction -Path $LinkPath -Target $SourcePath | Out-Null
        $Action = "linked"
    }

    # Resolve the link target before traversing ..\..\tools (Win32 collapses '..' lexically on junctions).
    $LinkItem = Get-Item -LiteralPath $LinkPath -Force
    $ResolvedTarget = [System.IO.Path]::GetFullPath(@($LinkItem.Target)[0])
    $ToolsPath = [System.IO.Path]::GetFullPath((Join-Path $ResolvedTarget "..\..\tools"))
    if (-not (Test-Path -LiteralPath $ToolsPath -PathType Container)) {
        Write-Host "[FAIL] $($Skill.Name): resolved target '$ResolvedTarget' cannot find tools at '$ToolsPath'" -ForegroundColor Red
        $Failed = $true
        continue
    }

    Write-Host "[ OK ] $($Skill.Name): $Action ($LinkPath -> $ResolvedTarget; tools verified)"
}

if ($Failed) {
    exit 1
}
