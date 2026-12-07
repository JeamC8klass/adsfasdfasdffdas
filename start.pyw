"""Open the local cabinet from Explorer without leaving a console window."""
import ctypes
import os
import sys
from pathlib import Path

from server import main


if __name__ == "__main__":
    data = Path(__file__).resolve().parent / "data"
    try:
        data.mkdir(exist_ok=True)
        with (data / "server.log").open("a", encoding="utf-8", buffering=1) as log:
            sys.stdout = sys.stderr = log
            sys.argv.append("--open-browser")
            main()
    except Exception as error:
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(0, str(error), "Локальный кабинет GetCourse", 16)
        else:
            raise
