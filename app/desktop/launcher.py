"""Start the desktop-only FastAPI server and host it in a pywebview window."""

from __future__ import annotations

import base64
import ctypes
import hashlib
import http.client
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import uvicorn

from app.core.version import APP_VERSION
from app.desktop.paths import desktop_data_folder, user_data_directory, user_log_directory


class DesktopAlreadyRunningError(RuntimeError):
    pass


def _instance_mutex_name(local_app_data: str | None = None) -> str:
    profile_root = local_app_data or os.environ.get("LOCALAPPDATA")
    if not profile_root:
        raise RuntimeError("A pasta de dados local não está disponível.")
    identity = os.path.normcase(os.path.abspath(profile_root)).encode("utf-8")
    if desktop_data_folder() == "GuildIdleManagerStable":
        identity += b"\\GuildIdleManagerStable"
    suffix = hashlib.sha256(identity).hexdigest()[:24]
    return f"Local\\GuildIdleManager-{suffix}"


def _acquire_single_instance_mutex(local_app_data: str | None = None):
    if os.name != "nt":
        return None
    profile_root = local_app_data or os.environ.get("LOCALAPPDATA")
    if not profile_root:
        raise RuntimeError("A pasta de dados local não está disponível.")
    mutex_name = _instance_mutex_name(profile_root)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.ReleaseMutex.argtypes = [ctypes.c_void_p]
    kernel32.ReleaseMutex.restype = ctypes.c_int
    kernel32.SetLastError.argtypes = [ctypes.c_ulong]
    kernel32.SetLastError.restype = None
    kernel32.GetLastError.argtypes = []
    kernel32.GetLastError.restype = ctypes.c_ulong
    kernel32.SetLastError(0)
    handle = kernel32.CreateMutexW(None, 1, mutex_name)
    if not handle:
        raise ctypes.WinError(kernel32.GetLastError())
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        raise DesktopAlreadyRunningError(
            "O Guild Idle Manager já está aberto para este perfil de dados."
        )
    return handle, kernel32


def _release_single_instance_mutex(mutex) -> None:
    if mutex is None:
        return
    handle, kernel32 = mutex
    try:
        kernel32.ReleaseMutex(handle)
    finally:
        kernel32.CloseHandle(handle)


def _destroy_window_for_shutdown(window) -> None:
    """Skip pywebview's interactive quit prompt for an already-confirmed shutdown."""
    window.confirm_close = False
    window.destroy()


def _append_update_handoff_log(log_file: Path, level: str, message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    with log_file.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"{timestamp} {level} gim.update.handoff {message}\n")
        stream.flush()
        os.fsync(stream.fileno())


def _configure_logging() -> None:
    log_file = user_log_directory() / "desktop.log"
    handler = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=4, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[handler],
        force=True,
    )


def _wait_for_health(url: str, server: uvicorn.Server, timeout_seconds: float = 15) -> None:
    deadline = time.monotonic() + timeout_seconds
    target = urlsplit(url)
    if target.scheme != "http" or not target.hostname or target.port is None:
        raise ValueError("O healthcheck desktop deve apontar para o servidor HTTP local.")
    request_target = target.path or "/"
    if target.query:
        request_target += f"?{target.query}"
    last_error: OSError | http.client.HTTPException | None = None
    while time.monotonic() < deadline:
        if server.started:
            connection = http.client.HTTPConnection(target.hostname, target.port, timeout=0.5)
            try:
                connection.request("GET", request_target, headers={"Host": target.netloc})
                response = connection.getresponse()
                if response.status == 200:
                    logging.info("Local healthcheck passed at %s", url)
                    return
                last_error = OSError(f"healthcheck returned HTTP {response.status}")
            except (OSError, http.client.HTTPException) as exc:
                last_error = exc
            finally:
                connection.close()
        if not server.started and not getattr(server, "_started", False):
            time.sleep(0.05)
        else:
            time.sleep(0.1)
    message = "O servidor local não respondeu dentro do tempo esperado."
    raise RuntimeError(message) from last_error


def _show_startup_error(message: str) -> None:
    logging.exception(message)
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(0, message, "Guild Idle Manager", 0x10)


def _skip_pywebview_early_webview_focus(webview_module=None) -> None:
    """Avoid focusing WebView2 before its CoreWebView2 instance is ready.

    pywebview 6.2.1's WinForms Shown handler focuses the WebView2 control
    synchronously. On this runtime that blocks the UI thread before
    CoreWebView2InitializationCompleted, leaving the desktop window blank.
    The window manager still activates the form normally; mouse interaction
    focuses the browser after it is ready.
    """
    if os.name != "nt":
        return
    if webview_module is None:
        import webview as webview_module

    from webview.platforms import winforms

    browser_form = winforms.BrowserView.BrowserForm
    if getattr(browser_form, "_gim_skip_early_webview_focus", False):
        return
    if not hasattr(browser_form, "on_shown") or not hasattr(winforms, "is_cef"):
        raise RuntimeError("A versão do pywebview não oferece o ponto de compatibilidade WinForms esperado.")

    def on_shown_without_early_focus(form, *_args):
        if not winforms.is_cef:
            form.shown.set()

    browser_form.on_shown = on_shown_without_early_focus
    browser_form._gim_skip_early_webview_focus = True
    logging.info("Applied WinForms WebView2 early-focus compatibility for pywebview")


def _verified_update_handoff(
    installer_path: Path,
    parent_pid: int,
    expected_version: str,
    expected_sha256: str,
) -> None:
    """Wait for this app to exit, then open only the already verified Setup."""
    if os.name != "nt":
        raise RuntimeError("A instalação de releases só está disponível no Windows.")
    if len(expected_sha256) != 64 or any(char not in "0123456789abcdefABCDEF" for char in expected_sha256):
        raise ValueError("SHA256 esperado do Setup inválido.")
    installer = installer_path.resolve(strict=True)
    temp_root = Path(tempfile.gettempdir()).resolve()
    staging = installer.parent
    if staging.parent != temp_root or not staging.name.startswith("gim-release-update-"):
        raise RuntimeError("O Setup não está na pasta temporária esperada.")
    log_file = user_log_directory() / "update-handoff.log"

    helper = r"""
$ErrorActionPreference = 'Stop'
$setup = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__SETUP__'))
$logFile = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__LOG__'))
$expectedVersion = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__VERSION__'))
$staging = [IO.Path]::GetDirectoryName($setup)
$setupStdout = Join-Path $staging 'setup.stdout.log'
$setupStderr = Join-Path $staging 'setup.stderr.log'
$expectedLocalAppData = [IO.Path]::GetFullPath($env:LOCALAPPDATA)
$dataFolder = '__DATA_FOLDER__'
$installDirectory = Join-Path (Join-Path $expectedLocalAppData 'Programs') $dataFolder
$runtimeDirectory = if ($dataFolder -eq 'GuildIdleManagerStable') { Join-Path $installDirectory 'runtime' } else { $installDirectory }
$handoffLockPath = Join-Path (Join-Path $expectedLocalAppData $dataFolder) 'locks\update-handoff.lock'
$mutexName = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__MUTEX__'))
$readyFile = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__READY__'))
$setupResult = Join-Path $staging ('.setup-result-' + [Guid]::NewGuid().ToString('N') + '.txt')
$parentPid = __PID__
$setupStarted = $false
$setupIntegrityRejected = $false
$previousExeHash = $null
$setupExitCode = $null
$handoffLock = $null
$updateMutex = $null
$mutexAcquired = $false
function Write-HandoffLog([string]$level, [string]$message) {
    $line = "$(Get-Date -Format o) $level gim.update.handoff $message"
    try {
        [IO.File]::AppendAllText($logFile, $line + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    } catch {
        Write-Output $line
    }
}
function Show-HandoffMessage([string]$message, [string]$icon) {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show(
        $message, 'Guild Idle Manager', 'OK', $icon
    ) | Out-Null
}
function Write-SetupOutputToHandoffLog([string]$path, [string]$streamName) {
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        Get-Content -LiteralPath $path | ForEach-Object {
            Write-HandoffLog "SETUP-$streamName" ([string]$_)
        }
    }
}
function Get-HandoffSha256([IO.Stream]$stream) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
    finally { $sha.Dispose() }
}
function Get-HandoffFileSha256([string]$path) {
    $stream = [IO.File]::OpenRead($path)
    try { return (Get-HandoffSha256 $stream) }
    finally { $stream.Dispose() }
}
try {
    New-Item -ItemType Directory -Path ([IO.Path]::GetDirectoryName($handoffLockPath)) -Force | Out-Null
    try {
        $handoffLock = [IO.File]::Open(
            $handoffLockPath,
            [IO.FileMode]::OpenOrCreate,
            [IO.FileAccess]::ReadWrite,
            [IO.FileShare]::None
        )
    } catch {
        Write-HandoffLog 'WARNING' "Another update handoff is already running for this user profile; duplicate helper skipped: $setup"
        return
    }
    try {
        $updateMutex = [Threading.Mutex]::OpenExisting($mutexName)
        [IO.File]::WriteAllText($readyFile, 'READY', [Text.UTF8Encoding]::new($false))
    } catch {
        throw "Não foi possível reservar a instalação enquanto o launcher encerra: $($_.Exception.Message)"
    }
    try {
        $updateMutex.WaitOne() | Out-Null
        $mutexAcquired = $true
    } catch [Threading.AbandonedMutexException] {
        $mutexAcquired = $true
        Write-HandoffLog 'WARNING' 'Previous launcher exited unexpectedly; update helper acquired its abandoned profile mutex'
    }
    Write-HandoffLog 'INFO' "Helper started; waiting for application PID $parentPid; setup=$setup"
    $parent = Get-Process -Id $parentPid -ErrorAction SilentlyContinue
    if ($parent -and -not $parent.WaitForExit(30000)) {
        Write-HandoffLog 'ERROR' "Application PID $parentPid did not exit after 30 seconds; setup preserved"
        Show-HandoffMessage "O Guild Idle Manager ainda não encerrou completamente. Feche o jogo e tente atualizar novamente pelo launcher.`nRegistro: $logFile" 'Warning'
        return
    }
    Write-HandoffLog 'INFO' "Application PID $parentPid exited; starting verified Setup visibly as the current user"
    if ($dataFolder -eq 'GuildIdleManagerStable') {
        $previousExe = Join-Path $runtimeDirectory 'GuildIdleManager.exe'
        $previousExeHash = Get-HandoffFileSha256 $previousExe
    }
    if (Test-Path -LiteralPath $setupResult) {
        Remove-Item -LiteralPath $setupResult -Force
    }
    $env:GIM_SETUP_RESULT = $setupResult
    $env:GIM_SETUP_EXPECTED_LOCALAPPDATA = $expectedLocalAppData
    $setupStream = $null
    try {
        $setupIntegrityRejected = $true
        # Keep Windows from allowing writes or file replacement between hash and launch.
        $setupStream = [IO.File]::Open($setup, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        if ((Get-HandoffSha256 $setupStream) -ine '__EXPECTED_SHA256__') {
            throw 'O SHA256 do Setup diverge do manifesto verificado.'
        }
        $setupIntegrityRejected = $false
        $process = Start-Process -FilePath $setup -WorkingDirectory $staging -PassThru -Wait -WindowStyle Normal `
            -RedirectStandardOutput $setupStdout -RedirectStandardError $setupStderr
    } finally {
        if ($null -ne $setupStream) { $setupStream.Dispose() }
        Remove-Item Env:GIM_SETUP_RESULT -ErrorAction SilentlyContinue
        Remove-Item Env:GIM_SETUP_EXPECTED_LOCALAPPDATA -ErrorAction SilentlyContinue
    }
    $setupStarted = $true
    $setupExitCode = $process.ExitCode
    Write-SetupOutputToHandoffLog $setupStdout 'STDOUT'
    Write-SetupOutputToHandoffLog $setupStderr 'STDERR'
    Write-HandoffLog 'INFO' "Setup finished with exit code $setupExitCode"
    if ($setupExitCode -eq 0) {
        $deadline = [DateTime]::UtcNow.AddSeconds(180)
        while (-not (Test-Path -LiteralPath $setupResult -PathType Leaf) -and [DateTime]::UtcNow -lt $deadline) {
            Start-Sleep -Milliseconds 250
        }
        if (-not (Test-Path -LiteralPath $setupResult -PathType Leaf)) {
            throw 'O Setup terminou sem confirmar a instalacao do pacote.'
        }
        $setupResultText = Get-Content -LiteralPath $setupResult -Raw
        $fields = $setupResultText.Split('|')
        if ($fields.Count -ne 4 -or $fields[0] -cne 'SUCCESS' -or $fields[1] -cne $expectedVersion -or
            -not [string]::Equals($fields[2], $installDirectory, [StringComparison]::OrdinalIgnoreCase) -or
            -not [string]::Equals($fields[3], $expectedLocalAppData, [StringComparison]::OrdinalIgnoreCase)) {
            throw "O Setup nao confirmou a versao e o perfil temporario esperados: $($setupResultText.Trim())"
        }
        Write-HandoffLog 'INFO' "Installer confirmed target profile and version: $setupResultText"
    }
    if ($setupExitCode -eq 0 -and $expectedVersion) {
        $installMarker = Join-Path $installDirectory '.gim-desktop-install.json'
        if (-not (Test-Path -LiteralPath $installMarker -PathType Leaf)) {
            throw "Setup terminou sem o marcador de instalacao esperado em $installMarker"
        }
        $installedIdentity = Get-Content -LiteralPath $installMarker -Raw | ConvertFrom-Json
        $expectedChannel = if ($dataFolder -eq 'GuildIdleManagerStable') { 'stable' } else { '__INSTALLED_CHANNEL__' }
        if ($installedIdentity.product -cne 'org.guildidlemanager.desktop' -or $installedIdentity.channel -cne $expectedChannel) {
            throw 'O marcador da instalação não corresponde ao produto e canal esperados.'
        }
        if ($installedIdentity.version -ne $expectedVersion) {
            throw "Setup terminou com a versao instalada '$($installedIdentity.version)', esperada '$expectedVersion'."
        }
        $installedExe = Join-Path $runtimeDirectory 'GuildIdleManager.exe'
        $versionProbe = Join-Path $staging ('.installed-version-' + [Guid]::NewGuid().ToString('N') + '.txt')
        if (Test-Path -LiteralPath $versionProbe) {
            Remove-Item -LiteralPath $versionProbe -Force
        }
        $env:GIM_VERSION_RESULT = $versionProbe
        try {
            $versionProcess = Start-Process -FilePath $installedExe -ArgumentList '--version' -PassThru -Wait -WindowStyle Hidden
        } finally {
            Remove-Item Env:GIM_VERSION_RESULT -ErrorAction SilentlyContinue
        }
        if ($versionProcess.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $versionProbe -PathType Leaf)) {
            throw 'O aplicativo instalado nao respondeu a verificacao de versao apos o Setup.'
        }
        $installedVersion = (Get-Content -LiteralPath $versionProbe -Raw).Trim()
        if ($installedVersion -ne $expectedVersion) {
            throw "O executavel instalado reporta '$installedVersion', esperada '$expectedVersion'."
        }
        Remove-Item -LiteralPath $versionProbe -Force
        Write-HandoffLog 'INFO' "Installed version verified: $installedVersion"
        if ($mutexAcquired) {
            $updateMutex.ReleaseMutex()
            $mutexAcquired = $false
        }
        $updateMutex.Dispose()
        $updateMutex = $null
        Write-HandoffLog 'INFO' 'Starting updated campaign selector through the installed shortcut target'
        Start-Process -FilePath $installedExe -ArgumentList '--play' -WorkingDirectory $runtimeDirectory -WindowStyle Normal | Out-Null
    }
    if ($setupExitCode -ne 0) {
        Show-HandoffMessage "O Setup terminou com o código $setupExitCode. Tente atualizar novamente pelo launcher.`nRegistro: $logFile" 'Warning'
    }
} catch {
    if ($setupStarted) { $setupExitCode = 1 }
    Write-SetupOutputToHandoffLog $setupStdout 'STDOUT'
    Write-SetupOutputToHandoffLog $setupStderr 'STDERR'
    Write-HandoffLog 'ERROR' "Handoff failed: $($_.Exception.ToString()); setup preserved at $setup"
    if ($setupIntegrityRejected) {
        Show-HandoffMessage "Não foi possível confirmar a integridade do instalador. Ele não foi executado. Abra o launcher e faça um novo download verificado.`nRegistro: $logFile" 'Error'
    } else {
        Show-HandoffMessage "Não foi possível concluir a atualização. Tente novamente pelo launcher.`nMotivo: $($_.Exception.Message)`nRegistro: $logFile" 'Error'
    }
} finally {
    if ($updateMutex -ne $null) {
        if ($mutexAcquired) { try { $updateMutex.ReleaseMutex() } catch { } }
        $updateMutex.Dispose()
    }
    if ($handoffLock -ne $null) {
        $handoffLock.Dispose()
    }
    if ($setupStarted -and $setupExitCode -ne 0 -and $dataFolder -eq 'GuildIdleManagerStable') {
        try {
            $oldExe = Join-Path $runtimeDirectory 'GuildIdleManager.exe'
            $oldMarker = Join-Path $installDirectory '.gim-desktop-install.json'
            foreach ($candidate in @($oldExe, $oldMarker)) {
                $item = Get-Item -LiteralPath $candidate -Force
                while ($item) {
                    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Caminho de recuperação redirecionado.' }
                    $item = if ($item -is [IO.FileInfo]) { $item.Directory } else { $item.Parent }
                }
            }
            $oldIdentity = Get-Content -LiteralPath $oldMarker -Raw | ConvertFrom-Json
            if ($oldIdentity.product -ceq 'org.guildidlemanager.desktop' -and
                $oldIdentity.channel -ceq 'stable' -and $oldIdentity.version -ceq '__PREVIOUS_VERSION__' -and
                $previousExeHash -and (Get-HandoffFileSha256 $oldExe) -ceq $previousExeHash) {
                Start-Process -FilePath $oldExe -ArgumentList '--play' -WorkingDirectory $runtimeDirectory -WindowStyle Normal | Out-Null
            }
        } catch {
            Write-HandoffLog 'WARNING' "Previous stable installation could not be reopened: $($_.Exception.Message)"
        }
    }
    $temp = [IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') + '\'
    $full = [IO.Path]::GetFullPath($staging)
    if ($setupStarted -and $setupExitCode -eq 0 -and $full.StartsWith($temp, [StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path -Leaf $full).StartsWith('gim-release-update-')) {
        try {
            Remove-Item -LiteralPath $full -Recurse -Force -ErrorAction Stop
            Write-HandoffLog 'INFO' 'Successful Setup staging directory removed'
        } catch {
            Write-HandoffLog 'WARNING' "Could not remove successful Setup staging directory: $($_.Exception.Message)"
        }
    }
}
""".replace("__SETUP__", base64.b64encode(str(installer).encode("utf-8")).decode("ascii"))
    helper = helper.replace("__LOG__", base64.b64encode(str(log_file).encode("utf-8")).decode("ascii"))
    helper = helper.replace(
        "__VERSION__",
        base64.b64encode((expected_version or "").encode("utf-8")).decode("ascii"),
    )
    helper = helper.replace("__PID__", str(parent_pid))
    helper = helper.replace("__DATA_FOLDER__", desktop_data_folder())
    helper = helper.replace("__EXPECTED_SHA256__", expected_sha256)
    helper = helper.replace("__PREVIOUS_VERSION__", APP_VERSION)
    from app.services.github_releases import read_installed_channel

    helper = helper.replace("__INSTALLED_CHANNEL__", read_installed_channel() or "DEV")
    mutex_name = _instance_mutex_name()
    helper = helper.replace("__MUTEX__", base64.b64encode(mutex_name.encode("utf-8")).decode("ascii"))
    ready_file = staging / ".handoff-ready"
    ready_file.unlink(missing_ok=True)
    helper = helper.replace("__READY__", base64.b64encode(str(ready_file).encode("utf-8")).decode("ascii"))
    helper_env = {**os.environ}
    helper_env["GIM_UPDATE_HANDOFF_SCRIPT_B64"] = base64.b64encode(helper.encode("utf-8")).decode("ascii")
    # The full EncodedCommand can exceed CreateProcessW's command-line limit.
    bootstrap = (
        "$body = $env:GIM_UPDATE_HANDOFF_SCRIPT_B64; "
        "Remove-Item Env:GIM_UPDATE_HANDOFF_SCRIPT_B64; "
        "& ([ScriptBlock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($body))))"
    )
    encoded = base64.b64encode(bootstrap.encode("utf-16le")).decode("ascii")
    windows = Path(os.environ.get("WINDIR", r"C:\Windows"))
    powershell = windows / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    _append_update_handoff_log(log_file, "INFO", f"Launcher received verified Setup handoff; pid={parent_pid}; setup={installer}")
    if not powershell.is_file():
        _append_update_handoff_log(log_file, "ERROR", f"Windows PowerShell not found at {powershell}; setup preserved at {installer}")
        raise RuntimeError("Windows PowerShell não está disponível para abrir o Setup.")
    logging.info("Verified update handoff requested: pid=%s installer=%s", parent_pid, installer)
    try:
        with log_file.open("a", encoding="utf-8") as helper_output:
            process = subprocess.Popen(
                [str(powershell), "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
                cwd=str(staging),
                env=helper_env,
                close_fds=True,
                stdout=helper_output,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
    except Exception as exc:
        _append_update_handoff_log(log_file, "ERROR", f"Could not start PowerShell helper; setup preserved at {installer}; error={exc}")
        raise
    _append_update_handoff_log(log_file, "INFO", f"PowerShell helper process started; pid={process.pid}")
    ready_deadline = time.monotonic() + 8
    while time.monotonic() < ready_deadline and not ready_file.is_file():
        if callable(getattr(process, "poll", None)) and process.poll() is not None:
            break
        time.sleep(0.05)
    if not ready_file.is_file():
        raise RuntimeError("O processo auxiliar não reservou o perfil para concluir a atualização.")
    ready_file.unlink(missing_ok=True)
    logging.info("Verified update PowerShell helper started: pid=%s", process.pid)


def run() -> None:
    if os.name != "nt":
        raise RuntimeError("O aplicativo desktop exige o Windows.")
    os.environ["APP_MODE"] = "desktop"
    _configure_logging()
    try:
        instance_mutex = _acquire_single_instance_mutex()
    except DesktopAlreadyRunningError as exc:
        logging.warning("%s", exc)
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(0, str(exc), "Guild Idle Manager", 0x30)
        return

    listener = None
    server: uvicorn.Server | None = None
    server_thread: threading.Thread | None = None
    restart_requested = threading.Event()

    try:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        port = listener.getsockname()[1]
        allowed_host = f"127.0.0.1:{port}"
        origin = f"http://{allowed_host}"
        logging.info("Starting loopback server at %s", origin)

        from app.main import app

        app.state.desktop_allowed_host = allowed_host
        app.state.desktop_allowed_origin = origin
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_config=None,
            log_level="info",
            access_log=False,
        )
        server = uvicorn.Server(config)
        server_thread = threading.Thread(
            target=lambda: server.run(sockets=[listener]),
            name="gim-local-api",
            daemon=True,
        )
        server_thread.start()
        _wait_for_health(f"{origin}/desktop/health", server)

        import webview

        _skip_pywebview_early_webview_focus(webview)

        from app.desktop.bridge import DesktopBridge

        bridge = DesktopBridge(app.state.campaign_service, app.state.clock_guard)
        logging.info("Opening pywebview window")
        window = webview.create_window(
            "Guild Idle Manager",
            url=f"{origin}/desktop/campaigns",
            js_api=bridge,
            width=1120,
            height=820,
            min_size=(760, 600),
            resizable=True,
            confirm_close=True,
            text_select=True,
        )

        def request_local_checkout_restart() -> None:
            restart_requested.set()
            if server is not None:
                server.should_exit = True
            try:
                _destroy_window_for_shutdown(window)
            except Exception:
                logging.exception("Could not close the desktop window for local checkout restart")

        app.state.request_local_checkout_restart = request_local_checkout_restart

        def request_verified_update_install(installer_path: Path, expected_version: str, expected_sha256: str) -> None:
            logging.info("Verified update install callback received: installer=%s", installer_path)
            try:
                _verified_update_handoff(installer_path, os.getpid(), expected_version, expected_sha256)
            except Exception as exc:
                logging.exception("Could not start the verified Setup handoff")
                ctypes.windll.user32.MessageBoxW(
                    0,
                    "Não foi possível preparar a abertura do Setup verificado. "
                    f"O arquivo baixado foi preservado para tentativa manual em:\n{installer_path}\n\n"
                    f"Motivo: {exc}",
                    "Guild Idle Manager",
                    0x10,
                )
                return
            logging.info("Closing desktop window for verified update handoff")
            if server is not None:
                server.should_exit = True
            try:
                _destroy_window_for_shutdown(window)
            except Exception:
                logging.exception("Could not close the desktop window for verified Setup")

        app.state.request_verified_update_install = request_verified_update_install
        bridge._window = window
        window.events.closed += lambda: setattr(server, "should_exit", True)
        webview_storage = user_data_directory() / "webview"
        webview_storage.mkdir(parents=True, exist_ok=True)
        logging.info("Using stable WebView2 user data at %s", webview_storage)
        webview.start(gui="edgechromium", storage_path=str(webview_storage))
    except Exception as exc:
        _show_startup_error(f"Não foi possível iniciar o Guild Idle Manager: {exc}")
        raise
    finally:
        if server is not None:
            server.should_exit = True
        if server_thread is not None:
            server_thread.join(timeout=12)
            if server_thread.is_alive():
                logging.error("O servidor local nao encerrou dentro do prazo.")
        try:
            if listener is not None:
                listener.close()
        finally:
            _release_single_instance_mutex(instance_mutex)

    if restart_requested.is_set():
        if server_thread is not None and server_thread.is_alive():
            logging.error("O servidor local ainda está ativo; o checkout não será reiniciado para evitar duas instâncias.")
            _show_startup_error("O aplicativo não encerrou completamente. Feche-o antes de reiniciar a versão local.")
            return
        try:
            environment = os.environ.copy()
            environment["APP_MODE"] = "desktop"
            repository_root = Path(__file__).resolve().parents[2]
            subprocess.Popen(
                [sys.executable, "-m", "app.desktop"],
                cwd=repository_root,
                env=environment,
                close_fds=True,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
            logging.info("Restarted the desktop app from the current local checkout")
        except Exception as exc:
            logging.exception("Could not restart the desktop app from the local checkout")
            _show_startup_error(f"Não foi possível reiniciar o checkout local: {exc}")


if __name__ == "__main__":
    run()
