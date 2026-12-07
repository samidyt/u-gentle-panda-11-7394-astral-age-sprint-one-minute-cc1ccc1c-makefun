"""Astral Age — make.fun entrypoint (program/v1).

Copies the pre-rendered judging sheet (keyframes.jpg, 8 stills of the
60-second vertical pilot video) to the harness output path and prints it.
Standard library only.
"""

import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(os.path.join(HERE, "keyframes.jpg"), out)
    print(out)


if __name__ == "__main__":
    main()
