"""Explicitly stage one stock query for project review."""

import argparse
import asyncio

from dotenv import load_dotenv

from infrastructure.storage import project_root
from services.media.stock import API, ROOT, digest, discover


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=API)
    parser.add_argument("project")
    parser.add_argument("query")
    args = parser.parse_args()
    import re

    if not re.fullmatch("AVG-[A-F0-9]{8}", args.project):
        parser.error("Expected AVG-XXXXXXXX")
    load_dotenv(ROOT / ".env")
    projects = project_root()
    assets = projects / args.project / "visuals/assets"
    if not assets.parents[1].is_dir() or not assets.resolve().is_relative_to(
        projects.resolve() / args.project
    ):
        parser.error("Unknown project")
    status = asyncio.run(discover(assets, args.provider, args.query))
    print(args.provider, status)
    if status in ("existing", "pending"):
        print(assets / "stock" / digest(args.provider, " ".join(args.query.split())))
    else:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
