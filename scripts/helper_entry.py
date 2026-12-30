"""Entry point for helper.exe (PyInstaller): `helper.exe <command> [arguments]`."""
from functools import partial
import sys

from automation.tasks import coffee, combat, gambit, hilbert, routine

TASKS = {"coffee": coffee.main, "combat": combat.main, "gambit": gambit.main, "hilbert": hilbert.main}

TASKS.update({name: partial(routine.main, name) for name in routine.MODES})

if __name__ == "__main__":
    name = sys.argv.pop(1) if len(sys.argv) > 1 else ""
    if name in ("-h", "--help"):
        print("Commands:", ", ".join(TASKS))
        sys.exit(0)
    if name not in TASKS:
        sys.exit(f"usage: helper.exe <{'|'.join(TASKS)}> [arguments]")
    TASKS[name]()
