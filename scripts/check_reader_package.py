"""Read-only checks for the unsigned, one-device reader test. Never signs or installs."""

from __future__ import annotations

import hashlib
import plistlib
import re
import stat
import struct
import sys
import zipfile
from pathlib import Path

ROOT = "Payload/Paddock.app/"
HOST = "55b5d9a8d45851d555f38f552a8936b93b7d5c43435290f694e63d317570804c"
IDENTIFIER = "app.paddock.ios.radar1227"
NAME = "围场实测"


def require(value: object, message: str) -> None:
    if not value:
        raise ValueError(message)


def inspect_ipa(path: Path) -> None:
    require(0 < path.stat().st_size < 140 * 1024**2, "Unexpected archive size")
    with zipfile.ZipFile(path) as archive:
        items = archive.infolist()
        require(
            len(items) < 5000 and sum(i.file_size for i in items) < 400 * 1024**2,
            "Oversize",
        )
        names: set[str] = set()
        for item in items:
            name = item.filename
            require(name == "Payload/" or name.startswith(ROOT), "Unexpected payload")
            require(
                not stat.S_ISLNK(item.external_attr >> 16),
                "No symlinks in this payload",
            )
            require(
                "\\" not in name
                and not {"", "..", "."}.intersection(name.rstrip("/").split("/")),
                "Unexpected path",
            )
            require(
                not re.search(
                    r"\.xctest/|\.appex/|_CodeSignature/|/\.(env|git)|\.(pem|p8|p12|key|dpapi|mobileprovision|entitlements)$",
                    name,
                    re.IGNORECASE,
                ),
                "Unexpected test, signing or local material",
            )
            require(name.casefold() not in names, "Ambiguous archive entry")
            names.add(name.casefold())
        require(archive.testzip() is None, "Bad ZIP checksums")
        info = plistlib.loads(archive.read(ROOT + "Info.plist"))
        for key, expected in (
            ("CFBundleIdentifier", IDENTIFIER),
            ("CFBundleDisplayName", NAME),
            ("CFBundleExecutable", "Paddock"),
            ("CFBundlePackageType", "APPL"),
            ("CFBundleSupportedPlatforms", ["iPhoneOS"]),
            ("MinimumOSVersion", "26.0"),
            ("UIDeviceFamily", [1]),
        ):
            require(info.get(key) == expected, "Unexpected " + key)
        require(
            info.get("CFBundleURLTypes") == [{
                "CFBundleTypeRole": "Viewer",
                "CFBundleURLName": "com.paddock.radar.pilot.event",
                "CFBundleURLSchemes": ["paddock-radar-v1"],
            }],
            "Expected only the Paddock event viewer scheme",
        )
        url = info.get("PaddockAPIBaseURL", "")
        require(
            url.startswith("https://")
            and hashlib.sha256(url[8:].encode()).hexdigest() == HOST,
            "The reader is not pointed at the approved pilot",
        )
        require(
            not info.get("PaddockPushTrialOrigin")
            and set(info.get("UIBackgroundModes", [])) <= {"fetch"},
            "No remote push registration in this build",
        )
        binary = archive.read(ROOT + "Paddock")
        require(
            struct.unpack_from("<II", binary) == (0xFEEDFACF, 0x0100000C),
            "Expected arm64",
        )
        require(
            archive.getinfo(ROOT + "Paddock").external_attr >> 16 & stat.S_IXUSR,
            "Executable permission lost",
        )
        for asset in ["Assets.car", "WorldCities.sqlite", "default.metallib", *info.get("UIAppFonts", [])]:
            require(archive.getinfo(ROOT + asset).file_size > 0, "Missing app resource")
        require(len(info.get("UIAppFonts", [])) == 4, "Missing typography resources")
        print(
            "iPhoneOS arm64, iOS 26, isolated ID and host, no identity or provisioning profile"
        )
        print("READER_SHA256=" + hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    inspect_ipa(Path(sys.argv[1]))
