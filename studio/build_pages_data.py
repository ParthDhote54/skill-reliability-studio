"""Package the public, recorded views alongside the Pages frontend."""

import argparse
import json
from pathlib import Path

from . import server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="Directory of the built Pages frontend")
    dist = parser.parse_args().dist
    if not server.PUBLIC:
        parser.error("Set STUDIO_PUBLIC=1 before exporting recorded public data.")
    if not (dist / "index.html").is_file():
        parser.error("Build the frontend before exporting recorded public data.")

    output = dist / "api"
    output.mkdir(exist_ok=True)
    recorded = {
        "summary": server.summary(),
        "errors": server.errors(),
        "taxonomy": server.taxonomy_index(),
        "documents": server.documents(),
    }
    for name, data in recorded.items():
        (output / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
