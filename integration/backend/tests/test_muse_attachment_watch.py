import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts import muse_attachment as watch
from tests.test_muse_direct import REVIEW
from tests.test_muse_public_export import PUBLIC_SHA

REV = "a" * 40


def test_only_exact_public_input_and_single_dispatch(tmp_path: Path) -> None:
    assert watch.PUBLIC_SHA == PUBLIC_SHA
    src, state = tmp_path / watch.NAME, tmp_path / "state"
    public = json.dumps(REVIEW, sort_keys=True, separators=(",", ":"))
    url = f"https://github.com/{watch.REPO}/actions/runs/123"
    with patch.object(watch, "gh", side_effect=[REV, url]) as gh:
        for bad in (public + "\n", public[:-1], "x" * 5000, public.replace("Munich", "Berlin")):
            src.write_bytes(bad.encode())
            with pytest.raises(ValueError):
                watch.submit(src, state, REV)
        gh.assert_not_called()
        src.write_bytes(public.encode())
        assert watch.submit(src, state, REV) == url
        assert watch.submit(src, state, REV).startswith("already claimed")
        assert gh.call_count == 2
        assert json.loads(gh.call_args.kwargs["data"]) == {
            "attachment": "true", "public_export": public,
        }


def test_never_retry_unknown_or_drift(tmp_path: Path) -> None:
    src = tmp_path / watch.NAME
    src.write_bytes(json.dumps(REVIEW, sort_keys=True, separators=(",", ":")).encode())
    with patch.object(watch, "gh", side_effect=["b" * 40, REV, subprocess.TimeoutExpired("gh", 1)]) as gh:
        with pytest.raises(ValueError):
            watch.submit(src, tmp_path, REV)
        with pytest.raises(subprocess.TimeoutExpired):
            watch.submit(src, tmp_path, REV)
        assert watch.submit(src, tmp_path, REV).startswith("already claimed")
        assert gh.call_count == 3
