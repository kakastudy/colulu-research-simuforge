<#
.SYNOPSIS
  Install the industrial-solver-forge skill into a DSH skill root (directory form).

.DESCRIPTION
  Copies assets/industrial-solver-forge/ into a skill root that DSH discovers by
  directory (no JavaScript, no profile mutation, no restart of the profile bundler):

      ~/.agents/skills/<name>/SKILL.md      (user-agents root)

  This is the same mechanism a hand-dropped skill uses, and it is the least
  invasive install: it cannot break an existing profile, and removal is a delete.

  For the bundle form (registered in a profile's cordis composition) see README.md;
  that path needs the application to be closed first.

.PARAMETER Target
  Destination directory. Default: $HOME\.agents\skills\industrial-solver-forge

.PARAMETER Force
  Overwrite an existing installation.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install.ps1 -Target D:\skills\industrial-solver-forge -Force
#>
[CmdletBinding()]
param(
  [string]$Target = (Join-Path $HOME '.agents\skills\industrial-solver-forge'),
  [switch]$Force
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$source = Join-Path $repo 'assets\industrial-solver-forge'
$skillName = 'industrial-solver-forge'

function Fail([string]$message, [string]$fix) {
  Write-Host "REFUSED: $message" -ForegroundColor Red
  if ($fix) { Write-Host "  fix: $fix" -ForegroundColor Yellow }
  exit 1
}

# --- preflight: check the source before touching the destination --------------
Write-Host "== preflight =="
if (-not (Test-Path $source)) { Fail "source skill directory not found: $source" "run this script from a full checkout of the repository" }

$skillFile = Join-Path $source 'SKILL.md'
if (-not (Test-Path $skillFile)) { Fail "SKILL.md missing in $source" "the skill body is incomplete; re-clone the repository" }

$bytes = [System.IO.File]::ReadAllBytes($skillFile)
if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) {
  Fail "SKILL.md starts with a UTF-8 BOM" "re-save the file as UTF-8 without BOM; a BOM makes the registry ignore the skill"
}

$text = [System.Text.Encoding]::UTF8.GetString($bytes)
if (-not $text.StartsWith('---')) { Fail "SKILL.md does not start with a YAML frontmatter fence" "line 1 must be exactly ---" }

$nameMatch = [regex]::Match($text, '(?m)^name:\s*(\S+)\s*$')
if (-not $nameMatch.Success) { Fail "SKILL.md frontmatter has no name" "the skill catalogue keys on this field" }
if ($nameMatch.Groups[1].Value -ne $skillName) {
  Fail "SKILL.md declares name '$($nameMatch.Groups[1].Value)', expected '$skillName'" "directory name and frontmatter name must agree"
}

$fileCount = (Get-ChildItem $source -Recurse -File).Count
Write-Host ("  source  : {0}" -f $source)
Write-Host ("  files   : {0}" -f $fileCount)
Write-Host ("  name    : {0} (matches directory)" -f $skillName)

# --- destination --------------------------------------------------------------
if (Test-Path $Target) {
  $existing = Get-ChildItem $Target -Recurse -File -ErrorAction SilentlyContinue
  if ($existing.Count -gt 0 -and -not $Force) {
    Fail "destination already holds $($existing.Count) file(s): $Target" "re-run with -Force to overwrite, or delete the directory first"
  }
  if ($Force) {
    Write-Host "  removing previous install: $Target"
    Remove-Item $Target -Recurse -Force
  }
}

$parent = Split-Path -Parent $Target
if (-not (Test-Path $parent)) {
  Write-Host "  creating skill root: $parent"
  New-Item -ItemType Directory -Force -Path $parent | Out-Null
}

# --- copy ---------------------------------------------------------------------
Write-Host "`n== install =="
Copy-Item -Path $source -Destination $Target -Recurse -Force
$installed = (Get-ChildItem $Target -Recurse -File)
Write-Host ("  installed {0} file(s) into {1}" -f $installed.Count, $Target)

# --- verify -------------------------------------------------------------------
Write-Host "`n== verify =="
$installedSkill = Join-Path $Target 'SKILL.md'
if (-not (Test-Path $installedSkill)) { Fail "copy finished but SKILL.md is missing at $installedSkill" "copy the directory again" }

$missing = @()
foreach ($required in @('references', 'templates', 'schemas', 'scripts', 'examples')) {
  if (-not (Test-Path (Join-Path $Target $required))) { $missing += $required }
}
if ($missing.Count -gt 0) {
  Write-Host ("  WARNING: missing subdirectories: {0}" -f ($missing -join ', ')) -ForegroundColor Yellow
} else {
  Write-Host "  subdirectories present: references, templates, schemas, scripts, examples"
}

# The bundle's own selftest is the strongest offline check available here.
$selftest = Join-Path $repo 'selftest\run-tests.mjs'
if (Test-Path $selftest) {
  Write-Host "  running the bundle selftest (offline consistency, conventions, demo solver)..."
  & node $selftest
  if ($LASTEXITCODE -ne 0) {
    Write-Host "  selftest FAILED - the installed copy is byte-identical to the source, so fix the source" -ForegroundColor Red
    exit 1
  }
} else {
  Write-Host "  (selftest not found; skipped)" -ForegroundColor Yellow
}

Write-Host @"

== done ==
Installed: $Target

How to confirm the model can see it:
  1. start a NEW session (the skill catalogue is built when a session starts);
  2. ask for the skill by name, or run  /$skillName
  3. the catalogue line should read:
       $skillName  -  industrial solver / simulation-system R&D, gates, iteration

The skill body is plain markdown + templates + scripts, so updating it is a copy:
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install.ps1 -Force

Remove it with:
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/uninstall.ps1
"@
