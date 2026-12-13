"""Stop console programs (git, tasklist, python) flashing a window when the packaged app runs without a console."""
import os

NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}  # CREATE_NO_WINDOW
