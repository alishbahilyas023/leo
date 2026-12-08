param(
    [switch] $Run,
    [string[]] $WorkspaceFolder = @()
)

$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$state = Join-Path $env:LOCALAPPDATA 'LEO/whatsapp'
$taskName = 'LEO WhatsApp'
$node = (Get-Command node.exe -ErrorAction Stop).Source
$bridge = Join-Path $PSScriptRoot 'bridge.mjs'

if ($Run) {
    $log = Join-Path $state 'startup.log'
    $folderConfig = Join-Path $state 'workspace-folders.txt'
    if (Test-Path -LiteralPath $folderConfig) {
        $env:LEO_WHATSAPP_ROOTS = (Get-Content -LiteralPath $folderConfig -Encoding UTF8) -join ';'
    }
    while ($true) {
        $credentials = Join-Path $state 'auth/creds.json'
        if (!(Test-Path -LiteralPath $credentials)) { exit 2 }
        try {
            Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 3 | Out-Null
        } catch {
            $ollama = Get-Command ollama.exe -ErrorAction SilentlyContinue
            if ($ollama) {
                Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden
            }
            Start-Sleep -Seconds 5
        }
        if ((Get-Item -LiteralPath $log -ErrorAction SilentlyContinue).Length -gt 1048576) {
            Clear-Content -LiteralPath $log
        }
        & $node --use-system-ca $bridge --background *>> $log
        Start-Sleep -Seconds 30
    }
}

$ErrorActionPreference = 'Stop'
if (!(Test-Path -LiteralPath (Join-Path $state 'auth/creds.json'))) {
    throw 'Pair your WhatsApp account with LEO before enabling startup.'
}
if ($PSBoundParameters.ContainsKey('WorkspaceFolder')) {
    $folders = foreach ($folder in $WorkspaceFolder) {
        $item = Get-Item -LiteralPath $folder
        if (!$item.PSIsContainer -or !$item.Parent -or $item.FullName.Contains(';')) {
            throw 'Select a specific folder below the drive root.'
        }
        $item.FullName
    }
    Set-Content -LiteralPath (Join-Path $state 'workspace-folders.txt') -Value $folders -Encoding UTF8
}
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$powerShell = Join-Path $PSHOME 'powershell.exe'
$action = New-ScheduledTaskAction -Execute $powerShell -Argument (
    '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $PSCommandPath + '" -Run'
) -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Output 'LEO WhatsApp startup installed for your Windows sign-in.'
