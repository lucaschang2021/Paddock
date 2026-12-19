"""Verify Paddock sources are in the app target, independently of SwiftPM."""

from pathlib import Path
import re


def verify(project: Path) -> None:
    root = project.parent.parent
    raw = project.read_text(encoding="utf-8")
    objects: dict[str, str] = {}
    for match in re.finditer(r"^\t\t([0-9A-F]{24}) = \{(.+?)(?:\};\s*$|\n\t\t\};\s*$)", raw, re.M | re.S):
        key, body = match.groups()
        if key in objects:
            raise ValueError(f"Repeated Xcode object {key}")
        objects[key] = body
    phases = [body for body in objects.values() if "isa = PBXSourcesBuildPhase;" in body]
    if len(phases) != 2:
        raise ValueError("Expected app and test source phases")
    app = max(phases, key=len)
    files = []
    for source in re.findall(r"\b[A-F0-9]{24}\b", app):
        ref = re.search(r"fileRef = ([0-9A-F]{24});", objects[source])
        if not ref:
            raise ValueError(f"Not a build file: {source}")
        path = re.search(r"path = ([^;]+);", objects[ref[1]])
        if not path:
            raise ValueError(f"Missing app source {source}")
        files.append(path[1].strip('"'))
    if len(set(files)) != len(files):
        raise ValueError("Repeated source in app target")
    expected = {p.relative_to(root / "Paddock").as_posix()
                for p in (root / "Paddock").rglob("*") if p.suffix in (".swift", ".metal")}
    if set(files) != expected:
        raise ValueError(f"Target/file mismatch: {set(files) ^ expected}")
    print(f"Verified {len(files)} files in the Paddock app target")


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[1] / "Paddock.xcodeproj" / "project.pbxproj")
