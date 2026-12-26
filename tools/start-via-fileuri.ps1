# BrowserPS5-14.23-Study — start-via-fileuri.ps1
#
# Starts BrowserPS5 on firmware 14.23 WITHOUT modifying the official
# eboot.bin: asks elfldr (port 9021) to load browser.elf from disk with a
# one-line "file:" URI. elfldr reads the file itself, so nothing large
# crosses the network — on 14.23 a raw ELF push dies after ~130-147 KB
# (BreadJS/elnino#53), which is why the stock title exits after the splash.
#
# browser.elf listens on 127.0.0.1:9050 and opens the title itself
# (remote.c launch_title), so afterwards just open BrowserPS5 from the
# home screen; the title connects straight to the waiting UIProcess and
# never calls start_browser().
#
# Prerequisites on the console:
#   - ElNino (or any elfldr on 9021 that supports "file:" URIs)
#   - kstuff + ShadowMountPlus
#   - the title folder at /data/homebrew/PPSA97024 (or the mounted .exfat)
#   - /user/homebrew populated (see user-homebrew.zip)
#
# Usage:
#   .\start-via-fileuri.ps1 -Ip 192.168.1.50
#   .\start-via-fileuri.ps1 -Ip 192.168.1.50 -ElfPath /data/homebrew/PPSA97024/browser.elf
param(
    [Parameter(Mandatory = $true)][string]$Ip,
    [string]$ElfPath = "/data/homebrew/PPSA97024/browser.elf",
    [int]$Port = 9021
)

$client = [System.Net.Sockets.TcpClient]::new()
$client.Connect($Ip, $Port)
$stream = $client.GetStream()
$request = "file:$ElfPath`n"
$bytes = [Text.Encoding]::ASCII.GetBytes($request)
Write-Host "-> $request"
$stream.Write($bytes, 0, $bytes.Length)
$stream.ReadTimeout = 15000
try {
    $reader = [IO.StreamReader]::new($stream)
    $reply = $reader.ReadToEnd()
    Write-Host $reply
} catch {
    Write-Host "(no reply read: $($_.Exception.Message))"
}
$client.Close()
Write-Host "browser.elf should now be listening on 9050. Open BrowserPS5 from the home screen."
