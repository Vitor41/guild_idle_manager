from contextlib import ExitStack
import os
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch
import base64
import hashlib

from app.desktop import launcher


class _Listener:
    def __init__(self):
        self.bound = None
        self.closed = False

    def setsockopt(self, *_args):
        pass

    def bind(self, address):
        self.bound = address

    def listen(self, _backlog):
        pass

    def getsockname(self):
        return ("127.0.0.1", 48123)

    def close(self):
        self.closed = True


class _Thread:
    instances = []

    def __init__(self, target, **kwargs):
        self.target = target
        self.kwargs = kwargs
        self.started = False
        self.joined = False
        self.instances.append(self)

    def start(self):
        self.started = True
        self.target()

    def join(self, timeout=None):
        self.joined = True
        self.timeout = timeout

    def is_alive(self):
        return False


class _ClosedEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class DesktopLauncherUnitTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "The update helper uses Windows process creation flags.")
    def test_hidden_powershell_helper_executes_with_create_no_window(self):
        with tempfile.TemporaryDirectory(prefix="gim-hidden-helper-") as temp_dir:
            marker = Path(temp_dir) / "helper-ran.txt"
            powershell = (
                Path(os.environ.get("WINDIR", r"C:\Windows"))
                / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            )
            script = f"[IO.File]::WriteAllText('{marker}', 'executed')"
            encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
            output_path = Path(temp_dir) / "helper-output.log"
            with output_path.open("ab") as output:
                helper = subprocess.Popen(
                    [
                        str(powershell), "-NoProfile", "-WindowStyle", "Hidden",
                        "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded,
                    ],
                    close_fds=True,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
                )
                self.assertEqual(helper.wait(timeout=15), 0)

            self.assertEqual(marker.read_text(encoding="utf-8"), "executed")

    @unittest.skipUnless(os.name == "nt", "Verified release handoff uses Windows PowerShell.")
    def test_verified_update_handoff_logs_helper_and_preserves_failed_setup(self):
        with tempfile.TemporaryDirectory(prefix="gim-release-update-") as staging_dir, \
             tempfile.TemporaryDirectory(prefix="gim-test-windows-") as windows_dir:
            installer = Path(staging_dir) / "GuildIdleManager-DEV-Setup.exe"
            installer.write_bytes(b"test setup placeholder")
            powershell = Path(windows_dir) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            powershell.parent.mkdir(parents=True)
            powershell.touch()
            test_logs = Path(windows_dir) / "logs"
            test_logs.mkdir()
            isolated_local_app_data = Path(windows_dir) / "LocalAppData"
            isolated_local_app_data.mkdir()

            def start_helper(command, **_kwargs):
                helper_text = base64.b64decode(_kwargs["env"]["GIM_UPDATE_HANDOFF_SCRIPT_B64"]).decode("utf-8")
                ready_match = re.search(r"\$readyFile = \[Text\.Encoding\]::UTF8\.GetString\(\[Convert\]::FromBase64String\('([^']+)'\)\)", helper_text)
                self.assertIsNotNone(ready_match, helper_text)
                ready_path = Path(base64.b64decode(ready_match.group(1)).decode("utf-8"))
                ready_path.write_text("READY", encoding="utf-8")
                return SimpleNamespace(pid=4321, poll=lambda: None)

            isolated_environment = os.environ.copy()
            isolated_environment["LOCALAPPDATA"] = str(isolated_local_app_data)

            def without_windows_mutex(script):
                return script.replace(
                    "$updateMutex = [Threading.Mutex]::OpenExisting($mutexName)", "$updateMutex = $null",
                ).replace("$updateMutex.WaitOne() | Out-Null", "$mutexAcquired = $true")

            with patch.dict(os.environ, {"WINDIR": str(windows_dir), "LOCALAPPDATA": str(isolated_local_app_data)}), \
                 patch.object(launcher, "user_log_directory", return_value=test_logs), \
                 patch.object(launcher.subprocess, "Popen", side_effect=start_helper) as popen:
                launcher._verified_update_handoff(installer, 1234, "0.6.2", hashlib.sha256(installer.read_bytes()).hexdigest())

            command = popen.call_args.args[0]
            bootstrap = base64.b64decode(command[-1]).decode("utf-16le")
            self.assertIn("Remove-Item Env:GIM_UPDATE_HANDOFF_SCRIPT_B64", bootstrap)
            self.assertNotIn("-ExecutionPolicy", command)
            self.assertLess(len(command[-1]), 2048)
            helper = base64.b64decode(popen.call_args.kwargs["env"]["GIM_UPDATE_HANDOFF_SCRIPT_B64"]).decode("utf-8")
            self.assertIn("Write-HandoffLog", helper)
            self.assertIn("FromBase64String", helper)
            self.assertIn("$dataFolder = 'GuildIdleManager'", helper)
            self.assertIn("$fields.Count -ne 4", helper)
            self.assertIn("[string]::Equals($fields[2], $installDirectory", helper)
            self.assertIn("[string]::Equals($fields[3], $expectedLocalAppData", helper)
            self.assertIn("$installedIdentity.product -cne 'org.guildidlemanager.desktop'", helper)
            self.assertIn("$oldIdentity.channel -ceq 'stable'", helper)
            self.assertNotIn("Get-FileHash", helper)
            self.assertIn("$handoffLockPath = Join-Path (Join-Path $expectedLocalAppData $dataFolder) 'locks\\update-handoff.lock'", helper)
            self.assertIn("$updateMutex.WaitOne()", helper)
            self.assertIn("$mutexAcquired = $true", helper)
            self.assertIn("$logFile =", helper)
            self.assertIn("AppendAllText", helper)
            self.assertNotIn("Add-Content", helper)
            self.assertIn("WaitForExit(30000)", helper)
            self.assertIn("-WindowStyle Normal", helper)
            self.assertIn("as the current user", helper)
            self.assertIn("-RedirectStandardOutput $setupStdout", helper)
            self.assertIn("-RedirectStandardError $setupStderr", helper)
            self.assertIn("Setup finished with exit code", helper)
            self.assertIn("Installed version verified", helper)
            self.assertIn(base64.b64encode(b"0.6.2").decode("ascii"), helper)
            self.assertIn("$installDirectory = Join-Path (Join-Path $expectedLocalAppData 'Programs') $dataFolder", helper)
            self.assertRegex(helper, r"\$setupResult = Join-Path \$staging \('\.setup-result-' \+ \[Guid\]::NewGuid\(\)")
            self.assertIn("Remove-Item -LiteralPath $setupResult -Force", helper)
            self.assertLess(helper.index("Remove-Item -LiteralPath $setupResult -Force"), helper.index("$process = Start-Process -FilePath $setup"))
            self.assertRegex(helper, r"\$versionProbe = Join-Path \$staging \('\.installed-version-' \+ \[Guid\]::NewGuid\(\)")
            self.assertIn("Remove-Item -LiteralPath $versionProbe -Force", helper)
            self.assertLess(helper.index("Remove-Item -LiteralPath $versionProbe -Force"), helper.index("$versionProcess = Start-Process"))
            self.assertIn("$setupExitCode -eq 0", helper)
            self.assertIn("setup preserved", helper)
            self.assertEqual(command[0], str(powershell))
            self.assertEqual(popen.call_args.kwargs["stderr"], subprocess.STDOUT)
            self.assertEqual(popen.call_args.kwargs["cwd"], str(installer.parent))
            self.assertEqual(Path(popen.call_args.kwargs["stdout"].name).name, "update-handoff.log")
            creationflags = popen.call_args.kwargs["creationflags"]
            self.assertTrue(creationflags & subprocess.CREATE_NO_WINDOW)
            self.assertTrue(creationflags & subprocess.CREATE_NEW_PROCESS_GROUP)
            self.assertFalse(creationflags & subprocess.DETACHED_PROCESS)
            popen.assert_called_once()

            parser_script = Path(windows_dir) / "parse-powershell.ps1"
            parser_script.write_text(
                "param([string]$Path)\n"
                "$tokens = $null; $errors = $null\n"
                "[System.Management.Automation.Language.Parser]::ParseFile($Path, [ref]$tokens, [ref]$errors) | Out-Null\n"
                "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_ }; exit 1 }\n",
                encoding="utf-8",
            )
            helper_file = Path(windows_dir) / "verified-handoff.ps1"
            helper_file.write_text(helper, encoding="utf-8")
            real_windows = Path(os.environ.get("WINDIR", r"C:\Windows"))
            real_powershell = real_windows / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            parsed = subprocess.run(
                [str(real_powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(parser_script), str(helper_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(parsed.returncode, 0, parsed.stderr)

            simulated = without_windows_mutex(helper.replace("$parentPid = 1234", "$parentPid = 2147483647"))
            simulated = simulated.replace(
                "    try {\n        $updateMutex = [Threading.Mutex]::OpenExisting($mutexName)\n"
                "        [IO.File]::WriteAllText($readyFile, 'READY', [Text.UTF8Encoding]::new($false))\n"
                "    } catch {\n        throw \"N\u00e3o foi poss\u00edvel reservar a instala\u00e7\u00e3o enquanto o launcher encerra: $($_.Exception.Message)\"\n    }",
                "    $updateMutex = $null\n    [IO.File]::WriteAllText($readyFile, 'READY', [Text.UTF8Encoding]::new($false))",
            ).replace("$updateMutex.WaitOne() | Out-Null", "$mutexAcquired = $true")
            simulated = simulated.replace(
                "function Show-HandoffMessage([string]$message, [string]$icon) {\n"
                "    Add-Type -AssemblyName System.Windows.Forms\n"
                "    [System.Windows.Forms.MessageBox]::Show(\n"
                "        $message, 'Guild Idle Manager', 'OK', $icon\n"
                "    ) | Out-Null\n"
                "}",
                "function Show-HandoffMessage([string]$message, [string]$icon) { Write-HandoffLog 'UI' $message }",
            )
            setup_start = (
                "$process = Start-Process -FilePath $setup -WorkingDirectory $staging -PassThru -Wait -WindowStyle Normal `\n"
                "            -RedirectStandardOutput $setupStdout -RedirectStandardError $setupStderr"
            )
            self.assertIn(setup_start, simulated)
            simulated = simulated.replace(
                setup_start,
                "try {\n"
                "    $attempt = [IO.File]::Open($setup, [IO.FileMode]::Open, "
                "[IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)\n"
                "    $attempt.Dispose()\n"
                "    throw 'Setup bytes were writable at launch'\n"
                "} catch [IO.IOException] {\n"
                "    throw [System.InvalidOperationException]::new('Simulated SmartScreen blocked Setup')\n"
                "}",
            )
            simulated_file = Path(windows_dir) / "simulated-handoff.ps1"
            simulated_file.write_text(simulated, encoding="utf-8")
            exercised = subprocess.run(
                [str(real_powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(simulated_file)],
                capture_output=True,
                text=True,
                check=False,
                env=isolated_environment,
            )
            self.assertEqual(exercised.returncode, 0, exercised.stderr)
            handoff_log = (test_logs / "update-handoff.log").read_text(encoding="utf-8")
            self.assertIn("Simulated SmartScreen blocked Setup", handoff_log)
            self.assertIn(str(installer), handoff_log)
            self.assertTrue(installer.is_file(), "Failed handoff must preserve the verified Setup")
            original = installer.read_bytes()
            try:
                installer.write_bytes(b"changed after preparation")
                rejected = subprocess.run(
                    [str(real_powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(simulated_file)],
                    capture_output=True, text=True, check=False, env=isolated_environment,
                )
                self.assertEqual(rejected.returncode, 0, rejected.stderr)
                log = (test_logs / "update-handoff.log").read_text(encoding="utf-8")
                rejected_log = log[len(handoff_log):]
                self.assertIn("SHA256 do Setup diverge", rejected_log)
                self.assertIn("novo download verificado", rejected_log)
                self.assertNotIn("tentativa manual", rejected_log)
                self.assertEqual(log.count("Simulated SmartScreen blocked Setup"), handoff_log.count("Simulated SmartScreen blocked Setup"))
            finally:
                installer.write_bytes(original)

            fake_setup = Path(windows_dir) / "simulated-setup.ps1"
            fake_setup.write_text(
                "[Console]::Out.WriteLine('SIMULATED_SETUP_STDOUT')\n"
                "[Console]::Error.WriteLine('SIMULATED_SETUP_STDERR')\n"
                "exit 17\n",
                encoding="utf-8",
            )
            stream_helper = without_windows_mutex(helper.replace("$parentPid = 1234", "$parentPid = 2147483647"))
            stream_helper = stream_helper.replace(
                "    try {\n        $updateMutex = [Threading.Mutex]::OpenExisting($mutexName)\n"
                "        [IO.File]::WriteAllText($readyFile, 'READY', [Text.UTF8Encoding]::new($false))\n"
                "    } catch {\n        throw \"N\u00e3o foi poss\u00edvel reservar a instala\u00e7\u00e3o enquanto o launcher encerra: $($_.Exception.Message)\"\n    }",
                "    $updateMutex = $null\n    [IO.File]::WriteAllText($readyFile, 'READY', [Text.UTF8Encoding]::new($false))",
            ).replace("$updateMutex.WaitOne() | Out-Null", "$mutexAcquired = $true")
            stream_helper = stream_helper.replace(
                "function Show-HandoffMessage([string]$message, [string]$icon) {\n"
                "    Add-Type -AssemblyName System.Windows.Forms\n"
                "    [System.Windows.Forms.MessageBox]::Show(\n"
                "        $message, 'Guild Idle Manager', 'OK', $icon\n"
                "    ) | Out-Null\n"
                "}",
                "function Show-HandoffMessage([string]$message, [string]$icon) {}",
            )
            fake_setup_command = (
                f"$process = Start-Process -FilePath '{real_powershell}' "
                f"-ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{fake_setup}\"' "
                "-WorkingDirectory $staging -PassThru -Wait -WindowStyle Normal `\n"
                "    -RedirectStandardOutput $setupStdout -RedirectStandardError $setupStderr"
            )
            stream_helper = stream_helper.replace(setup_start, fake_setup_command)
            stream_helper_file = Path(windows_dir) / "simulated-stream-handoff.ps1"
            stream_helper_file.write_text(stream_helper, encoding="utf-8")
            streamed = subprocess.run(
                [str(real_powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(stream_helper_file)],
                capture_output=True,
                text=True,
                check=False,
                env=isolated_environment,
            )
            self.assertEqual(streamed.returncode, 0, streamed.stderr)
            handoff_log = (test_logs / "update-handoff.log").read_text(encoding="utf-8")
            self.assertIn("SIMULATED_SETUP_STDOUT", handoff_log)
            self.assertIn("SIMULATED_SETUP_STDERR", handoff_log)
            self.assertIn("Setup finished with exit code 17", handoff_log)
            self.assertTrue(installer.is_file(), "A failed Setup must leave the release staging files available")

            # A stale fixed-name result from an earlier attempt must never satisfy this helper run.
            (Path(staging_dir) / "setup-result.txt").write_text(
                "SUCCESS|0.6.2|old-target|old-profile", encoding="utf-8"
            )
            stale_setup = Path(windows_dir) / "stale-success-setup.ps1"
            stale_setup.write_text("exit 0\n", encoding="utf-8")
            stale_helper = without_windows_mutex(helper.replace("$parentPid = 1234", "$parentPid = 2147483647"))
            stale_helper = stale_helper.replace(
                "function Show-HandoffMessage([string]$message, [string]$icon) {\n"
                "    Add-Type -AssemblyName System.Windows.Forms\n"
                "    [System.Windows.Forms.MessageBox]::Show(\n"
                "        $message, 'Guild Idle Manager', 'OK', $icon\n"
                "    ) | Out-Null\n"
                "}",
                "function Show-HandoffMessage([string]$message, [string]$icon) {}",
            )
            stale_helper = stale_helper.replace(
                "$deadline = [DateTime]::UtcNow.AddSeconds(180)",
                "$deadline = [DateTime]::UtcNow.AddMilliseconds(500)",
            )
            stale_command = (
                f"$process = Start-Process -FilePath '{real_powershell}' "
                f"-ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{stale_setup}\"' "
                "-WorkingDirectory $staging -PassThru -Wait -WindowStyle Normal `\n"
                "    -RedirectStandardOutput $setupStdout -RedirectStandardError $setupStderr"
            )
            stale_helper = stale_helper.replace(setup_start, stale_command)
            stale_helper_file = Path(windows_dir) / "stale-result-handoff.ps1"
            stale_helper_file.write_text(stale_helper, encoding="utf-8")
            stale_run = subprocess.run(
                [str(real_powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(stale_helper_file)],
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
                env=isolated_environment,
            )
            self.assertEqual(stale_run.returncode, 0, stale_run.stderr)
            handoff_log = (test_logs / "update-handoff.log").read_text(encoding="utf-8")
            self.assertNotIn("Installer confirmed target profile and version", handoff_log)
            self.assertIn("Setup terminou sem confirmar a instalacao do pacote", handoff_log)
            self.assertTrue(installer.is_file(), "A stale result must not make the helper delete its staging files")

            concurrent_setup = Path(windows_dir) / "concurrent-setup.ps1"
            concurrent_setup.write_text(
                "Start-Sleep -Seconds 2\n[Console]::Out.WriteLine('CONCURRENT_SETUP')\nexit 17\n",
                encoding="utf-8",
            )
            concurrent_helper = without_windows_mutex(helper.replace("$parentPid = 1234", "$parentPid = 2147483647"))
            concurrent_helper = concurrent_helper.replace(
                "function Show-HandoffMessage([string]$message, [string]$icon) {\n"
                "    Add-Type -AssemblyName System.Windows.Forms\n"
                "    [System.Windows.Forms.MessageBox]::Show(\n"
                "        $message, 'Guild Idle Manager', 'OK', $icon\n"
                "    ) | Out-Null\n"
                "}",
                "function Show-HandoffMessage([string]$message, [string]$icon) {}",
            )
            concurrent_command = (
                f"$process = Start-Process -FilePath '{real_powershell}' "
                f"-ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{concurrent_setup}\"' "
                "-WorkingDirectory $staging -PassThru -Wait -WindowStyle Normal `\n"
                "    -RedirectStandardOutput $setupStdout -RedirectStandardError $setupStderr"
            )
            concurrent_helper = concurrent_helper.replace(setup_start, concurrent_command)
            concurrent_paths = [Path(windows_dir) / f"concurrent-handoff-{index}.ps1" for index in range(2)]
            for helper_path in concurrent_paths:
                helper_path.write_text(concurrent_helper, encoding="utf-8")
            concurrent_processes = [
                subprocess.Popen(
                    [str(real_powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(helper_path)],
                    cwd=staging_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    env=isolated_environment,
                )
                for helper_path in concurrent_paths
            ]
            concurrent_results = [process.communicate(timeout=15) for process in concurrent_processes]
            self.assertTrue(all(process.returncode == 0 for process in concurrent_processes), concurrent_results)
            handoff_log = (test_logs / "update-handoff.log").read_text(encoding="utf-8")
            self.assertEqual(handoff_log.count("CONCURRENT_SETUP"), 1, handoff_log)
            self.assertTrue(installer.is_file(), "Concurrent failed Setup attempts must preserve the verified package")

    @unittest.skipUnless(os.name == "nt", "Verified release handoff uses Windows PowerShell.")
    def test_verified_update_handoff_logs_synchronous_helper_start_failure(self):
        with tempfile.TemporaryDirectory(prefix="gim-release-update-") as staging_dir, \
             tempfile.TemporaryDirectory(prefix="gim-test-windows-") as windows_dir:
            installer = Path(staging_dir) / "GuildIdleManager-DEV-Setup.exe"
            installer.write_bytes(b"test setup placeholder")
            powershell = Path(windows_dir) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            powershell.parent.mkdir(parents=True)
            powershell.touch()
            test_logs = Path(windows_dir) / "logs"
            test_logs.mkdir()

            with patch.dict(os.environ, {"WINDIR": windows_dir}), \
                 patch.object(launcher, "user_log_directory", return_value=test_logs), \
                 patch.object(launcher.subprocess, "Popen", side_effect=OSError("simulated helper failure")):
                with self.assertRaisesRegex(OSError, "simulated helper failure"):
                    launcher._verified_update_handoff(installer, 1234, "0.6.2", "a" * 64)

            handoff_log = (test_logs / "update-handoff.log").read_text(encoding="utf-8")
            self.assertIn("Launcher received verified Setup handoff", handoff_log)
            self.assertIn("Could not start PowerShell helper", handoff_log)
            self.assertTrue(installer.is_file(), "Failed helper startup must preserve the verified Setup")

    def test_programmatic_shutdown_skips_pywebview_quit_prompt(self):
        state = {"confirm_close": True, "destroyed": False}

        class Window:
            @property
            def confirm_close(self):
                return state["confirm_close"]

            @confirm_close.setter
            def confirm_close(self, value):
                state["confirm_close"] = value

            def destroy(self):
                state["destroyed"] = True
                self.close_prompt_would_show = self.confirm_close

        window = Window()
        launcher._destroy_window_for_shutdown(window)

        self.assertFalse(state["confirm_close"])
        self.assertTrue(state["destroyed"])
        self.assertFalse(window.close_prompt_would_show)

    def _run_with_stubs(self, health_error=None):
        listener = _Listener()
        data_directory = tempfile.TemporaryDirectory(prefix="gim-launcher-test-data-")
        webview_storage = Path(data_directory.name) / "webview"
        app = SimpleNamespace(state=SimpleNamespace(campaign_service=object(), clock_guard=object()))
        servers = []
        config_calls = []

        class FakeServer:
            def __init__(self, config):
                self.config = config
                self.started = False
                self.should_exit = False
                servers.append(self)

            def run(self, sockets):
                self.started = True
                self.sockets = sockets

        closed = _ClosedEvent()
        window = SimpleNamespace(events=SimpleNamespace(closed=closed))
        bridge_module = ModuleType("app.desktop.bridge")

        class FakeBridge:
            def __init__(self, campaigns, clock_guard):
                self.campaigns = campaigns
                self.clock_guard = clock_guard
                self._window = None

        bridge_module.DesktopBridge = FakeBridge
        webview_module = ModuleType("webview")
        webview_module.create_window = Mock(return_value=window)
        focus_compatibility = Mock()

        def start_webview(**kwargs):
            self.assertEqual(kwargs, {"gui": "edgechromium", "storage_path": str(webview_storage)})
            self.assertTrue(webview_storage.is_dir())
            focus_compatibility.assert_called_once_with(webview_module)
            for handler in closed.handlers:
                handler()

        webview_module.start = Mock(side_effect=start_webview)
        main_module = ModuleType("app.main")
        main_module.app = app
        _Thread.instances = []

        def make_config(*args, **kwargs):
            config_calls.append((args, kwargs))
            return SimpleNamespace(args=args, kwargs=kwargs)

        with ExitStack() as stack:
            stack.callback(data_directory.cleanup)
            stack.enter_context(patch.dict(os.environ, {"APP_MODE": "web"}))
            stack.enter_context(patch.dict(sys.modules, {
                "app.main": main_module,
                "app.desktop.bridge": bridge_module,
                "webview": webview_module,
            }))
            stack.enter_context(patch.object(launcher, "_configure_logging"))
            stack.enter_context(patch.object(launcher, "user_data_directory", return_value=Path(data_directory.name)))
            stack.enter_context(patch.object(
                launcher,
                "_skip_pywebview_early_webview_focus",
                focus_compatibility,
            ))
            stack.enter_context(patch.object(launcher, "_acquire_single_instance_mutex", return_value="mutex"))
            release_mutex = stack.enter_context(patch.object(launcher, "_release_single_instance_mutex"))
            error_dialog = stack.enter_context(patch.object(launcher, "_show_startup_error"))
            health = stack.enter_context(patch.object(launcher, "_wait_for_health"))
            if health_error is not None:
                health.side_effect = health_error
            else:
                health.side_effect = lambda _url, server: self.assertTrue(server.started)
            socket_module = SimpleNamespace(
                AF_INET=2,
                SOCK_STREAM=1,
                SOL_SOCKET=1,
                SO_REUSEADDR=2,
                socket=Mock(return_value=listener),
            )
            stack.enter_context(patch.object(launcher, "socket", socket_module))
            stack.enter_context(patch.object(launcher.threading, "Thread", _Thread))
            stack.enter_context(patch.object(launcher.uvicorn, "Config", side_effect=make_config))
            stack.enter_context(patch.object(launcher.uvicorn, "Server", FakeServer))

            if health_error is None:
                launcher.run()
            else:
                with self.assertRaisesRegex(RuntimeError, "healthcheck stub failure"):
                    launcher.run()
            release_mutex.assert_called_once_with("mutex")

        return listener, app, servers, config_calls, _Thread.instances, webview_module, error_dialog, str(webview_storage)

    def test_launcher_uses_loopback_healthchecks_before_window_and_cleans_up_after_close(self):
        listener, app, servers, config_calls, threads, webview, error_dialog, webview_storage = self._run_with_stubs()

        self.assertEqual(listener.bound, ("127.0.0.1", 0))
        self.assertTrue(listener.closed)
        self.assertEqual(app.state.desktop_allowed_host, "127.0.0.1:48123")
        self.assertEqual(app.state.desktop_allowed_origin, "http://127.0.0.1:48123")
        self.assertEqual(config_calls[0][1]["host"], "127.0.0.1")
        self.assertEqual(config_calls[0][1]["port"], 48123)
        self.assertTrue(servers[0].should_exit)
        self.assertTrue(threads[0].started)
        self.assertTrue(threads[0].joined)
        self.assertEqual(threads[0].kwargs["name"], "gim-local-api")
        webview.create_window.assert_called_once()
        webview.start.assert_called_once_with(gui="edgechromium", storage_path=str(webview_storage))
        error_dialog.assert_not_called()

    def test_pywebview_compatibility_skips_only_early_focus_and_is_idempotent(self):
        class FakeBrowserForm:
            def __init__(self):
                self.shown = SimpleNamespace(set=Mock())
                self.browser = SimpleNamespace(webview=SimpleNamespace(Focus=Mock()))

            def on_shown(self, *_args):
                self.shown.set()
                self.browser.webview.Focus()

        form_type = FakeBrowserForm
        winforms = SimpleNamespace(
            BrowserView=SimpleNamespace(BrowserForm=form_type),
            is_cef=False,
        )
        platforms = ModuleType("webview.platforms")
        platforms.winforms = winforms
        webview_module = ModuleType("webview")

        with patch.object(launcher.os, "name", "nt"), patch.dict(
            sys.modules,
            {"webview.platforms": platforms},
        ):
            launcher._skip_pywebview_early_webview_focus(webview_module)
            launcher._skip_pywebview_early_webview_focus(webview_module)

        form = form_type()
        form.on_shown()

        form.shown.set.assert_called_once_with()
        form.browser.webview.Focus.assert_not_called()
        self.assertTrue(form_type._gim_skip_early_webview_focus)

    def test_launcher_stops_server_and_closes_listener_when_healthcheck_fails(self):
        listener, _app, servers, _config_calls, threads, webview, error_dialog, _webview_storage = self._run_with_stubs(
            RuntimeError("healthcheck stub failure")
        )

        self.assertTrue(listener.closed)
        self.assertTrue(servers[0].should_exit)
        self.assertTrue(threads[0].started)
        self.assertTrue(threads[0].joined)
        webview.create_window.assert_not_called()
        error_dialog.assert_called_once()

    def test_mutex_acquisition_and_release_wrap_win32_handle(self):
        kernel32 = SimpleNamespace(
            CreateMutexW=Mock(return_value=123),
            CloseHandle=Mock(return_value=1),
            ReleaseMutex=Mock(return_value=1),
            SetLastError=Mock(),
            GetLastError=Mock(return_value=0),
        )
        with patch.object(launcher.os, "name", "nt"), \
             patch.object(launcher.ctypes, "WinDLL", return_value=kernel32, create=True):
            mutex = launcher._acquire_single_instance_mutex("C:/temporary/profile")
            self.assertEqual(mutex, (123, kernel32))
            kernel32.CreateMutexW.assert_called_once()
            kernel32.SetLastError.assert_called_once_with(0)
            self.assertTrue(kernel32.CreateMutexW.call_args.args[1])
            self.assertTrue(kernel32.CreateMutexW.call_args.args[2].startswith("Local\\GuildIdleManager-"))
            launcher._release_single_instance_mutex(mutex)

        kernel32.ReleaseMutex.assert_called_once_with(123)
        kernel32.CloseHandle.assert_called_once_with(123)

    def test_mutex_duplicate_closes_new_handle_and_reports_existing_instance(self):
        kernel32 = SimpleNamespace(
            CreateMutexW=Mock(return_value=456),
            CloseHandle=Mock(return_value=1),
            ReleaseMutex=Mock(return_value=1),
            SetLastError=Mock(),
            GetLastError=Mock(return_value=183),
        )
        with patch.object(launcher.os, "name", "nt"), \
             patch.object(launcher.ctypes, "WinDLL", return_value=kernel32, create=True):
            with self.assertRaisesRegex(launcher.DesktopAlreadyRunningError, "já está aberto"):
                launcher._acquire_single_instance_mutex("C:/temporary/profile")

        kernel32.SetLastError.assert_called_once_with(0)
        kernel32.CloseHandle.assert_called_once_with(456)
        kernel32.ReleaseMutex.assert_not_called()

    def test_mutex_ignores_stale_last_error_when_creation_succeeds(self):
        kernel32 = SimpleNamespace(
            last_error=183,
            CreateMutexW=Mock(return_value=789),
            CloseHandle=Mock(return_value=1),
            ReleaseMutex=Mock(return_value=1),
            SetLastError=Mock(),
            GetLastError=Mock(),
        )
        kernel32.SetLastError.side_effect = lambda value: setattr(kernel32, "last_error", value)
        kernel32.GetLastError.side_effect = lambda: kernel32.last_error
        with patch.object(launcher.os, "name", "nt"), \
             patch.object(launcher.ctypes, "WinDLL", return_value=kernel32, create=True):
            mutex = launcher._acquire_single_instance_mutex("C:/temporary/profile")
            self.assertEqual(mutex, (789, kernel32))
            launcher._release_single_instance_mutex(mutex)

        self.assertEqual(kernel32.last_error, 0)

    def test_launcher_returns_cleanly_when_profile_mutex_already_exists(self):
        message_box = Mock()
        user32 = SimpleNamespace(MessageBoxW=message_box)
        with ExitStack() as stack:
            stack.enter_context(patch.object(launcher.os, "name", "nt"))
            stack.enter_context(patch.object(launcher, "_configure_logging"))
            stack.enter_context(patch.object(
                launcher,
                "_acquire_single_instance_mutex",
                side_effect=launcher.DesktopAlreadyRunningError("já está aberto"),
            ))
            socket_factory = stack.enter_context(patch.object(launcher, "socket"))
            stack.enter_context(patch.object(launcher.ctypes, "windll", SimpleNamespace(user32=user32), create=True))

            launcher.run()

        socket_factory.socket.assert_not_called()
        message_box.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "Named Windows mutex is only available on Windows.")
    def test_named_mutex_rejects_second_launcher_for_same_data_profile(self):
        with tempfile.TemporaryDirectory(prefix="gim-mutex-profile-") as profile_dir:
            first = launcher._acquire_single_instance_mutex(profile_dir)
            try:
                with self.assertRaisesRegex(
                    launcher.DesktopAlreadyRunningError,
                    "já está aberto",
                ):
                    launcher._acquire_single_instance_mutex(profile_dir)
            finally:
                launcher._release_single_instance_mutex(first)

            second_after_release = launcher._acquire_single_instance_mutex(profile_dir)
            launcher._release_single_instance_mutex(second_after_release)


if __name__ == "__main__":
    unittest.main()
