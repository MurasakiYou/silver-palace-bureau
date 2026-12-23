"""Entry point for helper.exe (PyInstaller): `helper.exe <coffee|combat|gambit|hilbert|atlas> [arguments]`."""
import sys

from automation.tasks import coffee, combat, gambit, hilbert, cn_atlas

TASKS = {"atlas": cn_atlas.main, "coffee": coffee.main, "combat": combat.main, "gambit": gambit.main, "hilbert": hilbert.main}

if __name__ == "__main__":
    name = sys.argv.pop(1) if len(sys.argv) > 1 else ""
    if name not in TASKS:
        sys.exit(f"usage: helper.exe <{'|'.join(TASKS)}> [arguments]")
    TASKS[name]()
