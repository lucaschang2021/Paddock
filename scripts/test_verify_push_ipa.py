"""Synthetic archives only. Neither Apple tools nor native signing APIs are invoked."""

from __future__ import annotations

import ctypes
import io
import json
import plistlib
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, patch

if TYPE_CHECKING or not __package__:
    import verify_push_ipa as v
else:
    from . import verify_push_ipa as v

DEVICE = "AA000000-" + "B" * 16
TEAM = "A" * 10
PREFIX = "P" * 10  # App ID prefixes may legitimately differ from the team.
ROOT = "Payload/Paddock.app/"
LEAF = b"synthetic-leaf"
PRIVATE = b"synthetic-private-diagnostic"


class PushPreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.ipa = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "private-name.ipa"
        self.info: dict[str, Any] = {
            "CFBundleIdentifier": v.BUNDLE,
            "CFBundlePackageType": "APPL",
            "CFBundleExecutable": "Paddock",
            "CFBundleSupportedPlatforms": ["iPhoneOS"],
            "UIDeviceFamily": [1, 2],
        }
        self.signed: dict[str, Any] = {
            v.APP_KEY: f"{PREFIX}.{v.BUNDLE}", v.TEAM_KEY: TEAM,
            v.PUSH_KEY: "development", "get-task-allow": True,
            "keychain-access-groups": [f"{PREFIX}.{v.BUNDLE}"],
        }
        self.now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.profile: dict[str, Any] = {
            "Platform": ["iOS"], "TeamIdentifier": [TEAM],
            "ApplicationIdentifierPrefix": [PREFIX],
            "ProvisionedDevices": [DEVICE], "DeveloperCertificates": [LEAF],
            "CreationDate": self.now - timedelta(days=1),
            "ExpirationDate": self.now + timedelta(days=1),
            "DER-Encoded-Profile": b"synthetic-der",
            "Entitlements": {**self.signed, "keychain-access-groups": [PREFIX + ".*"]},
        }
        self.files = {
            ROOT + "Info.plist": plistlib.dumps(self.info),
            ROOT + "Paddock": b"synthetic executable",
            ROOT + "embedded.mobileprovision": b"synthetic CMS",
            ROOT + "_CodeSignature/CodeResources": b"synthetic resources",
            "Symbols/private": b"not extracted",
        }
        stack.enter_context(patch.object(sys, "platform", "darwin"))
        self.native = stack.enter_context(patch.object(ctypes, "CDLL", side_effect=AssertionError))
        self.process = stack.enter_context(patch.object(subprocess, "run", side_effect=self.fake_tool))
        self.decoder_with_stub_libraries = v._profile_payload
        self.decode = stack.enter_context(patch.object(
            v, "_profile_payload", side_effect=lambda _: plistlib.dumps(self.profile)
        ))
        self.blocked = ""
        self.legacy: bytes | None = None
        self.issuer = b"synthetic-issuer"
        self.work: list[Path] = []
        self.extracted_symbols = False

    def fake_tool(self, args: list[str], *, cwd: Path, **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        self.work.append(cwd)
        self.extracted_symbols |= (cwd / "Symbols").exists()
        result = b""
        if "--entitlements" in args:
            result = plistlib.dumps(self.signed)
            if ":-" in args and self.legacy is not None:
                result = self.legacy
        if "--extract-certificates" in args:
            (cwd / "codesign0").write_bytes(LEAF)
            (cwd / "codesign1").write_bytes(self.issuer)
        failed = any(arg.startswith(self.blocked) for arg in args) if self.blocked else False
        return subprocess.CompletedProcess(args, int(failed), PRIVATE if failed else result, PRIVATE)

    def pack(self, extra: str | zipfile.ZipInfo | None = None) -> None:
        with zipfile.ZipFile(self.ipa, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in self.files.items():
                archive.writestr(name, content)
            if extra is not None:
                archive.writestr(extra, b"fake")

    def check(self, reason: str, device: str | None = DEVICE) -> None:
        self.pack()
        self.assertEqual(v.verify_ipa(self.ipa, device), {
            "eligible_for_apns_test": reason == "eligible_for_sandbox_test", "reason": reason,
        })
        self.assertFalse(any(path.exists() for path in self.work))
        self.native.assert_not_called()

    def test_windows_never_accepts_signed_looking_zip_or_extracts(self) -> None:
        with patch.object(sys, "platform", "win32"), patch.object(v, "_extract") as extract:
            self.check("requires_macos")
            del self.files[ROOT + "_CodeSignature/CodeResources"]
            self.check("unsigned")
            extract.assert_not_called()
        self.process.assert_not_called()
        self.decode.assert_not_called()

    def test_macos_requires_profile_and_device_before_extraction(self) -> None:
        for device in (None, "", "simulator", "A" * 41):
            self.check("target_device_required", device)
        del self.files[ROOT + "embedded.mobileprovision"]
        self.check("profile_missing")
        self.process.assert_not_called()

    def test_synthetic_success_checks_both_signatures_and_cleans_up(self) -> None:
        self.check("eligible_for_sandbox_test", DEVICE.lower())
        calls = [call.args[0] for call in self.process.call_args_list]
        self.assertEqual(calls[0][0:5], [v.CODESIGN, "--verify", "--strict", "--all-architectures", "--deep"])
        self.assertIn([v.CODESIGN, "-d", "--entitlements", ":-"], [c[:4] for c in calls])
        self.assertTrue(any("--xml" in c for c in calls))
        self.assertTrue(any("anchor apple generic" in arg for c in calls for arg in c))
        self.assertEqual(calls[-1][:4], [v.SECURITY, "verify-cert", "-L", "-N"])
        self.assertTrue(all(DEVICE not in arg for c in calls for arg in c))
        self.assertTrue(all(call.kwargs["stderr"] == subprocess.DEVNULL for call in self.process.call_args_list))
        self.decode.assert_called_once_with(b"synthetic CMS")
        self.assertFalse(self.extracted_symbols)

    def test_invalid_or_ambiguous_zip(self) -> None:
        self.ipa.write_bytes(PRIVATE)
        self.assertEqual(v.verify_ipa(self.ipa)["reason"], "invalid_archive")
        self.files["Payload/Other.app/Info.plist"] = b"other"
        self.check("ambiguous_application")
        self.process.assert_not_called()

    def test_unsafe_members_are_rejected_before_extraction(self) -> None:
        symlink = zipfile.ZipInfo(ROOT + "alias")
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        # Override after construction because Windows normalizes the name on write.
        backslash = zipfile.ZipInfo()
        backslash.filename = ROOT + r"a\b"
        self.files[ROOT + "café"] = b"duplicate"
        with patch.object(v, "_extract") as extract:
            for name in ("../outside", ROOT + "../outside", "/absolute", "C:/a", backslash,
                         ROOT + "INFO.plist", ROOT + "cafe\u0301", ROOT + "Paddock/child", symlink):
                with self.subTest(member=name):
                    self.pack(name)
                    self.assertEqual(v.verify_ipa(self.ipa, DEVICE)["reason"], "unsafe_archive")
            extract.assert_not_called()

    def test_duplicate_names_and_size_limits(self) -> None:
        with self.assertWarns(UserWarning):
            self.pack(ROOT + "Info.plist")
        self.assertEqual(v.verify_ipa(self.ipa, DEVICE)["reason"], "unsafe_archive")
        for key in ("MAX_FILES", "MAX_EXPANDED", "MAX_ENTRY"):
            with patch.object(v, key, 2):
                self.check("unsafe_archive")
        self.process.assert_not_called()

    def test_wrong_build_or_bundle(self) -> None:
        for key, value, reason in (
            ("CFBundleIdentifier", v.BUNDLE + ".resigned", "bundle_mismatch"),
            ("CFBundleSupportedPlatforms", ["iPhoneSimulator"], "not_iphone_build"),
            ("UIDeviceFamily", [2], "not_iphone_build"),
            ("UIDeviceFamily", [True], "not_iphone_build"),
            ("CFBundleExecutable", "../private", "missing_executable"),
        ):
            self.files[ROOT + "Info.plist"] = plistlib.dumps({**self.info, key: value})
            self.check(reason)
        self.files[ROOT + "Info.plist"] = PRIVATE
        self.check("invalid_info")
        self.process.assert_not_called()

    def test_untrusted_profile_cannot_supply_its_own_claims(self) -> None:
        self.decode.side_effect = v.Refusal("profile_trust_unconfirmed")
        self.check("profile_trust_unconfirmed")
        self.decode.side_effect = OSError(PRIVATE)
        self.check("manual_review_required")
        self.decode.side_effect = None
        self.decode.return_value = PRIVATE
        self.check("invalid_profile")

    def test_native_success_return_code_does_not_establish_signer_trust(self) -> None:
        # Simulate Apple's out parameters only. A successful API call may still
        # report a bad CMS signature, an untrusted signer or a user override.
        def set_out(index: int, value: int) -> Any:
            def write(*args: Any) -> int:
                args[index]._obj.value = value
                return 0
            return write

        for count, status, valid, result in ((2, 1, 1, 4), (1, 3, 1, 4), (1, 1, 0, 4), (1, 1, 1, 1)):
            security, core = Mock(), Mock()
            self.native.side_effect = (security, core)
            security.CMSDecoderCreate.side_effect = set_out(0, 1)
            security.CMSDecoderUpdateMessage.return_value = 0
            security.CMSDecoderFinalizeMessage.return_value = 0
            security.CMSDecoderGetNumSigners.side_effect = set_out(1, count)
            security.SecPolicyCreateBasicX509.return_value = 2

            def signer(*args: Any, reported: int = status) -> int:
                set_out(4, reported)(*args)
                set_out(5, 3)(*args)
                return 0

            security.CMSDecoderCopySignerStatus.side_effect = signer
            security.SecTrustSetNetworkFetchAllowed.return_value = 0
            security.SecTrustEvaluateWithError.return_value = valid
            security.SecTrustGetTrustResult.side_effect = set_out(1, result)
            with self.assertRaisesRegex(v.Refusal, "profile_trust_unconfirmed"):
                self.decoder_with_stub_libraries(b"synthetic")
            security.CMSDecoderCopyContent.assert_not_called()
            if count == status == 1:
                self.assertIs(security.SecTrustSetNetworkFetchAllowed.call_args.args[1], False)

    def test_profile_scope_dates_and_signer(self) -> None:
        for key, value, reason in (
            ("Platform", "iOS", "not_ios_profile"),
            ("DER-Encoded-Profile", b"", "modern_profile_unconfirmed"),
            ("ProvisionsAllDevices", True, "not_device_profile"),
            ("ProvisionedDevices", ["C" * 40], "device_not_provisioned"),
            ("ExpirationDate", self.now, "profile_outside_validity"),
            ("CreationDate", self.now + timedelta(hours=1), "profile_outside_validity"),
            ("CreationDate", "unknown", "profile_dates_missing"),
            ("TeamIdentifier", ["B" * 10], "team_mismatch"),
            ("ApplicationIdentifierPrefix", [], "prefix_mismatch"),
            ("DeveloperCertificates", [PRIVATE], "signer_not_provisioned"),
        ):
            with self.subTest(key=key), patch.dict(self.profile, {key: value}):
                self.check(reason)
        self.issuer = b""
        self.check("signer_not_provisioned")

    def test_signed_and_provisioned_claims_must_agree(self) -> None:
        permissions = self.profile["Entitlements"]
        for claims, reason in ((permissions, "profile_push_missing"), (self.signed, "signed_push_missing")):
            with patch.dict(claims):
                del claims[v.PUSH_KEY]
                self.check(reason)
                claims[v.PUSH_KEY] = "production"
                self.check(reason)
            with patch.dict(claims, {v.APP_KEY: PREFIX + ".*"}):
                self.check("app_id_mismatch")
            with patch.dict(claims, {v.TEAM_KEY: "B" * 10}):
                self.check("team_mismatch")
        with patch.dict(permissions, {"get-task-allow": False}):
            self.check("not_development_profile")
        for key, value in (("unexpected", True), ("get-task-allow", 1),
                           ("keychain-access-groups", ["other.test"])):
            with patch.dict(self.signed, {key: value}):
                self.check("entitlement_not_permitted")

    def test_legacy_output_may_be_unavailable_but_must_not_conflict(self) -> None:
        self.legacy = b""
        self.check("eligible_for_sandbox_test")
        self.legacy = plistlib.dumps({**self.signed, v.PUSH_KEY: "production"})
        self.check("signed_claims_inconsistent")

    def test_tool_failures_never_report_eligibility(self) -> None:
        for self.blocked, reason in (
            ("--deep", "code_signature_invalid"), ("--xml", "signed_claims_unknown"),
            ("-R=", "development_signer_unconfirmed"), ("--extract-certificates", "signer_unavailable"),
            ("verify-cert", "development_signer_unconfirmed"),
        ):
            self.check(reason)
        self.process.side_effect = subprocess.TimeoutExpired("synthetic", 1, output=PRIVATE)
        self.check("apple_tools_unavailable")

    def test_cli_only_reports_fixed_codes_and_never_reports_private_values(self) -> None:
        self.pack()
        for self.blocked, exit_code in (("", 0), ("--deep", 1)):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err), patch.object(sys, "stdin", io.StringIO(DEVICE)):
                self.assertEqual(v.main([str(self.ipa), "--device-stdin"]), exit_code)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(set(json.loads(out.getvalue())), {"eligible_for_apns_test", "reason"})
            for value in (DEVICE, TEAM, PREFIX, v.BUNDLE, self.ipa.name, PRIVATE.decode(), LEAF.decode()):
                self.assertNotIn(value, out.getvalue())


if __name__ == "__main__":
    unittest.main()
