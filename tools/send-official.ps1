# BrowserPS5-14.23-Study — send-official.ps1 (Windows)
# Sends a payload exactly like the official prospero-deploy (socat):
# raw TCP write, connection HELD OPEN, no shutdown/early close.
# Usage: powershell -ExecutionPolicy Bypass -File tools\send-official.ps1 -Ip 192.168.1.50 -Payload .\boot.elf
param(
    [Parameter(Mandatory = $true)][string]$Ip,
    [Parameter(Mandatory = $true)][string]$Payload,
    [int]$Port = 9021,
    [int]$HoldSeconds = 5
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Payload)) { Write-Error "payload not found: $Payload"; exit 1 }
$data = [System.IO.File]::ReadAllBytes($Payload)
Write-Host "send-official: $Payload : $($data.Length) bytes -> ${Ip}:$Port"
$client = New-Object System.Net.Sockets.TcpClient
try { $client.Connect($Ip, $Port) } catch {
    Write-Error "FAIL cannot connect to ${Ip}:$Port : $_"
    Write-Host "send-official: loader NOT listening on $Port (wrong IP, or jailbreak/elfldr not running)."
    exit 1
}
$stream = $client.GetStream()
$stream.Write($data, 0, $data.Length)
$stream.Flush()
Write-Host "send-official: sent all $($data.Length) bytes; holding connection open $HoldSeconds s (official socat behavior, NO early close)..."
Start-Sleep -Seconds $HoldSeconds
$client.Close()
Write-Host "send-official: done. Watch the console now."
