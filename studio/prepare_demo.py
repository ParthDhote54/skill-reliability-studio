"""Obtain and verify the server-side vocabulary during the public demo build."""

from hashlib import sha256
from pathlib import Path
from subprocess import check_output

SOURCE = "https://www.insiderone.in/work-samples/ai-ml/skill-list.csv"
DIGEST = "9f78f1822dce52cbe2492b54c70006fad7a77334e1b074411f4e28db982fcec2"


def main() -> None:
    vocabulary = check_output(
        ["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "20", SOURCE],
        timeout=25,
    )
    if sha256(vocabulary).hexdigest() != DIGEST:
        raise SystemExit("The approved vocabulary differs from the verified build input.")

    target = Path(__file__).resolve().parents[1] / "data/skill-list.csv"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(vocabulary)
    print("Verified the server-side vocabulary.")


if __name__ == "__main__":
    main()
