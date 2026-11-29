<#
  com_logger.ps1 - log every COM port to files, one timestamped line at a time (FW 2.11, 2026-11-29)

  Why: two hub_node boards (333A, 33C1) hung for good and nobody had a serial port open at that moment, so the last
  line they printed was lost. This keeps all ports open all the time, so the line before a hang is on disk.

  Start in the background (hidden window, survives closing this terminal):
    powershell -ExecutionPolicy Bypass -File fire_evac_v2\tools\com_logger.ps1 -Start
  Stop:        ... com_logger.ps1 -Stop
  Last lines:  ... com_logger.ps1 -Last            (last 3 lines of every port's log, and how long ago)
  Run in this window instead (Ctrl+C to stop): ... com_logger.ps1
  Options: -Dir <folder> (default %LOCALAPPDATA%\fire_evac_comlog) -Baud 115200 -Exclude COM1,COM3 -Rescan 5 (s)

  Files: <Dir>\<COMx>_<yyyyMMdd>.log, one line each:  2026-11-29 21:03:05.123  <text>
         "=== open" / "=== closed: <reason>" lines when a port appears or goes away (USB unplugged, board reset).
  Send a command to a board while it is being logged: put the text in <Dir>\send\<COMx>.txt; the logger writes it
  to the port (with a newline) within ~0.1 s, deletes the file and logs ">>> <text>".
  DTR and RTS stay off (the .NET default), so opening a port does not pulse the board's reset line.
  Ports are polled (ReadExisting every 50 ms), no events, so one PowerShell process handles all of them.
#>
param(
  [switch]$Start, [switch]$Stop, [switch]$Last,
  [string]$Dir = (Join-Path $env:LOCALAPPDATA 'fire_evac_comlog'),
  [int]$Baud = 115200,
  [string[]]$Exclude = @(),
  [int]$Rescan = 5
)
$pidFile = Join-Path $Dir 'com_logger.pid'
New-Item -ItemType Directory -Force (Join-Path $Dir 'send') | Out-Null

function Get-LoggerProcess {
  if (-not (Test-Path $pidFile)) { return $null }
  $p = Get-Process -Id ([int](Get-Content $pidFile -TotalCount 1)) -ErrorAction SilentlyContinue
  if ($p -and $p.ProcessName -like 'powershell*') { return $p } else { return $null }
}

if ($Stop) {
  $p = Get-LoggerProcess
  if ($p) { Stop-Process -Id $p.Id -Force; Remove-Item $pidFile -ErrorAction SilentlyContinue; "stopped pid $($p.Id)" }
  else { 'not running' }
  return
}
if ($Last) {
  $p = Get-LoggerProcess
  if ($p) { "logger running, pid $($p.Id), folder $Dir" } else { "logger NOT running, folder $Dir" }
  Get-ChildItem $Dir -Filter 'COM*.log' | Sort-Object Name | ForEach-Object {
    $age = [int]((Get-Date) - $_.LastWriteTime).TotalSeconds
    "--- $($_.Name)  (last write $age s ago)"
    Get-Content $_.FullName -Tail 3 -Encoding UTF8
  }
  return
}
if ($Start) {
  $p = Get-LoggerProcess
  if ($p) { "already running, pid $($p.Id)"; return }
  $args2 = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Dir', "`"$Dir`"", '-Baud', $Baud, '-Rescan', $Rescan)
  if ($Exclude.Count) { $args2 += @('-Exclude', ($Exclude -join ',')) }
  $proc = Start-Process powershell -WindowStyle Hidden -PassThru -ArgumentList $args2
  "started pid $($proc.Id), logs in $Dir"
  return
}

# ---------- logger loop ----------
$PID | Set-Content $pidFile
$Exclude = @($Exclude | ForEach-Object { $_ -split ',' } | Where-Object { $_ } | ForEach-Object { $_.Trim().ToUpper() })
$utf8 = New-Object System.Text.UTF8Encoding($false)
$ports = @{}      # name -> @{ sp; buf; t0 }
$nextScan = [DateTime]::MinValue

function Write-PortLine([string]$name, [string]$text, [DateTime]$t) {
  $file = Join-Path $Dir ("{0}_{1}.log" -f $name, $t.ToString('yyyyMMdd'))
  [System.IO.File]::AppendAllText($file, ($t.ToString('yyyy-MM-dd HH:mm:ss.fff') + '  ' + $text + "`r`n"), $utf8)
}
function Close-Port([string]$name, [string]$why) {
  $e = $ports[$name]
  if ($e.buf.Length) { Write-PortLine $name $e.buf $e.t0 }
  try { $e.sp.Close() } catch {}
  Write-PortLine $name "=== closed: $why" (Get-Date)
  $ports.Remove($name)
}

while ($true) {
  $now = Get-Date
  if ($now -ge $nextScan) {
    $nextScan = $now.AddSeconds($Rescan)
    foreach ($n in [System.IO.Ports.SerialPort]::GetPortNames() | Sort-Object -Unique) {
      $n = $n.ToUpper()
      if ($ports.ContainsKey($n) -or $Exclude -contains $n) { continue }
      $sp = New-Object System.IO.Ports.SerialPort $n, $Baud, 'None', 8, 'One'
      $sp.DtrEnable = $false; $sp.RtsEnable = $false; $sp.ReadTimeout = 50
      $sp.Encoding = [System.Text.Encoding]::GetEncoding(28591)    # bytes 1:1, UTF-8 decoded per line below
      try { $sp.Open(); $ports[$n] = @{ sp = $sp; buf = ''; t0 = $now }; Write-PortLine $n "=== open $Baud" $now }
      catch { }                                                    # busy (another program) or gone: try again next scan
    }
  }
  foreach ($n in @($ports.Keys)) {
    $e = $ports[$n]
    try {
      $sendFile = Join-Path $Dir "send\$n.txt"
      if (Test-Path $sendFile) {
        $cmd = (Get-Content $sendFile -Raw).Trim()
        Remove-Item $sendFile
        $e.sp.Write($cmd + "`n"); Write-PortLine $n ">>> $cmd" (Get-Date)
      }
      $s = $e.sp.ReadExisting()
    } catch { Close-Port $n $_.Exception.Message; continue }
    if (-not $s) { continue }
    $t = Get-Date
    foreach ($ch in $s.ToCharArray()) {
      if ($ch -eq "`n") {
        $raw = [System.Text.Encoding]::GetEncoding(28591).GetBytes($e.buf.Replace("`r", ''))   # the SDK ends lines with "\n\r"
        Write-PortLine $n ($utf8.GetString($raw)) $e.t0
        $e.buf = ''
      } else {
        if ($e.buf.Length -eq 0) { $e.t0 = $t }                    # a line is stamped when its first byte arrives
        $e.buf += $ch
      }
    }
  }
  Start-Sleep -Milliseconds 50
}
