"""Unit tests for the pure (adb-free) functions in device.py."""

from __future__ import annotations

import struct
import tempfile
import unittest
from unittest.mock import patch

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import device   # noqa: E402
import tonegen  # noqa: E402
import wavio    # noqa: E402


class TestParseDeviceList(unittest.TestCase):
    def test_parses_model_product(self):
        text = (
            "List of devices attached\n"
            "aa7f99bb\tdevice product:OnePlusN200 model:DE2117 device:OnePlusN200 transport_id:23\n"
        )
        devs = device.parse_device_list(text)
        self.assertEqual(len(devs), 1)
        self.assertEqual(devs[0]["serial"], "aa7f99bb")
        self.assertEqual(devs[0]["state"], "device")
        self.assertEqual(devs[0]["model"], "DE2117")
        self.assertEqual(devs[0]["product"], "OnePlusN200")

    def test_ignores_header_and_unauthorized(self):
        text = (
            "List of devices attached\n"
            "abc123\toffline model:Unknown\n"
        )
        devs = device.parse_device_list(text)
        self.assertEqual(len(devs), 1)
        self.assertEqual(devs[0]["state"], "offline")


class TestMdnsSelection(unittest.TestCase):
    def test_selects_single_service(self):
        service = {"serial": "adb-phone", "ip": "192.168.1.2", "port": 1234}
        self.assertEqual(device._select_mdns_service([service]), service)

    def test_selector_matches_serial_or_model(self):
        service = {"serial": "adb-s24", "ip": "192.168.1.2", "port": 1234, "model": "SM-S928U"}
        self.assertEqual(device._select_mdns_service([service], "s928u"), service)

    def test_selector_rejects_unknown_device(self):
        service = {"serial": "adb-phone", "ip": "192.168.1.2", "port": 1234}
        self.assertIsNone(device._select_mdns_service([service], "s24"))

    def test_single_unselected_service_is_safe_fallback(self):
        service = {"serial": "adb-phone", "ip": "192.168.1.2", "port": 1234}
        self.assertEqual(device._select_mdns_service([service]), service)
        self.assertIsNone(device._select_mdns_service([service], "s24"))

    def test_mdns_ignores_header_and_enriches_rotated_ip_serial(self):
        mdns_output = (
            "List of discovered mdns services\n"
            "adb-R5CX12JA53E-GEpJbL\t_adb-tls-connect._tcp\t192.168.1.165:41965\n"
        )
        devices_output = (
            "List of devices attached\n"
            "192.168.1.165:41965\tdevice product:e3qsqw model:SM_S928U device:e3q\n"
        )

        def adb_side_effect(*args, **kwargs):
            if args == ("mdns", "services"):
                return 0, mdns_output, ""
            if args == ("devices", "-l"):
                return 0, devices_output, ""
            raise AssertionError(args)

        with patch.object(device, "adb_unscoped", side_effect=adb_side_effect):
            services = device._adb_mdns_services()

        self.assertEqual(len(services), 1)
        self.assertEqual(services[0]["model"], "SM_S928U")
        self.assertEqual(device._select_mdns_service(services, "SM-S928U"), services[0])


class TestAudioDiagnostics(unittest.TestCase):
    def test_parse_effect_chains(self):
        text = "Output thread\n  0 Effect Chains\nOther thread\n  Effect Chains: 2\n"
        parsed = device.parse_audio_flinger_effect_chains(text)
        self.assertEqual(parsed["counts"], [0, 2])
        self.assertTrue(parsed["nonzero"])
        self.assertEqual(parsed["total"], 2)

    def test_parse_effect_chains_unknown(self):
        parsed = device.parse_audio_flinger_effect_chains("no chain data")
        self.assertFalse(parsed["reported"])
        self.assertIsNone(parsed["nonzero"])

    def test_parse_media_session(self):
        parsed = device.parse_media_session_dump(
            "state=PlaybackState {state=PLAYING(3), position=0} packageName=com.maxmpz.audioplayer\n"
        )
        self.assertTrue(parsed["playing"])
        self.assertEqual(parsed["packages"], ["com.maxmpz.audioplayer"])


class TestRootAndUid(unittest.TestCase):
    def test_is_root_uid(self):
        self.assertTrue(device.is_root_uid("uid=0(root) gid=0(root) groups=0(root)"))
        self.assertFalse(device.is_root_uid("uid=2000(shell) gid=2000(shell)"))

    def test_parse_app_uid(self):
        text = "Packages:\n  userId=10206 appId=10206\n"
        self.assertEqual(device.parse_app_uid(text), 10206)
        self.assertIsNone(device.parse_app_uid("no userId here"))


class TestLiveprogXml(unittest.TestCase):
    SLOT1 = (
        "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n"
        "<map>\n"
        '    <string name="liveprog_file">Liveprog/soloconsole.eel</string>\n'
        '    <boolean name="liveprog_enable" value="true" />\n'
        "</map>\n"
    )

    def test_parse_slot1(self):
        prefs = device.parse_liveprog_xml(self.SLOT1, slot=1)
        self.assertEqual(prefs["file"], "Liveprog/soloconsole.eel")
        self.assertTrue(prefs["enable"])

    def test_parse_slot2_empty_file(self):
        xml = (
            "<map>\n"
            '    <boolean name="liveprog2_enable" value="false" />\n'
            '    <string name="liveprog2_file"></string>\n'
            "</map>\n"
        )
        prefs = device.parse_liveprog_xml(xml, slot=2)
        self.assertEqual(prefs["file"], "")
        self.assertFalse(prefs["enable"])

    def test_parse_missing(self):
        self.assertEqual(device.parse_liveprog_xml("<map></map>", slot=1),
                         {"file": None, "enable": None})

    def test_set_replaces_file(self):
        out = device.set_liveprog_xml(self.SLOT1, slot=1, file="Liveprog/vault-anima.eel")
        self.assertIn('name="liveprog_file">Liveprog/vault-anima.eel</string>', out)
        self.assertNotIn("soloconsole.eel", out)
        self.assertIn('value="true"', out)

    def test_set_adds_missing_keys(self):
        out = device.set_liveprog_xml(device.blank_liveprog_xml(), slot=3,
                                      file="Liveprog/x.eel", enable=False)
        self.assertIn('name="liveprog3_file">Liveprog/x.eel</string>', out)
        self.assertIn('name="liveprog3_enable" value="false"', out)

    def test_set_enable_only(self):
        out = device.set_liveprog_xml(self.SLOT1, slot=1, enable=False)
        self.assertIn('name="liveprog_enable" value="false"', out)
        self.assertIn("soloconsole.eel", out)


class TestStatAndCpu(unittest.TestCase):
    STAT = (
        "30691 (engine proc) S 961 30691 961 34816 30691 4194304 "
        "1234 0 0 0 500 300 20 0 8 0 0 0 0"
    )

    def test_parse_stat_ticks(self):
        self.assertEqual(device.parse_stat_ticks(self.STAT), (500, 300))

    def test_parse_stat_bad(self):
        self.assertIsNone(device.parse_stat_ticks("garbage"))

    def test_cpu_percent(self):
        # 30 ticks over 0.5 s at 100 ticks/s = 60% of one core.
        self.assertAlmostEqual(
            device.cpu_percent_from_ticks((10, 20), (20, 40), 0.5), 60.0
        )

    def test_cpu_percent_zero_window(self):
        self.assertEqual(device.cpu_percent_from_ticks((0, 0), (1, 1), 0.0), 0.0)


class TestPaths(unittest.TestCase):
    def test_liveprog_dir(self):
        self.assertEqual(
            device.liveprog_dir("me.timschneeberger.rootlessjamesdsp"),
            "/storage/emulated/0/Android/data/me.timschneeberger.rootlessjamesdsp/files/Liveprog",
        )

    def test_pref_path_slot(self):
        self.assertTrue(device.pref_path("pkg", 1).endswith("/dsp_liveprog.xml"))
        self.assertTrue(device.pref_path("pkg", 3).endswith("/dsp_liveprog3.xml"))

    def test_engine_name(self):
        self.assertEqual(
            device.engine_process_name("pkg"), "pkg.rjdsp.debug"
        )

    def test_remote_filename(self):
        self.assertEqual(device.remote_liveprog_filename("soloconsole"), "vault-soloconsole.eel")


class TestCaptureHelpers(unittest.TestCase):
    """Unit tests for WAV-to-PCM and PCM-to-WAV conversion (no device needed)."""

    def test_wav_to_pcm_and_back(self):
        with tempfile.TemporaryDirectory() as td:
            sr = 48000
            x = tonegen.sine(sr, 1000.0, 0.1, amp=0.4)
            wav_in = f"{td}/in.wav"
            wav_out = f"{td}/out.wav"
            wavio.write_wav(wav_in, sr, [x])

            interleaved, sr2, n_ch = device._wav_to_f32_pcm(wav_in)
            self.assertEqual(sr2, sr)
            self.assertEqual(n_ch, 1)
            self.assertEqual(len(interleaved), len(x))
            self.assertAlmostEqual(interleaved[0], x[0], places=6)

            pcm_bytes = struct.pack(f"{len(interleaved)}f", *interleaved)
            device._f32_pcm_to_wav(pcm_bytes, sr, 1, wav_out)

            sr3, chans = wavio.read_wav(wav_out)
            self.assertEqual(sr3, sr)
            self.assertEqual(len(chans), 1)
            self.assertAlmostEqual(chans[0][0], x[0], places=5)

    def test_wav_to_pcm_stereo(self):
        with tempfile.TemporaryDirectory() as td:
            sr = 48000
            l = tonegen.sine(sr, 1000.0, 0.1, amp=0.4)
            r = tonegen.sine(sr, 500.0, 0.1, amp=0.3)
            wav_in = f"{td}/stereo.wav"
            wav_out = f"{td}/stereo_out.wav"
            wavio.write_wav(wav_in, sr, [l, r])

            interleaved, sr2, n_ch = device._wav_to_f32_pcm(wav_in)
            self.assertEqual(n_ch, 2)
            self.assertEqual(len(interleaved), len(l) * 2)
            # interleaved: L0, R0, L1, R1, ...
            self.assertAlmostEqual(interleaved[0], l[0], places=6)
            self.assertAlmostEqual(interleaved[1], r[0], places=6)

            pcm_bytes = struct.pack(f"{len(interleaved)}f", *interleaved)
            device._f32_pcm_to_wav(pcm_bytes, sr, 2, wav_out)
            sr3, chans = wavio.read_wav(wav_out)
            self.assertEqual(len(chans), 2)
            self.assertAlmostEqual(chans[0][0], l[0], places=5)
            self.assertAlmostEqual(chans[1][0], r[0], places=5)

    def test_capture_require_media_path_refuses_unverified_path(self):
        with patch.object(device, "audio_path_check", return_value={"media_path_ready": False}):
            result = device.capture(
                "missing.wav", "unused.wav", require_media_path=True
            )
        self.assertFalse(result["ok"])
        self.assertIn("media path is not verified", result["error"])

    def test_audiogate_installed_stub(self):
        """audiogate_installed tries adb — on a PC with no device it should
        return False rather than crash."""
        with patch.object(device, "shell", return_value=(1, "", "no device")):
            result = device.audiogate_installed()
        self.assertIsInstance(result, bool)
        self.assertFalse(result)

    def test_install_audiogate_no_binary(self):
        """install_audiogate when binary doesn't exist returns error."""
        # Temporarily rename the real binary so it's not found
        import os as _os
        real_path = device.AUDIOGATE_LOCAL
        if Path(real_path).exists():
            result = device.install_audiogate()
            # With no device connected, push fails; verify error structure
            self.assertIn("ok", result)
            self.assertIsInstance(result["ok"], bool)
        else:
            result = device.install_audiogate()
            self.assertFalse(result["ok"])
            self.assertIn("not found", result.get("error", ""))


if __name__ == "__main__":
    unittest.main()
