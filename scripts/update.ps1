param(
  [int]$Days = 30,
  [switch]$Graph,
  [string]$Root = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'

$venv = Join-Path $Root '.venv'
$python = if (Test-Path (Join-Path $venv 'Scripts/python.exe')) { Join-Path $venv 'Scripts/python.exe' } else { 'python' }

# Ensure venv
if (-not (Test-Path $venv)) {
  Write-Host 'Creating virtual environment...'
  python -m venv $venv
}

# Install deps
Write-Host 'Installing dependencies...'
& $python -m pip install --upgrade pip > $null
& $python -m pip install -r (Join-Path $Root 'requirements.txt')

# Run fetcher
Write-Host 'Fetching updates...'
$feeds = (Join-Path $Root 'scripts/feeds.json')
$out = (Join-Path $Root 'data/updates.json')
$argsList = @('--days', $Days, '--feeds', $feeds, '--out', $out)
if ($Graph) { $argsList += '--graph' }
& $python (Join-Path $Root 'scripts/fetch_updates.py') @argsList

Write-Host 'Done.'
