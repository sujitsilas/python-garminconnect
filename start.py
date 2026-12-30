"""Start the local dashboard or register it at desktop login."""

import argparse
import http.client
import os
import platform
import plistlib
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

APP = Path(__file__).resolve().parent / "dashboard"
HOME = Path.home()
STATE = HOME / ".garmin-dashboard"
ADDRESS = "127.0.0.1"
PORT = 8501
SERVER = "com.garmin.dashboard.server"
REFRESH = "com.garmin.dashboard.refresh"


def command() -> list[str]:
    return [
        sys.executable,
        "-I",
        "-m",
        "streamlit",
        "run",
        str(APP / "app.py"),
        f"--server.address={ADDRESS}",
        f"--server.port={PORT}",
        "--server.headless=true",
    ]


def ready() -> bool:
    """Don't open another service's page as a sign-in screen."""
    conn = http.client.HTTPConnection(ADDRESS, PORT, timeout=1)
    try:
        conn.request("GET", "/app/static/dashboard.txt")
        response = conn.getresponse()
        if response.status != 200 or response.read(128).strip() != SERVER.encode():
            raise SystemExit(f"Port {PORT} is being used by another app. Close it and try again.")
        return True
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def mac_job(label, args, schedule):
    dest = HOME / "Library" / "LaunchAgents" / f"{label}.plist"
    dest.parent.mkdir(parents=True, exist_ok=True)
    log = str(STATE / f"{label}.log")
    job = {
        "Label": label,
        "ProgramArguments": args,
        "WorkingDirectory": str(APP),
        "Umask": 0o077,
        "StandardOutPath": log,
        "StandardErrorPath": log,
        "ProcessType": "Background",
        **schedule,
    }
    dest.write_bytes(plistlib.dumps(job))
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{label}"

    def loaded():
        return subprocess.run(["/bin/launchctl", "print", target], capture_output=True).returncode == 0

    if loaded():
        subprocess.run(["/bin/launchctl", "bootout", target], check=True)
        for _ in range(40):
            if not loaded():
                break
            time.sleep(0.25)
    subprocess.run(["/bin/launchctl", "bootstrap", domain, str(dest)], check=True)


def login_command():
    exe = Path(sys.executable)
    if platform.system() == "Windows":
        exe = exe.with_name("pythonw.exe")
    return [str(exe), "-I", str(Path(__file__).resolve()), "--serve"]


def install():
    """Register a background server for only the current operating-system user."""
    system = platform.system()
    if system == "Darwin":
        mac_job(
            SERVER,
            command(),
            {
                "RunAtLoad": True,
                "KeepAlive": {"SuccessfulExit": False},
                "ThrottleInterval": 20,
            },
        )
    elif system == "Windows":
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
            cmd = subprocess.list2cmdline(login_command())
            winreg.SetValueEx(key, "GarminDashboard", 0, winreg.REG_SZ, cmd)
    elif system == "Linux":
        directory = Path(os.getenv("XDG_CONFIG_HOME") or HOME / ".config") / "autostart"
        directory.mkdir(parents=True, exist_ok=True)

        # Desktop Entry Exec uses its own escaping rules, not the shell's.
        def quote(word):
            for char in ("\\", '"', "$", "`"):
                word = word.replace(char, "\\" + char)
            return '"' + word.replace("%", "%%").replace("\\", "\\\\") + '"'

        args = " ".join(quote(w) for w in login_command())
        (directory / "garmin-dashboard.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName=Garmin Dashboard\nExec={args}\nTerminal=false\n"
        )
    else:
        raise SystemExit("Start at login is available for macOS, Windows and desktop Linux.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Also start the dashboard at desktop login")
    parser.add_argument("--daily-sync", action="store_true", help="Enable the optional 6 am Mac refresh")
    parser.add_argument("--no-open", action="store_true", help="Do not open a browser")
    parser.add_argument(
        "--serve", action="store_true", help="Run in the foreground without opening a browser"
    )
    args = parser.parse_args()
    os.umask(0o077)
    STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
    if args.serve:
        if not ready():
            os.chdir(APP)
            subprocess.run(command(), check=True)
        return
    system = platform.system()
    running = ready()
    if args.daily_sync:
        if system != "Darwin":
            parser.error("--daily-sync is available on macOS")
        mac_job(
            REFRESH,
            [sys.executable, "-I", "-m", "dashboard.fetch_data"],
            {"StartCalendarInterval": {"Hour": 6, "Minute": 0}},
        )
    if args.install:
        install()
        print("Registered Garmin Dashboard for desktop login.")
    if not running and not (args.install and system == "Darwin"):
        options = (
            {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
            if system == "Windows"
            else {"start_new_session": True}
        )
        with (STATE / f"{SERVER}.log").open("ab") as log:
            subprocess.Popen(
                command(), cwd=APP, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **options
            )
    for _ in range(60):
        if ready():
            url = f"http://{ADDRESS}:{PORT}/"
            print(f"Bookmark {url} with Command+D on macOS or Ctrl+D on Windows and Linux.")
            if not args.no_open:
                webbrowser.open(url)
            return
        time.sleep(0.5)
    raise SystemExit(f"Dashboard startup failed. Check {STATE / (SERVER + '.log')}")


if __name__ == "__main__":
    main()
