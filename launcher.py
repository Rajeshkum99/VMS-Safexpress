"""Desktop launcher for VENDOR MANAGEMENT SYSTEM (VMS)."""

from __future__ import annotations

import socket
import threading
import time
import webbrowser

import uvicorn

from app import app


def _find_port(preferred: int = 8000) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def main() -> None:
    port = _find_port(8000)
    url = f"http://127.0.0.1:{port}"
    print(f"Starting VENDOR MANAGEMENT SYSTEM (VMS) at {url} ...")
    print("Close this window to stop the server.")

    def _open_browser() -> None:
        time.sleep(1.3)
        webbrowser.open(url)

    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
