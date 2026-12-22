"""Run a bundled automation task from source with the portable Windows Python runtime."""
from pathlib import Path
import runpy
import sys


root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
runpy.run_path(str(root / "scripts" / "helper_entry.py"), run_name="__main__")
