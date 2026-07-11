#!/usr/bin/env python3
"""Package the extension files into JustTheComments.oxt."""

import os
import zipfile

FILES = [
    ("description.xml", "description.xml"),
    ("manifest.xml", "META-INF/manifest.xml"),
    ("pkg-desc/pkg-description.txt", "pkg-desc/pkg-description.txt"),
    ("Addons.xcu", "Addons.xcu"),
    ("python/ExtractComments.py", "python/ExtractComments.py"),
]
OUTPUT = "JustTheComments.oxt"


def main():
    if os.path.exists(OUTPUT):
        os.remove(OUTPUT)
    with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for src_path, dest_path in FILES:
            if not os.path.exists(src_path):
                raise FileNotFoundError(f"Missing required file: {src_path}")
            zf.write(src_path, dest_path)
    print(f"Created {OUTPUT}")
    with zipfile.ZipFile(OUTPUT, "r") as zf:
        for name in zf.namelist():
            print(f"  {name}")


if __name__ == "__main__":
    main()
