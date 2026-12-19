"""Read-only preflight for one Paddock development IPA and a target iPhone.

Run on macOS with the device identifier piped on stdin using --device-stdin.
Without a device or on other operating systems this tool cannot report a pass.
The only success state means eligible for a sandbox APNs test. It says nothing
about installation, user consent, token registration or actual delivery.

The profile is inspected through Apple's Security framework. This avoids
using a CMS importer or executing application code. See Apple TN3125, TN3161
and TN2318. This diagnostic compares the signed plist view of the profile.
iOS is authoritative for its DER policy, revocations and installation.
"""

from __future__ import annotations

import ctypes as ct
import json
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.parsers.expat import ExpatError

BUNDLE = "app.paddock.ios"
CODESIGN = "/usr/bin/codesign"
SECURITY = "/usr/bin/security"
MIB = 1024 * 1024
MAX_FILES = 20000
MAX_EXPANDED = 1024 * MIB
MAX_ENTRY = 384 * MIB
DEVICE = re.compile(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{8}-[a-fA-F0-9]{16})")
TEAM = re.compile(r"[A-Z0-9]{10}")
TEAM_KEY = "com.apple.developer.team-identifier"
APP_KEY = "application-identifier"
PUSH_KEY = "aps-environment"


class Refusal(Exception):
    """Only fixed reason codes may reach the report."""


def require(condition: object, code: str) -> None:
    if not condition:
        raise Refusal(code)


def _archive(archive: zipfile.ZipFile) -> tuple[str, dict[str, zipfile.ZipInfo]]:
    # Check every member before writing anything. ZIP extraction helpers can
    # silently rewrite aliases, including names that collide on macOS.
    entries = archive.infolist()
    require(len(entries) <= MAX_FILES, "unsafe_archive")
    actual: dict[str, tuple[str, bool]] = {}
    members: dict[str, zipfile.ZipInfo] = {}
    roots: set[str] = set()
    expanded = 0
    for entry in entries:
        name = entry.filename
        require(
            name == entry.orig_filename and len(name) <= 2048
            and "\\" not in name and ":" not in name
            and not entry.flag_bits & 1 and not entry.external_attr & 0x400
            and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
            "unsafe_archive",
        )
        directory = entry.is_dir()
        mode = stat.S_IFMT(entry.external_attr >> 16)
        require(mode in (0, stat.S_IFDIR if directory else stat.S_IFREG), "unsafe_archive")
        require(not directory or entry.file_size == 0, "unsafe_archive")
        expanded += entry.file_size
        require(entry.file_size <= MAX_ENTRY and expanded <= MAX_EXPANDED, "unsafe_archive")
        clean = name[:-1] if directory else name
        pieces = clean.split("/")
        require(len(pieces) <= 48 and clean not in members, "unsafe_archive")
        current = ""
        for index, piece in enumerate(pieces):
            require(
                piece not in ("", ".", "..") and not piece.endswith((" ", "."))
                and len(piece.encode("utf-8")) <= 255 and piece.isprintable(),
                "unsafe_archive",
            )
            current = f"{current}/{piece}" if current else piece
            key = unicodedata.normalize("NFD", current).casefold()
            kind = (current, directory or index + 1 < len(pieces))
            require(actual.setdefault(key, kind) == kind, "unsafe_archive")
            require(len(actual) <= MAX_FILES, "unsafe_archive")
        members[clean] = entry
        if len(pieces) >= 2 and pieces[0] == "Payload" and pieces[1].endswith(".app"):
            roots.add("Payload/" + pieces[1])
    require(len(roots) == 1, "ambiguous_application")
    return roots.pop(), members


def _extract(
    archive: zipfile.ZipFile, root: str, members: dict[str, zipfile.ZipInfo], work: Path,
) -> Path:
    app = work / "Candidate.app"
    app.mkdir(mode=0o700)
    for name, member in members.items():
        if not name.startswith(root + "/"):
            continue
        target = app.joinpath(*name[len(root) + 1:].split("/"))
        if member.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        with archive.open(member) as source, target.open("xb") as output:
            while chunk := source.read(MIB):
                written += len(chunk)
                require(written <= member.file_size, "unsafe_archive")
                output.write(chunk)
        require(written == member.file_size, "unsafe_archive")
        target.chmod(0o700 if (member.external_attr >> 16) & 0o111 else 0o600)
    return app


def _plist(raw: bytes, code: str) -> dict[str, Any]:
    require(0 < len(raw) <= 4 * MIB, code)
    try:
        data = plistlib.loads(raw)
    except (plistlib.InvalidFileException, ValueError, TypeError, OverflowError, ExpatError):
        raise Refusal(code) from None
    if not isinstance(data, dict):
        raise Refusal(code)
    return data


def _run(work: Path, args: list[str], error: str) -> bytes:
    # No shell, inherited search path, application process or output forwarding.
    try:
        completed = subprocess.run(
            args, cwd=work, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=40, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        raise Refusal("apple_tools_unavailable") from None
    require(completed.returncode == 0, error)
    return completed.stdout


def _profile_payload(cms: bytes) -> bytes:
    """Use the system CMS decoder and trust evaluator, without importing certificates."""
    sec = ct.CDLL("/System/Library/Frameworks/Security.framework/Security")
    cf = ct.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ref, number, size, flag = ct.c_void_p, ct.c_int32, ct.c_size_t, ct.c_ubyte
    out = ct.POINTER(ref)
    error = "profile_trust_unconfirmed"

    def bind(lib: Any, name: str, result: Any, *types: Any) -> Any:
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = result, types
        return fn

    def check(name: str, types: tuple[Any, ...], *args: Any) -> None:
        require(bind(sec, name, number, *types)(*args) == 0, error)

    with ExitStack() as stack:
        release = bind(cf, "CFRelease", None, ref)

        def own(ptr: Any) -> Any:
            require(ptr, error)
            stack.callback(release, ptr)
            return ptr

        decoder = ref()
        check("CMSDecoderCreate", (out,), ct.byref(decoder))
        own(decoder)
        check("CMSDecoderUpdateMessage", (ref, ct.c_char_p, size), decoder, cms, len(cms))
        check("CMSDecoderFinalizeMessage", (ref,), decoder)
        count = size()
        check("CMSDecoderGetNumSigners", (ref, ct.POINTER(size)), decoder, ct.byref(count))
        require(count.value == 1, error)
        policy = own(bind(sec, "SecPolicyCreateBasicX509", ref)())
        status, trust = number(), ref()
        check(
            "CMSDecoderCopySignerStatus",
            (ref, size, ref, flag, ct.POINTER(number), out, ct.POINTER(number)),
            decoder, 0, policy, False, ct.byref(status), ct.byref(trust), None,
        )
        own(trust)
        require(status.value == 1, error)  # Apple's kCMSSignerValid
        check("SecTrustSetNetworkFetchAllowed", (ref, flag), trust, False)
        require(bind(sec, "SecTrustEvaluateWithError", flag, ref, out)(trust, None), error)
        result = number()
        check("SecTrustGetTrustResult", (ref, ct.POINTER(number)), trust, ct.byref(result))
        require(result.value == 4, error)  # kSecTrustResultUnspecified, no user override

        def common_name(index: int) -> bytes:
            cert = bind(sec, "SecTrustGetCertificateAtIndex", ref, ref, ct.c_long)(trust, index)
            require(cert, error)
            name = ref()
            check("SecCertificateCopyCommonName", (ref, out), cert, ct.byref(name))
            own(name)
            value = ct.create_string_buffer(256)
            convert = bind(cf, "CFStringGetCString", flag, ref, ref, ct.c_long, ct.c_uint32)
            require(convert(name, value, len(value), 0x08000100), error)  # UTF-8
            return value.value

        length = bind(sec, "SecTrustGetCertificateCount", ct.c_long, ref)(trust)
        require(length >= 2, error)
        require(common_name(0) == b"Apple iPhone OS Provisioning Profile Signing", error)
        require(common_name(length - 1) in {b"Apple Root CA", b"Apple Root CA - G3"}, error)
        content = ref()
        check("CMSDecoderCopyContent", (ref, out), decoder, ct.byref(content))
        own(content)
        length = bind(cf, "CFDataGetLength", ct.c_long, ref)(content)
        require(0 < length <= 4 * MIB, error)
        pointer = bind(cf, "CFDataGetBytePtr", ref, ref)(content)
        require(pointer, error)
        return ct.string_at(pointer, length)


def _allowed(key: str, claim: object, permission: object) -> bool:
    if type(claim) is not type(permission):
        return False
    if isinstance(claim, list) and isinstance(permission, list):
        return all(any(_allowed(key, c, p) for p in permission) for c in claim)
    if isinstance(claim, str) and isinstance(permission, str):
        if "*" in claim:
            return False
        if key == "keychain-access-groups" and permission.endswith(".*"):
            return claim.startswith(permission[:-1]) and len(claim) >= len(permission)
    return bool(claim == permission)


def _check_profile(
    profile: dict[str, Any], signed: dict[str, Any], device: str, now: datetime,
) -> str:
    platforms = profile.get("Platform")
    require(isinstance(platforms, list) and "iOS" in platforms, "not_ios_profile")
    der = profile.get("DER-Encoded-Profile")
    require(isinstance(der, bytes) and der, "modern_profile_unconfirmed")
    require(not profile.get("ProvisionsAllDevices"), "not_device_profile")
    devices = profile.get("ProvisionedDevices")
    require(
        isinstance(devices, list) and any(
            isinstance(d, str) and d.upper() == device.upper() for d in devices
        ), "device_not_provisioned",
    )
    created, expires = profile.get("CreationDate"), profile.get("ExpirationDate")
    if not isinstance(created, datetime) or not isinstance(expires, datetime):
        raise Refusal("profile_dates_missing")
    require(created.replace(tzinfo=timezone.utc) <= now < expires.replace(tzinfo=timezone.utc),
            "profile_outside_validity")
    entitled = profile.get("Entitlements")
    if not isinstance(entitled, dict):
        raise Refusal("profile_entitlements_missing")
    require(entitled.get(PUSH_KEY) == "development", "profile_push_missing")
    require(signed.get(PUSH_KEY) == "development", "signed_push_missing")
    team = signed.get(TEAM_KEY)
    require(
        isinstance(team, str) and TEAM.fullmatch(team) and profile.get("TeamIdentifier") == [team]
        and entitled.get(TEAM_KEY) == team, "team_mismatch",
    )
    prefixes = profile.get("ApplicationIdentifierPrefix")
    if not (
        isinstance(prefixes, list) and len(prefixes) == 1 and isinstance(prefixes[0], str)
        and TEAM.fullmatch(prefixes[0])
    ):
        raise Refusal("prefix_mismatch")
    exact = f"{prefixes[0]}.{BUNDLE}"
    require(signed.get(APP_KEY) == exact and entitled.get(APP_KEY) == exact, "app_id_mismatch")
    require(entitled.get("get-task-allow") is True, "not_development_profile")
    require(all(
        key in entitled and _allowed(key, value, entitled[key])
        for key, value in signed.items()
    ), "entitlement_not_permitted")
    return str(team)


def _mac_check(work: Path, app: Path, device: str) -> None:
    info = _plist((app / "Info.plist").read_bytes(), "invalid_info")
    require(info.get("CFBundleIdentifier") == BUNDLE, "bundle_mismatch")
    family = info.get("UIDeviceFamily")
    require(
        info.get("CFBundlePackageType") == "APPL"
        and info.get("CFBundleSupportedPlatforms") == ["iPhoneOS"]
        and isinstance(family, list) and all(type(f) is int for f in family)
        and 1 in family, "not_iphone_build",
    )
    executable = info.get("CFBundleExecutable")
    require(
        isinstance(executable, str) and re.fullmatch(r"[A-Za-z0-9._-]+", executable)
        and (app / executable).is_file(), "missing_executable",
    )
    target = str(app)
    verify = [CODESIGN, "--verify", "--strict", "--all-architectures"]
    _run(work, [*verify, "--deep", target], "code_signature_invalid")
    # Some hosts no longer return XML via the legacy colon syntax.
    try:
        legacy = _plist(_run(
            work, [CODESIGN, "-d", "--entitlements", ":-", target], "signed_claims_unknown"
        ), "signed_claims_unknown")
    except Refusal as exc:
        if str(exc) != "signed_claims_unknown":
            raise
        legacy = None
    signed = _plist(_run(
        work, [CODESIGN, "-d", "--entitlements", "-", "--xml", target],
        "signed_claims_unknown",
    ), "signed_claims_unknown")
    require(legacy is None or legacy == signed, "signed_claims_inconsistent")
    encoded = (app / "embedded.mobileprovision").read_bytes()
    profile = _plist(_profile_payload(encoded), "invalid_profile")
    team = _check_profile(profile, signed, device, datetime.now(timezone.utc))
    # Only the top-level app must match the Paddock ID. Nested code has other IDs.
    requirement = (
        f'-R=anchor apple generic and identifier "{BUNDLE}" '
        f'and certificate leaf[subject.OU] = "{team}" '
        'and certificate 1[field.1.2.840.113635.100.6.2.1] exists '
        'and certificate leaf[field.1.2.840.113635.100.6.1.2] exists'
    )
    _run(work, [*verify, requirement, target], "development_signer_unconfirmed")
    _run(work, [CODESIGN, "-d", "--extract-certificates", target], "signer_unavailable")
    leaf, issuer = work / "codesign0", work / "codesign1"
    permitted = profile.get("DeveloperCertificates")
    require(
        leaf.is_file() and leaf.stat().st_size and issuer.is_file() and issuer.stat().st_size
        and isinstance(permitted, list)
        and leaf.read_bytes() in permitted, "signer_not_provisioned",
    )
    _run(work, [
        SECURITY, "verify-cert", "-L", "-N", "-R", "offline", "-p", "codeSign",
        "-c", str(leaf), "-c", str(issuer),
    ], "development_signer_unconfirmed")


def _inspect(ipa: Path, device: str | None) -> str:
    require(ipa.is_file() and ipa.stat().st_size <= 512 * MIB, "invalid_archive")
    with zipfile.ZipFile(ipa) as archive:
        root, members = _archive(archive)
        info = members.get(root + "/Info.plist")
        require(info and not info.is_dir() and 0 < info.file_size <= MIB, "invalid_info")
        resource = members.get(root + "/_CodeSignature/CodeResources")
        profile = members.get(root + "/embedded.mobileprovision")
        if not resource or resource.is_dir() or not resource.file_size:
            return "unsigned"
        if sys.platform != "darwin":
            return "requires_macos"
        require(profile and not profile.is_dir() and 0 < profile.file_size <= 4 * MIB,
                "profile_missing")
        if not device or not DEVICE.fullmatch(device):
            return "target_device_required"
        with tempfile.TemporaryDirectory(prefix="paddock-preflight-") as scratch:
            work = Path(scratch).resolve()
            app = _extract(archive, root, members, work)
            _mac_check(work, app, device)
        return "eligible_for_sandbox_test"


def verify_ipa(ipa: Path, device: str | None = None) -> dict[str, str | bool]:
    try:
        reason = _inspect(ipa, device)
    except Refusal as exc:
        reason = str(exc)
    except zipfile.BadZipFile:
        reason = "invalid_archive"
    except Exception:  # noqa: BLE001 - final redaction boundary for all native/tool errors
        # Paths, certificates, device IDs, plist values and tool output stay private.
        reason = "manual_review_required"
    return {"eligible_for_apns_test": reason == "eligible_for_sandbox_test", "reason": reason}


def main(argv: list[str]) -> int:
    if argv in (["-h"], ["--help"]):
        print("Usage  python3 verify_push_ipa.py path.ipa [--device-stdin]")
        print("Pipe the target device identifier privately. No identifier is printed.")
        return 0
    if len(argv) not in (1, 2) or (len(argv) == 2 and argv[1] != "--device-stdin"):
        print(json.dumps({"eligible_for_apns_test": False, "reason": "invalid_arguments"}))
        return 2
    device = None
    if len(argv) == 2 and sys.stdin and not sys.stdin.isatty():
        try:
            device = sys.stdin.readline(128).strip()
        except (OSError, ValueError):
            pass
    result = verify_ipa(Path(argv[0]), device)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["eligible_for_apns_test"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
