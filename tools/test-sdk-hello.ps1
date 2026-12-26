# BrowserPS5-14.23-Study — test-sdk-hello.ps1 (Windows)
#
# Sends the OFFICIAL ps5-payload-sdk hello_world.elf (built by the SDK
# authors, not by us) to elfldr 9021 with a plain TcpClient write and a
# full diagnostic printout. Purpose: isolate whether the console/elfldr
# setup itself accepts ANY payload on 14.23.
#
# Expected on a healthy setup: notification "Hello, world!" on screen.
# If even this official sample powers off the console or does nothing,
# the problem is the elfldr/exploit setup on the console — not our code.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File tools\test-sdk-hello.ps1 -Ip 192.168.1.50
param(
    [Parameter(Mandatory = $true)][string]$Ip,
    [string]$Payload = "",
    [int]$Port = 9021
)
$ErrorActionPreference = "Stop"

if (-not $Payload) {
    $Payload = Join-Path $PSScriptRoot "..\payload\diag\sdk_hello_world.elf"
}
if (-not (Test-Path $Payload)) {
    Write-Error "official sample not found: $Payload"
    exit 1
}

$data = [System.IO.File]::ReadAllBytes($Payload)
Write-Host "test-sdk-hello: payload = $Payload"
Write-Host "test-sdk-hello: size = $($data.Length) bytes"
Write-Host "test-sdk-hello: first 4 bytes = $(($data[0..3] | ForEach-Object { $_.ToString('X2') }) -join ' ') (expect 7F 45 4C 46 = ELF)"
Write-Host "test-sdk-hello: connecting to ${Ip}:$Port ..."
$client = New-Object System.Net.Sockets.TcpClient
$sw = [System.Diagnostics.Stopwatch]::StartNew()
try {
    $client.Connect($Ip, $Port)
} catch {
    Write-Error "FAIL cannot connect to ${Ip}:$Port : $_"
    Write-Host "test-sdk-hello: elfldr is NOT listening on 9021 (or wrong IP). Re-run the jailbreak so elfldr starts."
    exit 1
}
Write-Host "test-sdk-hello: connected in $($sw.ElapsedMilliseconds) ms"
$stream = $client.GetStream()
$stream.Write($data, 0, $data.Length)
$stream.Flush()
Write-Host "test-sdk-hello: sent all $($data.Length) bytes. Waiting 3s — watch the console screen NOW."
Start-Sleep -Seconds 3
$client.Close()
Write-Host "test-sdk-hello: done. Did 'Hello, world!' appear on the console?"
