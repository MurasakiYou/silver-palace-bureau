"""Entry point for helper.exe (PyInstaller): `helper.exe <coffee|combat|hilbert|lockbox> [arguments]`."""
import sys

from automation.tasks import coffee, combat, hilbert, lockbox

TASKS = {"coffee": coffee.main, "combat": combat.main, "hilbert": hilbert.main, "lockbox": lockbox.run}

if __name__ == "__main__":
    name = sys.argv.pop(1) if len(sys.argv) > 1 else ""
    if name not in TASKS:
        sys.exit(f"usage: helper.exe <{'|'.join(TASKS)}> [arguments]")
    TASKS[name]()
