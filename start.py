"""Start the Wusul prototype: python start.py (WUSUL_NO_BROWSER=1 skips opening the pages)."""
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
HOST, PORT = "127.0.0.1", 8000
URL = f"http://{HOST}:{PORT}"
PAGES = ("worker", "clinic", "employer", "admin")
NEEDED = "import fastapi, uvicorn, multipart, dotenv, anthropic, httpx"


def prepare():
    if not PYTHON.exists():
        print("Creating .venv ...")
        venv.create(ROOT / ".venv", with_pip=True)
    if subprocess.run([str(PYTHON), "-c", NEEDED], capture_output=True).returncode:
        print("Installing packages (first time only) ...")
        subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")], check=True)
    if not (ROOT / ".env").exists():
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        text = text.replace("ADMIN_PASSWORD=\n", f"ADMIN_PASSWORD={secrets.token_urlsafe(12)}\n")
        (ROOT / ".env").write_text(text, encoding="utf-8")
        print("Created .env. Your admin password is in it. Add your keys there for live AI.")
    fill_in()


def fill_in():
    """An .env copied from an older version may miss newer settings. Add those lines and leave everything else alone."""
    path = ROOT / ".env"
    text = path.read_text(encoding="utf-8-sig")
    have = {line.split("=")[0].strip() for line in text.splitlines() if "=" in line and not line.lstrip().startswith("#")}
    new = {"PRACTICE": "1", "ADMIN_PASSWORD": secrets.token_urlsafe(12)}
    missing = [name for name in new if name not in have]
    if missing:
        path.write_text(text.rstrip("\n") + "\n" + "".join(f"{name}={new[name]}\n" for name in missing), encoding="utf-8")
        print(f"Your .env came from an older version, so I added: {', '.join(missing)}.")


def port_busy():
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex((HOST, PORT)) == 0


def wait_for(server):
    for _ in range(120):
        if server.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"{URL}/config", timeout=1) as response:
                return json.load(response)
        except OSError:
            time.sleep(0.5)
    sys.exit("The server did not start. See the messages above.")


def main():
    if port_busy():
        sys.exit(f"Port {PORT} is already in use. Is Wusul already running? Close it, then try again.")
    prepare()
    server = subprocess.Popen([str(PYTHON), "-m", "uvicorn", "app:app", "--host", HOST, "--port", str(PORT),
                               "--no-access-log"], cwd=ROOT)
    try:
        config = wait_for(server)
        print(f"\nWusul is running ({'scripted replies, no AI key' if config['ai'] == 'demo' else 'live AI'}).")
        for page in PAGES:
            print(f"  {URL}/{page}")
        if os.environ.get("WUSUL_NO_BROWSER") != "1":
            webbrowser.open(URL)
        subprocess.run([str(PYTHON), str(ROOT / "check.py")], cwd=ROOT)
        print("Press Ctrl+C to stop.", flush=True)
        while server.poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping ...")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
