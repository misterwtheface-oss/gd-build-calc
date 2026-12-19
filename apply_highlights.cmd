<# :
@echo off
rem Grim Dawn stat highlights (GD Build Calculator): puts the downloaded tags_highlights.txt into the game.
rem Grim Dawn 1.3 reads text only from its Text_EN.arc archives, newest expansion first, and the first copy of a line
rem wins; so the list goes into the newest expansion's Text_EN.arc. Run it with the game closed. No list found = the
rem highlights are taken out again. Steam "Verify integrity of game files" also restores the original archive.
set "GD_HL_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex ([IO.File]::ReadAllText($env:GD_HL_SELF))"
pause
exit /b
#>
$ErrorActionPreference = "Stop"
$name = "tags_highlights.txt"

# the game folder: next to this script, or any Steam library
$roots = @((Split-Path -Parent $env:GD_HL_SELF), (Get-Location).Path)
try {
  $steam = (Get-ItemProperty "HKCU:\Software\Valve\Steam").SteamPath
  $roots += Join-Path $steam "steamapps\common\Grim Dawn"
  $vdf = Join-Path $steam "steamapps\libraryfolders.vdf"
  if (Test-Path $vdf) {
    foreach ($m in [regex]::Matches((Get-Content $vdf -Raw), '"path"\s+"([^"]+)"')) {
      $roots += Join-Path ($m.Groups[1].Value -replace '\\\\', '\') "steamapps\common\Grim Dawn"
    }
  }
} catch {}
$game = $roots | Where-Object { $_ -and (Test-Path (Join-Path $_ "ArchiveTool.exe")) } | Select-Object -First 1
if (-not $game) { $game = Read-Host "Grim Dawn folder not found. Paste the folder that holds Grim Dawn.exe" }
$tool = Join-Path $game "ArchiveTool.exe"
function Arc { $out = & $tool @args; if ($LASTEXITCODE -ne 0) { throw "ArchiveTool $($args[1]) failed ($LASTEXITCODE): $out" }; $out }
if (-not (Test-Path $tool)) { throw "ArchiveTool.exe not found in $game" }

# the newest expansion that has an English text archive (its text is read first)
$arc = "gdx3", "gdx2", "gdx1", "." | ForEach-Object { Join-Path $game "$_\resources\Text_EN.arc" } |
  Where-Object { Test-Path $_ } | Select-Object -First 1
try { [IO.File]::Open($arc, 'Open', 'ReadWrite', 'None').Close() } catch { throw "Close Grim Dawn first (it holds $arc open), then run this again." }

# the newest downloaded list (a browser may have named it "tags_highlights (2).txt")
$here = Split-Path -Parent $env:GD_HL_SELF
$downloads = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path
$list = @($here, $downloads) | Where-Object { $_ -and (Test-Path $_) } |
  ForEach-Object { Get-ChildItem $_ -Filter "tags_highlights*.txt" -File } |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1

# one backup of the untouched archive (a game patch replaces the archive: the next run backs up the new one)
$has = (Arc $arc -list) -contains $name
$bak = "$arc.before-highlights"
if (-not $has) { Copy-Item $arc $bak -Force }
if ($has) { Arc $arc -remove $name | Out-Null }

if ($list) {
  $stage = Join-Path $env:TEMP "gd_highlights"
  Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory $stage | Out-Null
  Copy-Item $list.FullName (Join-Path $stage $name)
  Push-Location $stage
  Arc $arc -add $name "." 9 | Out-Null
  Pop-Location
  Remove-Item $stage -Recurse -Force
  Arc $arc -compact | Out-Null
  if (-not ((Arc $arc -list) -contains $name)) { throw "The list did not go into $arc" }
  Write-Host "Highlights from $($list.Name) are in the game ($arc). Start Grim Dawn."
} else {
  Arc $arc -compact | Out-Null
  Write-Host "No tags_highlights.txt found in Downloads or next to this script: highlights removed from the game."
}
