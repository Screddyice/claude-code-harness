#!/usr/bin/env python3
"""Write a file's text into another file between two marker lines, keeping everything else.

    managed-block.py TARGET NAME SOURCE

The block sits between `<!-- NAME:managed:start -->` and `<!-- NAME:managed:end -->`. A target
without the markers gets the block appended; a target with them gets only the block replaced, so
running it again changes nothing. A target with a start marker and no end marker is left alone
and the command fails, rather than guess where the block ends.
"""

import sys
from pathlib import Path


def upsert(target: Path, name: str, body: str) -> bool:
    start = f"<!-- {name}:managed:start -->"
    end = f"<!-- {name}:managed:end -->"
    block = f"{start}\n{body.rstrip(chr(10))}\n{end}\n"
    old = target.read_text() if target.exists() else ""
    if start in old:
        head, _, rest = old.partition(start)
        if end not in rest:
            raise SystemExit(f"managed-block: {target} has {start} but no {end}; fix it by hand")
        _, _, tail = rest.partition(end)
        new = head + block + tail.lstrip("\n")
    elif old.strip():
        new = old.rstrip("\n") + "\n\n" + block
    else:
        new = block
    if new == old:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new)
    return True


def main(argv):
    if len(argv) != 4:
        raise SystemExit("usage: managed-block.py TARGET NAME SOURCE")
    target, name, source = Path(argv[1]), argv[2], Path(argv[3])
    changed = upsert(target, name, source.read_text())
    print(f"managed-block: {target} {'updated' if changed else 'already current'}")


if __name__ == "__main__":
    main(sys.argv)
