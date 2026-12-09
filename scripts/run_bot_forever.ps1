Set-Location 'c:\Users\HP\Documents\decentralised-network-bot'
New-Item -ItemType Directory -Force -Path 'logs' | Out-Null
while ($true) {
    $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -Path 'logs\watchdog.log' -Value "[$ts] Starting bot.main..."
    & '.\.venv\Scripts\python.exe' -m bot.main *>> 'logs\bot.log'
    $code = $LASTEXITCODE
    $ts2 = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -Path 'logs\watchdog.log' -Value "[$ts2] bot.main exited with code $code; restarting in 5s..."
    Start-Sleep -Seconds 5
}
