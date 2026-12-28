"""WSGI entry point for the cPanel Python application."""

import sys
from pathlib import Path

# Passenger can load this file by path from a different working directory.
backend_dir = str(Path(__file__).resolve().parent)
if sys.path[:1] != [backend_dir]:
    sys.path.insert(0, backend_dir)

from wsgi import application
