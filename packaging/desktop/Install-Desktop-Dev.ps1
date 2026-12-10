param(
    [ValidateSet('DEV', 'stable', 'beta')]
    [string]$Channel = 'DEV',
    [switch]$NoShortcut,
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'
# IExpress can inherit a working directory from the caller that points inside
# the installation being replaced. Move to the extracted package before any
# install operations so Windows does not keep the target directory in use.
Set-Location -LiteralPath $PSScriptRoot
$appVersionFile = Join-Path $PSScriptRoot 'gim-app-version.txt'
if ($Uninstall -and $Channel -eq 'stable') {
    $target = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs\GuildIdleManagerStable'))
    $retired = "$target.removing"
    $tools = "$target.tools"
    $retryMarker = Join-Path $tools 'remove-pending.json'
    $uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GuildIdleManagerStable'
    function Test-OwnedStableRegistration {
        if (-not (Test-Path -LiteralPath $uninstallKey -ErrorAction Stop)) { return $false }
        $registration = Get-ItemProperty -LiteralPath $uninstallKey
        if ($registration.InstallLocation -ne $target -or
            $registration.UninstallString -ne "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Channel stable -Uninstall") {
            throw 'Registro de desinstalacao divergente.'
        }
        return $true
    }
    $registered = Test-OwnedStableRegistration
    if ((Test-Path -LiteralPath $target) -and (Test-Path -LiteralPath $retired)) { throw 'Instalacao e remocao pendente coexistem.' }
    if (-not (Test-Path -LiteralPath $target -ErrorAction Stop) -and
        -not (Test-Path -LiteralPath $retired -ErrorAction Stop) -and
        -not (Test-Path -LiteralPath $retryMarker -ErrorAction Stop)) {
        if ($registered) { Remove-Item -LiteralPath $uninstallKey }
        return
    }
    $marker = if (Test-Path -LiteralPath $target) { Join-Path $target '.gim-desktop-install.json' } else { $retryMarker }
    $current = Get-Item -LiteralPath $marker -Force
    while ($current) {
        if ($current.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Caminho de desinstalacao invalido.' }
        $current = if ($current -is [IO.FileInfo]) { $current.Directory } else { $current.Parent }
    }
    $identity = Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
    if ($identity.product -ne 'org.guildidlemanager.desktop' -or $identity.channel -ne 'stable') { throw 'Instalacao stable nao identificada.' }
    Add-Type -AssemblyName System.Windows.Forms
    $answer = [Windows.Forms.MessageBox]::Show('Remover o aplicativo? As campanhas e os dados locais serao preservados.', 'Guild Idle Manager - Desinstalar', 'OKCancel')
    if ($answer -ne 'OK') { return }
    $removing = if (Test-Path -LiteralPath $target) { $target } else { $retired }
    if ((Test-Path -LiteralPath $removing) -and ((Get-Item -LiteralPath $removing -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Pasta redirecionada.' }
    if ((Test-Path -LiteralPath $removing) -and (Get-ChildItem -LiteralPath $removing -Force -Recurse | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint })) {
        throw 'Pasta de instalacao contem redirecionamentos.'
    }
    Set-Location -LiteralPath $env:LOCALAPPDATA
    $running = Get-Process GuildIdleManager -ErrorAction SilentlyContinue | Where-Object {
        -not $_.Path -or $_.Path -eq (Join-Path $target 'GuildIdleManager.exe')
    }
    if ($running) { throw 'Feche o Guild Idle Manager stable antes de desinstalar.' }
    if (Test-Path -LiteralPath $target) {
        if ((Get-Item -LiteralPath $tools -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Pasta de controle redirecionada.' }
        if (Test-Path -LiteralPath $retryMarker) {
            if ((Get-Item -LiteralPath $retryMarker -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Marcador de remocao redirecionado.' }
            $pending = Get-Content -LiteralPath $retryMarker -Raw | ConvertFrom-Json
            if ($pending.product -ne $identity.product -or $pending.channel -ne $identity.channel -or $pending.version -ne $identity.version) {
                throw 'Marcador de remocao diverge da instalacao.'
            }
        } else {
            Copy-Item -LiteralPath $marker -Destination $retryMarker
        }
        try { Move-Item -LiteralPath $target -Destination $retired }
        catch { Remove-Item -LiteralPath $retryMarker; throw }
    }
    if (Test-Path -LiteralPath $retired) { Remove-Item -LiteralPath $retired -Recurse -Force }
    $desktop = [Environment]::GetFolderPath('Desktop')
    if ($desktop) {
        $shortcut = Join-Path $desktop 'Guild Idle Manager stable.lnk'
        if (Test-Path -LiteralPath $shortcut) { Remove-Item -LiteralPath $shortcut }
    }
    Remove-Item -LiteralPath $retryMarker
    if (Test-OwnedStableRegistration) { Remove-Item -LiteralPath $uninstallKey }
    return
}
if (-not (Test-Path -LiteralPath $appVersionFile -PathType Leaf)) {
    throw "Versao esperada do pacote nao encontrada: $appVersionFile"
}
$appVersion = (Get-Content -LiteralPath $appVersionFile -Raw).Trim()
if ($appVersion -notmatch '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$') {
    throw "Versao esperada do pacote invalida: $appVersion"
}
$setupResultFile = $env:GIM_SETUP_RESULT
$expectedLocalAppData = $env:GIM_SETUP_EXPECTED_LOCALAPPDATA
if ($setupResultFile) {
    if (-not $expectedLocalAppData) {
        throw 'O handoff verificado nao forneceu o perfil de destino esperado.'
    }
    $actualLocalAppData = [System.IO.Path]::GetFullPath($env:LOCALAPPDATA)
    if (-not [string]::Equals($actualLocalAppData, [System.IO.Path]::GetFullPath($expectedLocalAppData), [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "O perfil de destino do Setup diverge do perfil aprovado: $actualLocalAppData"
    }
}
$source = Join-Path $PSScriptRoot 'GuildIdleManager'
$extractedBundle = $null

$programs = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs'))
$target = Join-Path $programs $(if ($Channel -eq 'stable') { 'GuildIdleManagerStable' } else { 'GuildIdleManager' })
$markerName = '.gim-desktop-install.json'
$markerValue = (@{ product = 'org.guildidlemanager.desktop'; channel = $Channel; version = $appVersion } | ConvertTo-Json -Compress)

function Assert-NoReparsePoint([string]$Path) {
    $resolved = [System.IO.Path]::GetFullPath($Path)
    $current = $resolved
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "Instalacao recusada: caminho com junction/reparse point: $current"
            }
        }
        $parent = [System.IO.Directory]::GetParent($current)
        if (-not $parent) { break }
        $current = $parent.FullName
    }
}

function Assert-ManagedInstall([string]$Path) {
    Assert-NoReparsePoint $Path
    $marker = Join-Path $Path $markerName
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf)) {
        throw "Instalacao recusada: a pasta de destino existe sem marcador Guild Idle Manager: $Path"
    }
    Assert-NoReparsePoint $marker
    $identity = Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
    if ($identity.product -ne 'org.guildidlemanager.desktop' -or $identity.channel -ne $Channel) {
        throw "Instalacao recusada: o marcador de $Path nao identifica uma instalacao $Channel gerenciada."
    }
}

Assert-NoReparsePoint $programs
if ($Channel -eq 'stable') {
    if ((Test-Path -LiteralPath "$target.removing") -or (Test-Path -LiteralPath "$target.tools\remove-pending.json")) {
        throw 'Conclua a desinstalacao pendente antes de instalar novamente.'
    }
    Add-Type -AssemblyName System.Windows.Forms
    $data = Join-Path $env:LOCALAPPDATA 'GuildIdleManagerStable'
    $preview = "Instalar Guild Idle Manager $appVersion?`n`nAplicativo: $target`nDados e campanhas: $data`nAtalho: Guild Idle Manager stable (Area de Trabalho)`n`nRequer Microsoft Edge WebView2 Runtime. Instalacao por usuario."
    if ([Windows.Forms.MessageBox]::Show($preview, 'Guild Idle Manager - Instalar', 'OKCancel') -ne 'OK') { return }
    $webviewClients = @('HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients', 'HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients', 'HKCU:\SOFTWARE\Microsoft\EdgeUpdate\Clients')
    $runtime = foreach ($key in $webviewClients) {
        if (Test-Path $key) {
            Get-ChildItem $key | Get-ItemProperty | Where-Object { $_.name -like '*WebView2*' -and $_.pv -and $_.pv -ne '0.0.0.0' }
        }
    }
    if (-not $runtime) {
        [void][Windows.Forms.MessageBox]::Show('Instale o Microsoft Edge WebView2 Runtime pelo site da Microsoft e execute o Setup novamente.', 'Requisito do Guild Idle Manager')
        throw 'Microsoft Edge WebView2 Runtime ausente.'
    }
}
$targetExists = Test-Path -LiteralPath $target
if ($targetExists) { Assert-ManagedInstall $target }

$token = [Guid]::NewGuid().ToString('N')
$staging = Join-Path $programs "GuildIdleManager.stage-$token"
$backup = Join-Path $programs "GuildIdleManager.backup-$token"
$smokeProfile = Join-Path $staging '.smoke-profile'
$smokeTempRoot = Join-Path $smokeProfile 'Temp'
$result = Join-Path $smokeProfile 'campaign-result.txt'
$backupCreated = $false
$installCommitted = $false
$newTargetCreated = $false
$newUninstallKey = $false
$newShortcutCreated = $false
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GuildIdleManagerStable'
$previousRegistration = @{}
$savedShortcut = $null
$verificationOnly = $setupResultFile -and $env:GIM_SETUP_NO_SHORTCUT -eq '1'
$registrationNames = @('DisplayName', 'DisplayVersion', 'InstallLocation', 'UninstallString')
$newUninstaller = $false
function Copy-DirectoryContents([string]$SourceDirectory, [string]$DestinationDirectory) {
    Get-ChildItem -LiteralPath $SourceDirectory -Force | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $DestinationDirectory -Recurse -Force
    }
}
function Clear-DirectoryContents([string]$Directory) {
    Get-ChildItem -LiteralPath $Directory -Force | Remove-Item -Recurse -Force
}
New-Item -ItemType Directory -Path $programs -Force | Out-Null
try {
    if (-not (Test-Path -LiteralPath (Join-Path $source 'GuildIdleManager.exe') -PathType Leaf)) {
        $archive = Join-Path $PSScriptRoot "GuildIdleManager-$Channel.zip"
        $extractedBundle = Join-Path $env:TEMP "GuildIdleManager-$Channel-$token"
        Assert-NoReparsePoint $extractedBundle
        # Use the Windows PowerShell runtime API even if PSModulePath includes PowerShell 7 modules.
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $extractedBundle)
        $source = Join-Path $extractedBundle 'GuildIdleManager'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $source 'GuildIdleManager.exe') -PathType Leaf)) {
        throw "Pacote Guild Idle Manager $Channel nao encontrado: $source"
    }
    New-Item -ItemType Directory -Path $staging | Out-Null
    Assert-NoReparsePoint $staging
    Copy-Item -Path (Join-Path $source '*') -Destination $staging -Recurse -Force

    $versionProbe = Join-Path $env:TEMP ("GuildIdleManager-version-$token.txt")
    $env:GIM_VERSION_RESULT = $versionProbe
    try {
        $versionCheck = Start-Process -FilePath (Join-Path $staging 'GuildIdleManager.exe') -ArgumentList '--version' -PassThru -Wait -WindowStyle Hidden
    } finally {
        Remove-Item Env:GIM_VERSION_RESULT -ErrorAction SilentlyContinue
    }
    if ($versionCheck.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $versionProbe -PathType Leaf)) {
        throw 'O aplicativo empacotado nao respondeu a verificacao de versao.'
    }
    $actualVersion = (Get-Content -LiteralPath $versionProbe -Raw).Trim()
    Remove-Item -LiteralPath $versionProbe -Force
    if ($actualVersion -ne $appVersion) {
        throw "Versao embutida $actualVersion diverge da versao declarada no pacote $appVersion."
    }

    Assert-NoReparsePoint $smokeProfile
    $previousSmokeLocalAppData = $env:LOCALAPPDATA
    $previousSmokeAppData = $env:APPDATA
    $previousSmokeTempRoot = $env:GIM_SMOKE_TEMP_DIR
    $previousSmokeResult = $env:GIM_SMOKE_RESULT
    $previousSmokeTemp = $env:TEMP
    $previousSmokeTmp = $env:TMP
    New-Item -ItemType Directory -Path $smokeTempRoot,(Join-Path $smokeProfile 'LocalAppData'),(Join-Path $smokeProfile 'Roaming') -Force | Out-Null
    $env:LOCALAPPDATA = Join-Path $smokeProfile 'LocalAppData'
    $env:APPDATA = Join-Path $smokeProfile 'Roaming'
    $env:GIM_SMOKE_TEMP_DIR = $smokeTempRoot
    $env:GIM_SMOKE_RESULT = $result
    $env:TEMP = $smokeTempRoot
    $env:TMP = $smokeTempRoot
    try {
        $smoke = Start-Process -FilePath (Join-Path $staging 'GuildIdleManager.exe') -ArgumentList '--smoke' -PassThru -WindowStyle Hidden
        if (-not $smoke.WaitForExit(120000)) {
            $smokeProcess = Get-Process -Id $smoke.Id -ErrorAction SilentlyContinue
            $expectedSmokeExe = [IO.Path]::GetFullPath((Join-Path $staging 'GuildIdleManager.exe'))
            if ($smokeProcess -and $smokeProcess.Path -and [IO.Path]::GetFullPath($smokeProcess.Path).Equals($expectedSmokeExe, [StringComparison]::OrdinalIgnoreCase)) {
                Stop-Process -Id $smokeProcess.Id -Force
            }
            throw 'O teste offline da copia de instalacao excedeu o limite de 120 segundos.'
        }
    } finally {
        if ($null -eq $previousSmokeLocalAppData) { Remove-Item Env:LOCALAPPDATA -ErrorAction SilentlyContinue } else { $env:LOCALAPPDATA = $previousSmokeLocalAppData }
        if ($null -eq $previousSmokeAppData) { Remove-Item Env:APPDATA -ErrorAction SilentlyContinue } else { $env:APPDATA = $previousSmokeAppData }
        if ($null -eq $previousSmokeTempRoot) { Remove-Item Env:GIM_SMOKE_TEMP_DIR -ErrorAction SilentlyContinue } else { $env:GIM_SMOKE_TEMP_DIR = $previousSmokeTempRoot }
        if ($null -eq $previousSmokeResult) { Remove-Item Env:GIM_SMOKE_RESULT -ErrorAction SilentlyContinue } else { $env:GIM_SMOKE_RESULT = $previousSmokeResult }
        if ($null -eq $previousSmokeTemp) { Remove-Item Env:TEMP -ErrorAction SilentlyContinue } else { $env:TEMP = $previousSmokeTemp }
        if ($null -eq $previousSmokeTmp) { Remove-Item Env:TMP -ErrorAction SilentlyContinue } else { $env:TMP = $previousSmokeTmp }
    }
    if ($smoke.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $result -PathType Leaf)) {
        throw 'O teste offline da copia de instalacao falhou; a versao instalada foi preservada.'
    }
    if ((Get-Content -LiteralPath $result -Raw) -notmatch '^PASS:.*seleção de campanhas') {
        throw 'O teste offline nao confirmou a tela de selecao de campanhas e os dados do pacote.'
    }

    $launcherSmokeResult = Join-Path $smokeProfile 'launcher-result.txt'
    $previousLauncherSmokeResult = $env:GIM_LAUNCHER_SMOKE_RESULT
    $previousLauncherTemp = $env:TEMP
    $previousLauncherTmp = $env:TMP
    $env:GIM_SMOKE_TEMP_DIR = $smokeTempRoot
    $env:GIM_LAUNCHER_SMOKE_RESULT = $launcherSmokeResult
    $env:TEMP = $smokeTempRoot
    $env:TMP = $smokeTempRoot
    try {
        $launcherSmoke = Start-Process -FilePath (Join-Path $staging 'GuildIdleManager.exe') -ArgumentList '--launcher-smoke' -PassThru -Wait -WindowStyle Hidden
    } finally {
        if ($null -eq $previousLauncherSmokeResult) { Remove-Item Env:GIM_LAUNCHER_SMOKE_RESULT -ErrorAction SilentlyContinue } else { $env:GIM_LAUNCHER_SMOKE_RESULT = $previousLauncherSmokeResult }
        if ($null -eq $previousSmokeTempRoot) { Remove-Item Env:GIM_SMOKE_TEMP_DIR -ErrorAction SilentlyContinue } else { $env:GIM_SMOKE_TEMP_DIR = $previousSmokeTempRoot }
        if ($null -eq $previousLauncherTemp) { Remove-Item Env:TEMP -ErrorAction SilentlyContinue } else { $env:TEMP = $previousLauncherTemp }
        if ($null -eq $previousLauncherTmp) { Remove-Item Env:TMP -ErrorAction SilentlyContinue } else { $env:TMP = $previousLauncherTmp }
    }
    if ($launcherSmoke.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $launcherSmokeResult -PathType Leaf) -or
        (Get-Content -LiteralPath $launcherSmokeResult -Raw) -notmatch '^PASS: packaged launcher entry') {
        throw 'O executavel empacotado nao confirmou os estados do launcher independente.'
    }
    Remove-Item -LiteralPath $launcherSmokeResult -Force

    $smokeProfileFullPath = [System.IO.Path]::GetFullPath($smokeProfile)
    $stagingPrefix = [System.IO.Path]::GetFullPath($staging).TrimEnd('\') + '\'
    if (-not $smokeProfileFullPath.StartsWith($stagingPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Pasta temporaria de smoke fora do staging de instalacao.'
    }
    Assert-NoReparsePoint $smokeProfileFullPath
    $reparseEntries = Get-ChildItem -LiteralPath $smokeProfileFullPath -Force -Recurse | Where-Object {
        ($_.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0
    }
    if ($reparseEntries) { throw 'Pasta temporaria de smoke contem junction/reparse point.' }
    Remove-Item -LiteralPath $smokeProfileFullPath -Recurse -Force

    $markerPath = Join-Path $staging $markerName
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($markerPath, $markerValue, $utf8NoBom)
    if ($targetExists) {
        New-Item -ItemType Directory -Path $backup | Out-Null
        Copy-DirectoryContents $target $backup
        Assert-ManagedInstall $backup
        $backupCreated = $true
        # Keep the target directory in place. Windows may reject renaming it
        # while an updater or shell process still has the directory open.
        Clear-DirectoryContents $target
        Copy-DirectoryContents $staging $target
    } else {
        Move-Item -LiteralPath $staging -Destination $target
        $newTargetCreated = $true
    }
    if (-not $NoShortcut -and $env:GIM_SETUP_NO_SHORTCUT -ne '1') {
        $shortcutPath = Join-Path ([Environment]::GetFolderPath('Desktop')) "Guild Idle Manager $Channel.lnk"
        $newShortcutCreated = -not (Test-Path -LiteralPath $shortcutPath)
        if ($Channel -eq 'stable' -and -not $newShortcutCreated) {
            Assert-NoReparsePoint $shortcutPath
            $savedShortcut = [IO.File]::ReadAllBytes($shortcutPath)
        }
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($shortcutPath)
        $shortcut.TargetPath = Join-Path $target 'GuildIdleManager.exe'
        $shortcut.WorkingDirectory = $target
        $shortcut.IconLocation = "$($shortcut.TargetPath),0"
        $shortcut.Description = "Guild Idle Manager - canal $Channel"
        $shortcut.Save()
        Write-Output "Atalho criado em $shortcutPath"
    }

    if ($Channel -eq 'stable') {
        $tools = "$target.tools"
        Assert-NoReparsePoint $tools
        New-Item -ItemType Directory -Path $tools -Force | Out-Null
        $uninstaller = Join-Path $tools "Uninstall-GuildIdleManager-$token.ps1"
        $newUninstaller = $true
        Copy-Item -LiteralPath $PSCommandPath -Destination $uninstaller
    }
    if ($Channel -eq 'stable' -and -not $verificationOnly) {
        $key = $uninstallKey
        $newUninstallKey = -not (Test-Path -LiteralPath $key)
        if (-not $newUninstallKey) {
            $registered = Get-Item -LiteralPath $key
            foreach ($name in $registrationNames) {
                if ($registered.GetValueNames() -contains $name) {
                    $previousRegistration[$name] = @($registered.GetValue($name), $registered.GetValueKind($name))
                }
            }
        }
        $registrationStarted = $true
        New-Item -Path $key -Force | Out-Null
        Set-ItemProperty -LiteralPath $key -Name DisplayName -Value 'Guild Idle Manager'
        Set-ItemProperty -LiteralPath $key -Name DisplayVersion -Value $appVersion
        Set-ItemProperty -LiteralPath $key -Name InstallLocation -Value $target
        Set-ItemProperty -LiteralPath $key -Name UninstallString -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$uninstaller`" -Channel stable -Uninstall"
    }
    if ($setupResultFile) {
        $setupResult = "SUCCESS|$appVersion|$target|$actualLocalAppData"
        [System.IO.File]::WriteAllText($setupResultFile, $setupResult, [System.Text.UTF8Encoding]::new($false))
    }
    $installCommitted = $true

    if (Test-Path -LiteralPath $backup) {
        try {
            Assert-ManagedInstall $backup
            $resolvedBackup = [System.IO.Path]::GetFullPath($backup)
            if (-not $resolvedBackup.StartsWith(($programs.TrimEnd('\') + '\'), [System.StringComparison]::OrdinalIgnoreCase)) {
                throw 'Instalacao recusada: o backup temporario saiu da pasta Programs.'
            }
            Remove-Item -LiteralPath $resolvedBackup -Recurse -Force
        } catch {
            Write-Warning "Instalacao concluida; a copia de seguranca permaneceu em $backup porque nao foi possivel remove-la: $($_.Exception.Message)"
        }
    }

    Write-Output "Instalacao concluida em $target"
} catch {
    $installError = $_
    $rollbackErrors = [Collections.Generic.List[string]]::new()
    if (-not $installCommitted -and $Channel -eq 'stable') {
      try {
        if ($newUninstallKey -and (Test-Path -LiteralPath $uninstallKey)) {
            Remove-Item -LiteralPath $uninstallKey
        } elseif ($registrationStarted) {
            $registered = Get-Item -LiteralPath $uninstallKey -ErrorAction SilentlyContinue
            if ($registered) {
                foreach ($name in $registrationNames) {
                    if ($previousRegistration.ContainsKey($name)) {
                        $registered.SetValue($name, $previousRegistration[$name][0], $previousRegistration[$name][1])
                    } else {
                        $registered.DeleteValue($name, $false)
                    }
                }
            }
        }
      } catch { $rollbackErrors.Add("Registro: $($_.Exception.Message)") }
      try {
        if ($newShortcutCreated -and (Test-Path -LiteralPath $shortcutPath)) {
            Remove-Item -LiteralPath $shortcutPath
        } elseif ($null -ne $savedShortcut) {
            [IO.File]::WriteAllBytes($shortcutPath, $savedShortcut)
        }
      } catch { $rollbackErrors.Add("Atalho: $($_.Exception.Message)") }
    }
    if (-not $installCommitted -and $newTargetCreated) {
      try {
        Assert-ManagedInstall $target
        Remove-Item -LiteralPath $target -Recurse -Force
      } catch { $rollbackErrors.Add("Arquivos novos: $($_.Exception.Message)") }
    }
    if (-not $installCommitted -and $backupCreated -and (Test-Path -LiteralPath $backup)) {
        try {
            if (Test-Path -LiteralPath $target) { Clear-DirectoryContents $target }
            else { New-Item -ItemType Directory -Path $target | Out-Null }
            Copy-DirectoryContents $backup $target
            Assert-ManagedInstall $target
            Remove-Item -LiteralPath $backup -Recurse -Force
        } catch {
            $rollbackErrors.Add("Arquivos anteriores (backup $backup): $($_.Exception.Message)")
        }
    }
    if (-not $installCommitted -and $newUninstaller -and $rollbackErrors.Count -eq 0) {
        try { if (Test-Path -LiteralPath $uninstaller) { Remove-Item -LiteralPath $uninstaller } }
        catch { $rollbackErrors.Add("Desinstalador novo: $($_.Exception.Message)") }
    }
    $rollbackDetail = $rollbackErrors -join ' | '
    if ($setupResultFile) {
        $failure = "ERROR|$($installError.Exception.Message)|$($installError.InvocationInfo.ScriptName):$($installError.InvocationInfo.ScriptLineNumber)|$($installError.ScriptStackTrace)|$rollbackDetail"
        [System.IO.File]::WriteAllText($setupResultFile, $failure, [System.Text.UTF8Encoding]::new($false))
    }
    if ($rollbackDetail) { Write-Warning $rollbackDetail }
    throw $installError
} finally {
    Remove-Item Env:GIM_SMOKE_RESULT -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $result) { Remove-Item -LiteralPath $result -Force }
    if (Test-Path -LiteralPath $staging) {
        $resolvedStaging = [System.IO.Path]::GetFullPath($staging)
        if ($resolvedStaging.StartsWith(($programs.TrimEnd('\') + '\'), [System.StringComparison]::OrdinalIgnoreCase)) {
            Assert-NoReparsePoint $resolvedStaging
            Remove-Item -LiteralPath $resolvedStaging -Recurse -Force
        }
    }
    if ((Test-Path -LiteralPath $backup) -and -not (Test-Path -LiteralPath $target)) {
        Assert-ManagedInstall $backup
        Move-Item -LiteralPath $backup -Destination $target
    }
    if ($extractedBundle -and (Test-Path -LiteralPath $extractedBundle)) {
        $resolvedExtractedBundle = [System.IO.Path]::GetFullPath($extractedBundle)
        $tempRoot = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') + '\'
        if ($resolvedExtractedBundle.StartsWith($tempRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $resolvedExtractedBundle -Recurse -Force
        }
    }
}
