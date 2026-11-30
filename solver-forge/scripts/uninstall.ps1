<#
.SYNOPSIS
  Remove the industrial-solver-forge skill from a DSH skill root.

.DESCRIPTION
  Deletes the installed skill directory. Refuses to delete anything that does not
  look like this skill (SKILL.md whose frontmatter name is industrial-solver-forge),
  so a mistyped -Target cannot take out an unrelated directory.

.PARAMETER Target
  Installed skill directory. Default: $HOME\.agents\skills\industrial-solver-forge

.PARAMETER Force
  Skip the confirmation prompt.
#>
[CmdletBinding()]
param(
  [string]$Target = (Join-Path $HOME '.agents\skills\industrial-solver-forge'),
  [switch]$Force
)

$ErrorActionPreference = 'Stop'
$skillName = 'industrial-solver-forge'

if (-not (Test-Path $Target)) {
  Write-Host "nothing to remove: $Target does not exist" -ForegroundColor Yellow
  exit 0
}

$resolved = (Resolve-Path $Target).Path
$skillFile = Join-Path $resolved 'SKILL.md'
if (-not (Test-Path $skillFile)) {
  Write-Host "REFUSED: $resolved has no SKILL.md, so it is not an installed skill" -ForegroundColor Red
  Write-Host "  (nothing was deleted; point -Target at the skill directory itself)" -ForegroundColor Yellow
  exit 1
}

$text = [System.Text.Encoding]::UTF8.GetString([System.IO.File]::ReadAllBytes($skillFile))
$nameMatch = [regex]::Match($text, '(?m)^name:\s*(\S+)\s*$')
if (-not $nameMatch.Success -or $nameMatch.Groups[1].Value -ne $skillName) {
  Write-Host "REFUSED: $resolved does not declare name: $skillName (found '$($nameMatch.Groups[1].Value)')" -ForegroundColor Red
  Write-Host "  refusing to delete a directory that belongs to another skill" -ForegroundColor Yellow
  exit 1
}

$fileCount = (Get-ChildItem $resolved -Recurse -File).Count
Write-Host "about to delete $fileCount file(s):"
Write-Host "  $resolved"

if (-not $Force) {
  $answer = Read-Host "type 'yes' to delete"
  if ($answer -ne 'yes') {
    Write-Host "cancelled; nothing was deleted"
    exit 0
  }
}

Remove-Item $resolved -Recurse -Force
Write-Host "removed $resolved"
Write-Host "start a new session for the catalogue to drop the skill."
