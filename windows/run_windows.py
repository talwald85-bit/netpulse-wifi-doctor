"""
Windows & Cross-Platform Desktop Launcher for NetPulse Wi-Fi Doctor v2.0.
Starts the local 127.0.0.1 server and opens a clean frameless desktop app window
using Microsoft Edge or Google Chrome (--app mode), falling back to default browser.
"""

import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from netpulse_core.server import AppHandler, ThreadingHTTPServer, add_log


def find_app_browser():
    candidates = [
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def main():
    ui_dir = os.path.join(BASE_DIR, "ui")
    AppHandler.ui_dir = ui_dir
    server = ThreadingHTTPServer(("127.0.0.1", 0), AppHandler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"
    add_log("האפליקציה הופעלה ב-Windows (מאזין מקומית בלבד על 127.0.0.1).")

    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()

    # Wait briefly for server socket
    for _ in range(20):
        try:
            urllib.request.urlopen(f"{url}/api/state", timeout=1)
            break
        except Exception:
            time.sleep(0.1)

    browser = find_app_browser()
    if browser:
        profile_dir = os.path.join(os.environ.get("TEMP", BASE_DIR), "NetPulseAppProfile")
        proc = subprocess.Popen([
            browser,
            f"--app={url}",
            "--window-size=1240,820",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--disable-extensions",
        ])
        try:
            proc.wait()
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
    else:
        webbrowser.open(url)
        print(f"NetPulse running at {url} — Press Ctrl+C to quit.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            server.shutdown()


if __name__ == "__main__":
    main()
