from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()

    repo = args.repo.resolve()
    data_root = args.data_root.resolve()
    local = repo / "local"
    local.mkdir(parents=True, exist_ok=True)

    paths = {}
    for name in ["datasets", "artifacts", "archives", "scratch"]:
        target = data_root / name
        target.mkdir(parents=True, exist_ok=True)
        paths[name] = str(target)
    (local / "paths.json").write_text(json.dumps(paths, indent=2), encoding="utf-8")
    print(json.dumps(paths, indent=2))


if __name__ == "__main__":
    main()
