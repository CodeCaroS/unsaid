<#
.SYNOPSIS
  Updates unsaid: pulls the newest version, rebuilds the image and restarts the containers. The queue is kept.

.DESCRIPTION
  Start it with update.cmd (double-click) in the unsaid folder. What happens:
    1. git pull (only fast-forward; local changes stop the update).
    2. The new image is built while the old containers keep working.
    3. Restart. Queue, results, uploads and the Whisper model live in Docker volumes and in .\results,
       which a rebuild does not touch. If a video is being read at that moment, the worker puts it back
       into the queue on shutdown and reads it again from the start after the restart.
  If the queue is busy, you choose: restart now, or wait until the queue is empty and restart then.

.PARAMETER WhenIdle
  Do not ask: build now, restart once nothing is waiting or running.
.PARAMETER Now
  Do not ask: restart right after the build, even if a video is being read.
.PARAMETER UpdateYtDlp
  Also pull the newest yt-dlp into the image (helps when links from a site suddenly fail).
.PARAMETER Shortcut
  Only put an "Update unsaid" shortcut on the desktop, then stop.
#>
[CmdletBinding()]
param([switch]$WhenIdle, [switch]$Now, [switch]$UpdateYtDlp, [switch]$Shortcut)

# Native tools (git, docker) write progress to stderr; their exit codes are checked by hand instead
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Say($text, $color = "Gray") { Write-Host $text -ForegroundColor $color }
function Fail($text) { Say "`n$text" "Red"; exit 1 }

if ($Shortcut) {
  $lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Update unsaid.lnk"
  $shell = New-Object -ComObject WScript.Shell
  $s = $shell.CreateShortcut($lnk)
  $s.TargetPath = Join-Path $root "update.cmd"
  $s.WorkingDirectory = $root
  $s.Description = "Pull, rebuild and restart unsaid; the queue is kept"
  $s.Save()
  Say "Shortcut created: $lnk" "Green"
  exit 0
}

# ------------------------------------------------------------------ checks

foreach ($tool in "git", "docker") {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Fail "$tool was not found. Is it installed and on the PATH?" }
}
cmd /c "docker info >nul 2>&1"
if ($LASTEXITCODE -ne 0) { Fail "Docker is not running. Start Docker Desktop and try again." }
if (-not (Test-Path (Join-Path $root ".git"))) { Fail "$root is not a git checkout, so there is nothing to pull. Clone unsaid with git first (see README)." }

function QueueCounts {
  # "pending: 3, running: 1, done: 40, failed: 0, duplicate: 2" from the worker; nothing if it is not running
  $line = cmd /c "docker compose exec -T worker unsaid-queue status 2>nul" | Select-Object -First 1
  $counts = @{ pending = 0; running = 0 }
  if ($LASTEXITCODE -eq 0 -and $line) {
    foreach ($part in ($line -split ",")) {
      $k, $v = $part.Trim() -split ":\s*"
      if ($v -match "^\d+$") { $counts[$k] = [int]$v }
    }
  }
  return $counts
}

# ------------------------------------------------------------------ 1. pull

Say "unsaid update in $root`n" "Cyan"
$before = (git rev-parse --short HEAD).Trim()
git pull --ff-only
if ($LASTEXITCODE -ne 0) { Fail "git pull failed (local changes or a diverged branch?). Nothing was changed." }
$after = (git rev-parse --short HEAD).Trim()
if ($before -eq $after) { Say "Already the newest version ($after)." } else { Say "Updated $before -> ${after}:"; git log --oneline "$before..$after" }

# ------------------------------------------------------------------ 2. build while the old containers keep working

Say "`nBuilding the image. The queue keeps working meanwhile ..." "Cyan"
$buildArgs = @("compose", "build")
if ($UpdateYtDlp) { $buildArgs += @("--build-arg", "YTDLP_UPDATE=1") }
& docker @buildArgs
if ($LASTEXITCODE -ne 0) { Fail "The build failed. The running containers were not touched." }

# ------------------------------------------------------------------ 3. restart, now or when the queue is empty

$q = QueueCounts
$open = $q.pending + $q.running
if ($open -gt 0 -and -not $Now -and -not $WhenIdle) {
  Say "`nThe queue is busy: $($q.running) running, $($q.pending) waiting." "Yellow"
  Say "  [1] Restart now. The video being read goes back into the queue and starts over; nothing is lost."
  Say "  [2] Wait until the queue is empty, then restart (this window has to stay open)."
  Say "  [3] Not now. The new image is built; the next 'docker compose up -d' or this script uses it."
  $choice = Read-Host "Choose 1, 2 or 3"
  switch ($choice) {
    "1" { $Now = $true }
    "2" { $WhenIdle = $true }
    default { Say "Nothing restarted." ; exit 0 }
  }
}
if ($WhenIdle) {
  while ($true) {
    $q = QueueCounts
    if ($q.pending + $q.running -eq 0) { break }
    Say ("{0:HH:mm}  still {1} running, {2} waiting. Checking again in a minute ..." -f (Get-Date), $q.running, $q.pending)
    Start-Sleep -Seconds 60
  }
}

Say "`nRestarting ..." "Cyan"
# up -d recreates only what changed. docker stop gives the worker 20 s to put its job back.
docker compose up -d
if ($LASTEXITCODE -ne 0) { Fail "Restart failed. Look at 'docker compose logs' and run 'docker compose up -d' again." }

$port = 8080
if (Test-Path .env) {
  $m = Select-String -Path .env -Pattern "^\s*UNSAID_PORT\s*=\s*(\d+)" | Select-Object -First 1
  if ($m) { $port = [int]$m.Matches[0].Groups[1].Value }
}
for ($i = 0; $i -lt 30; $i++) {
  try { Invoke-WebRequest "http://localhost:$port/health" -UseBasicParsing -TimeoutSec 2 *> $null; break } catch { Start-Sleep 1 }
}
$q = QueueCounts
Say "`nDone. Queue: $($q.running) running, $($q.pending) waiting. http://localhost:$port" "Green"
