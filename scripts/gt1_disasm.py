"""Disassemble a GoatTracker V1.x reference playroutine with its labels.

python scripts/gt1_disasm.py 1.53 > player153.txt
"""

import argparse

import dejennings

from pygoattracker.gt1 import PLAYER_ORG, reference


def listing(name: str) -> str:
    """The dejennings listing of reference ``name`` at ``PLAYER_ORG``, its labels named."""
    ref = reference(name)
    image = dejennings.load_bytes(ref.code, base=PLAYER_ORG)
    names = {PLAYER_ORG + v: f"{k}" for k, v in ref.labels.items()}
    return dejennings.text(
        dejennings.linear(image, PLAYER_ORG, PLAYER_ORG + ref.code_end, names=names)
    )


def main() -> None:
    """Print the listing of each named reference."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="+")
    for name in parser.parse_args().names:
        print(listing(name), end="")


if __name__ == "__main__":
    main()
