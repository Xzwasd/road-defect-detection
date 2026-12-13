"""Start a loopback-only server and open the browser once it responds."""
from http.client import HTTPConnection, HTTPException
import os
import socket
import subprocess
import sys
import time
import webbrowser

from shared.contracts import ROOT

HOST = "127.0.0.1"


def choose_port():
    with socket.socket() as sock:
        try:
            sock.bind((HOST, 8501))
        except OSError:
            sock.bind((HOST, 0))
        return sock.getsockname()[1]


def ready(port):
    connection = HTTPConnection(HOST, port, timeout=1)
    try:
        connection.request("GET", "/_stcore/health")
        response = connection.getresponse()
        return response.status == 200 and response.read().strip() == b"ok"
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


def main():
    port = choose_port()
    url = f"http://{HOST}:{port}"
    print(f"RoadVision · {url}\nДля остановки нажмите Ctrl+C.", flush=True)
    command = [sys.executable, "-m", "streamlit", "run", "app/streamlit_app.py",
               "--server.headless=true", f"--server.address={HOST}", f"--server.port={port}",
               "--browser.gatherUsageStats=false"]
    process = subprocess.Popen(command, cwd=ROOT)
    try:
        for _ in range(120):
            if process.poll() is not None:
                return process.returncode or 1
            if ready(port):
                if os.environ.get("ROADVISION_NO_BROWSER") != "1":
                    webbrowser.open(url)
                return process.wait()
            time.sleep(.25)
        print("Сервер не ответил вовремя. Повторите запуск.")
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    sys.exit(main())
