"""Watch one exact native Muse download and submit its public facts once.

Runs on a trusted workstation with the existing GitHub CLI login. Does not
access Muse or its credentials. Supply a private, persistent state directory.
Without --submit this only validates the local export, with no network access.
"""

import argparse
import hashlib
import hmac
import json
import re
import subprocess
import time
from pathlib import Path

PUBLIC_SHA = "f3302300880af5773d0b1c58a0f5656a499a1350e4b093dd384fef4a008b66d2"
NAME = "paddock-munich-public.json"
REPO = "lucaschang2021/Paddock"
BRANCH = "codex/muse-staging"


def read_export(download: Path) -> str:
    if download.name != NAME or download.is_symlink() or not download.is_file():
        raise ValueError("expected the named native attachment")
    with download.open("rb") as stream:
        blob = stream.read(366)
    if len(blob) != 365 or not hmac.compare_digest(hashlib.sha256(blob).hexdigest(), PUBLIC_SHA):
        raise ValueError("attachment not approved")
    return blob.decode("utf-8")


def gh(*args: str, data: bytes = b"") -> str:
    result = subprocess.run(
        ["gh", *args], input=data, capture_output=True, timeout=45, check=True
    )
    return result.stdout.decode().strip()


def submit(download: Path, state: Path, revision: str) -> str:
    public = read_export(download)
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("expected a reviewed revision")
    state.mkdir(parents=True, exist_ok=True)
    claim = state / (PUBLIC_SHA + ".claim")
    if claim.exists():
        return "already claimed, verify the existing run"
    if gh("api", f"repos/{REPO}/git/ref/heads/{BRANCH}", "--jq", ".object.sha") != revision:
        raise ValueError("staging revision changed")
    # Never re-dispatch automatically when the server might have accepted a
    # request but the response was lost. A new process must respect the claim.
    payload = json.dumps({"attachment": "true", "public_export": public}).encode()
    try:
        with claim.open("x", encoding="ascii") as handle:
            handle.write(f"{revision} {time.time_ns() // 1_000_000}\n")
    except FileExistsError:
        return "already claimed, verify the existing run"
    url = gh("workflow", "run", "ios-simulator.yml", "--repo", REPO,
             "--ref", BRANCH, "--json", data=payload)
    if not re.fullmatch(rf"https://github\.com/{REPO}/actions/runs/[0-9]+", url):
        raise RuntimeError("dispatch status unknown, reconcile before retrying")
    with claim.open("a", encoding="ascii") as handle:
        handle.write(url + "\n")
    return url


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("download", type=Path)
    parser.add_argument("--wait", type=int, default=0)
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--state", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if not 0 <= args.wait <= 900 or args.download.name != NAME:
        parser.error("expected named attachment and a wait of at most 900 seconds")
    if args.submit and not (args.state and args.revision):
        parser.error("submission requires state and revision")
    deadline = time.monotonic() + args.wait
    while not args.download.is_file() and time.monotonic() < deadline:
        time.sleep(0.25)
    try:
        read_export(args.download)
        print("ATTACHMENT_SEEN_MS", time.time_ns() // 1_000_000, flush=True)
        if args.submit:
            print(submit(args.download, args.state, args.revision))
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        parser.exit(1, "No confirmed dispatch. Check the file, pinned ref and claim before retry.\n")


if __name__ == "__main__":
    main()
