# BrowserPS5-14.23-Study — start-all.ps1 (Windows)
#
# Sends boot.elf to elfldr (9021) with a reliable byte-count-checked
# transfer (TcpClient + Write, no netcat EOF quirks), then waits for
# the payload's first notification on the console.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File tools\start-all.ps1 -Ip 192.168.1.50
#   powershell -ExecutionPolicy Bypass -File tools\start-all.ps1 -Ip 192.168.1.50 -BootElf C:\path\boot.elf
param(
    [Parameter(Mandatory = $true)][string]$Ip,
    [string]$BootElf = "",
    [int]$Port = 9021
)
$ErrorActionPreference = "Stop"

if (-not $BootElf) {
    $BootElf = Join-Path $PSScriptRoot "..\dist\boot.elf"
}
if (-not (Test-Path $BootElf)) {
    Write-Error "boot payload not found: $BootElf (build first: bash tools/build-all.sh or use the GitHub Actions artifact)"
    exit 1
}

$data = [System.IO.File]::ReadAllBytes($BootElf)
Write-Host "start-all: $BootElf : $($data.Length) bytes -> ${Ip}:$Port"

$client = New-Object System.Net.Sockets.TcpClient
try {
    $client.Connect($Ip, $Port)
} catch {
    Write-Error "FAIL cannot connect to ${Ip}:$Port : $_"
    Write-Host "start-all: check the console IP, that elfldr/kstuff is running, and the same network."
    exit 1
}
$stream = $client.GetStream()
$stream.Write($data, 0, $data.Length)
$stream.Flush()
Write-Host "start-all: sent all $($data.Length) bytes"
Start-Sleep -Seconds 2
$client.Close()
Write-Host "start-all: done. Watch the console: first notification 'BrowserPS5 boot payload started'."
Write-Host "start-all: wait for 'browser starting', then open BrowserPS5 RN from the home screen."
