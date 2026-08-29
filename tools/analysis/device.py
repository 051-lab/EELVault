"""Tier 3 device orchestration — adb wrapper for the rooted OnePlus (stdlib only).

This module is the PC-side bridge to the device. It drives adb to:

    status   report device identity, root, installed RJDSP variants, which
             liveprog is active per variant, and the running engine's CPU%
    deploy   push a processor's .eel into a variant's Liveprog dir and set the
             liveprog_file preference (root required)
    cpu      sample the running engine process's CPU% over a short window
    capture  play a WAV through the device's audio pipeline (hitting RJDSP)
             and capture the processed output via audiogate (the AAudio bridge
             binary under tools/audiogate/)
    connect  discover Android wireless debugging devices via mDNS, guide
             through pairing, and connect — so you don't have to type IP,
             port, and pairing code by hand from the phone screen

Pure functions (parsers/builders) are kept side-effect free so they are unit
testable without a device; the only code that talks to adb lives in `run()`.
"""

from __future__ import annotations

import os
import re
import hashlib
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# RootlessJamesDSP variants and their application ids (see docs/on-device-verification.md).
VARIANT_PACKAGES = {
    "normal": "me.timschneeberger.rootlessjamesdsp",
    "base-debug": "me.timschneeberger.rootlessjamesdsp.rjdsp.debug",
    "debug": "me.timschneeberger.rootlessjamesdsp.debug",
    "v4a": "me.timschneeberger.rootlessjamesdsp.v4a",
}

# Processor directory names under dsp/ (each holds <name>/<name>.eel).
PROCESSORS = ("anima", "channelx", "dragon", "materialmemory", "soloconsole", "stillroom")

# Android kernel clock ticks per second (sysconf(_SC_CLK_TCK)) used to turn
# /proc/<pid>/stat utime/stime into seconds.
CLK_TCK = 100.0

# Serial targeted by adb calls when more than one device is connected.
# Set via `analyze.py device ... --serial <serial>`; None means adb picks.
TARGET_SERIAL: str | None = None


# ------------------------------------------------------- wireless connect ----

def adb_unscoped(*args: str, input: str | None = None) -> tuple[int, str, str]:
    """Run adb without TARGET_SERIAL, for daemon-wide operations."""
    return run(["adb", *args], input=input)


def _adb_mdns_services() -> list[dict]:
    """Parse `adb mdns services` output. Returns list of {serial, type, ip, port}.

    This is the preferred discovery method — it uses adb's own mDNS daemon
    instead of raw sockets (which Windows firewall often blocks). It must not
    inherit a device target because mDNS is a daemon-wide operation.
    """
    rc, out, _ = adb_unscoped("mdns", "services")
    if rc != 0:
        return []
    listed = _adb_listed_devices()
    services: list[dict] = []
    for line in out.strip().splitlines():
        parts = line.split()
        if not parts or line.lower().startswith("list of discovered mdns services"):
            continue
        entry: dict = {"raw": line}
        # Format: <serial>\t<service_type>\t<ip>:<port>
        # Or space-separated with possible extra columns.
        entry["serial"] = parts[0]
        if len(parts) >= 2:
            entry["type"] = parts[1]
        if len(parts) >= 3:
            addr = parts[2]
            if ":" in addr:
                ip, port = addr.rsplit(":", 1)
                entry["ip"] = ip
                entry["port"] = int(port)
        # adb mdns omits the model. Match its short serial to adb devices -l
        # so --select SM-S928U works even when both phones are visible.
        serial = str(entry.get("serial", ""))
        address_serial = (
            f"{entry['ip']}:{entry['port']}"
            if entry.get("ip") is not None and entry.get("port") is not None
            else None
        )
        for listed_device in listed:
            listed_serial = str(listed_device.get("serial", ""))
            if (
                listed_serial == serial
                or listed_serial.startswith(serial)
                or listed_serial == address_serial
            ):
                if listed_device.get("model"):
                    entry["model"] = listed_device["model"]
                break
        services.append(entry)
    return services


def _adb_listed_devices() -> list[dict]:
    """Parse `adb devices -l` into a list of device dicts.

    Each dict has: serial, state, model, product, wireless (bool).
    Wireless devices are those whose serial starts with 'adb-' or
    contains '._adb-tls-connect._tcp'.
    """
    devices: list[dict] = []
    rc, out, _ = adb_unscoped("devices", "-l")
    if rc != 0:
        return devices
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        dev = {"serial": parts[0], "state": parts[1]}
        for part in parts[2:]:
            if part.startswith("model:"):
                dev["model"] = part.split(":", 1)[1]
            elif part.startswith("product:"):
                dev["product"] = part.split(":", 1)[1]
        dev["wireless"] = (
            dev["serial"].startswith("adb-") or
            "._adb-tls-connect._tcp" in dev["serial"]
        )
        devices.append(dev)
    return devices


def _select_mdns_service(services: list[dict], selector: str | None = None) -> dict | None:
    """Select one connect service by serial, IP, port, or model hint.

    With multiple services and no selector, prompt once so a reconnect never
    silently targets the wrong phone.
    """
    if not services:
        return None
    if selector:
        def normalized(value: object) -> str:
            return re.sub(r"[^a-z0-9]", "", str(value).lower())

        needle = normalized(selector)
        matches = [
            service for service in services
            if needle in normalized(service.get("serial", ""))
            or needle in normalized(service.get("ip", ""))
            or needle == normalized(service.get("port", ""))
            or needle in normalized(service.get("model", ""))
        ]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            # If adb exposes exactly one service but has not yet materialized
            # its IP:port entry in `adb devices`, there is no model metadata
            # to match. It is safe to use that sole advertised service; a
            # multi-device scan still refuses to guess.
            return services[0] if selector is None and len(services) == 1 else None
        services = matches
    if len(services) == 1:
        return services[0]

    print("Multiple wireless debugging devices found:", file=sys.stderr)
    for index, service in enumerate(services, 1):
        print(
            f"  {index}. {service.get('serial', '?')} @ "
            f"{service.get('ip', '?')}:{service.get('port', '?')}"
            + (f" ({service['model']})" if service.get("model") else ""),
            file=sys.stderr,
        )
    try:
        choice = int(input("Select device number: ").strip())
    except (EOFError, ValueError):
        return None
    return services[choice - 1] if 1 <= choice <= len(services) else None


def connect_wireless(
    pair_host: str | None = None,
    pair_port: int | None = None,
    pair_code: str | None = None,
    reconnect: bool = False,
    selector: str | None = None,
    timeout: float = 4.0,
) -> dict:
    """Connect to a wireless debugging device.

    Three strategies, tried in order:

    1. **Reconnect** (--reconnect or if device already paired): use
       `adb mdns services` to find already-paired devices advertising
       _adb-tls-connect on the network. Connect via their mDNS serial.

    2. **Pair + connect** (when IP / port / code are provided): pair
       first (`adb pair`), then let adb's mDNS daemon discover the
       connect service and connect.

    3. **Interactive** (nothing provided): prompt for the pairing IP,
       port, and 6-digit code from the phone's Wireless debugging screen.

    Returns result dict with 'ok' and diagnostic fields.
    """
    result: dict = {"ok": False}

    # ---------- strategy 1: reconnect to a paired device ----------
    if reconnect or (pair_host is None and pair_port is None and pair_code is None):
        mdns = _adb_mdns_services()
        connectable = [s for s in mdns if "_adb-tls-connect._tcp" in s.get("type", "")]
        result["mdns_connect_count"] = len(connectable)
        target = _select_mdns_service(connectable, selector)

        if target:
            serial = target["serial"]
            ip = target.get("ip")
            port = target.get("port")
            print(f"Found paired device: {serial} @ {ip}:{port}", file=sys.stderr)
            print(f"Connecting ...", file=sys.stderr)
            # Prefer the IP:port pair — the short mDNS serial does not resolve
            # as a hostname on all platforms.
            rc, out, err = adb_unscoped("connect", f"{ip}:{port}")
            result["connect_rc"] = rc
            result["connect_out"] = (out + err).strip()
            print((out + err).strip(), file=sys.stderr)
            result["ok"] = rc == 0 and "connected" in (out + err).lower()
            if not result["ok"]:
                result["error"] = f"connect failed: {result['connect_out']}"
            return result

        if reconnect:
            result["error"] = "No paired wireless devices found on the network."
            print(result["error"], file=sys.stderr)
            return result

    # ---------- strategy 2/3: pair, then connect ----------
    if pair_host is None:
        pair_host = input("  Pairing IP address: ").strip()
    if pair_port is None:
        pair_port = int(input("  Pairing port: ").strip())
    if pair_code is None:
        pair_code = input("  Pairing code (6 digits): ").strip()

    result["pair_host"] = pair_host
    result["pair_port"] = pair_port
    result["pair_code"] = pair_code

    print(f"\nPairing with {pair_host}:{pair_port} ...", file=sys.stderr)
    rc, out, err = adb("pair", f"{pair_host}:{pair_port}", pair_code)
    result["pair_rc"] = rc
    result["pair_out"] = (out + err).strip()
    print((out + err).strip(), file=sys.stderr)
    if rc != 0:
        result["error"] = f"pairing failed: {result['pair_out']}"
        return result

    # After pairing, give adb's mDNS daemon a moment to discover the device.
    print("Waiting for mDNS discovery ...", file=sys.stderr)
    time.sleep(1.5)

    # Try adb mdns services first.
    mdns = _adb_mdns_services()
    connectable = [s for s in mdns if "_adb-tls-connect._tcp" in s.get("type", "")]
    result["mdns_connect_count"] = len(connectable)
    target = _select_mdns_service(connectable, selector)

    if target:
        ip, port = target.get("ip"), target.get("port")
        print(f"Discovered: {target['serial']} @ {ip}:{port}", file=sys.stderr)
        rc, out, err = adb("connect", f"{ip}:{port}")
    else:
        # Fallback: try same IP with the last known connect port from earlier session
        # or prompt interactive.
        connect_port = int(input("  Connect port (from Wireless debugging screen): ").strip())
        result["connect_port"] = connect_port
        print(f"Connecting to {pair_host}:{connect_port} ...", file=sys.stderr)
        rc, out, err = adb_unscoped("connect", f"{pair_host}:{connect_port}")

    result["connect_rc"] = rc
    result["connect_out"] = (out + err).strip()
    print((out + err).strip(), file=sys.stderr)
    result["ok"] = rc == 0 and "connected" in (out + err).lower()

    if not result["ok"]:
        result["error"] = result.get("error") or f"connect failed: {result['connect_out']}"

    return result


# ------------------------------------------------------------ pure layer ----

def parse_device_list(text: str) -> list[dict]:
    """Parse `adb devices -l` output into a list of device dicts."""
    devices: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        dev = {"serial": parts[0], "state": parts[1]}
        for part in parts[2:]:
            if part.startswith("model:"):
                dev["model"] = part.split(":", 1)[1]
            elif part.startswith("product:"):
                dev["product"] = part.split(":", 1)[1]
        devices.append(dev)
    return devices


def is_root_uid(id_text: str) -> bool:
    """True if `adb shell id` reports uid=0(root)."""
    return re.search(r"uid=0\(root\)", id_text) is not None


def parse_app_uid(dumpsys_text: str) -> int | None:
    """Extract the numeric userId from `dumpsys package <pkg>` output."""
    m = re.search(r"userId=(\d+)", dumpsys_text)
    return int(m.group(1)) if m else None


def _pref_keys(slot: int) -> tuple[str, str]:
    """Pref key names for a liveprog slot (slot 1 is unnumbered)."""
    suffix = "" if slot == 1 else str(slot)
    return f"liveprog{suffix}_file", f"liveprog{suffix}_enable"


def parse_liveprog_xml(text: str, slot: int = 1) -> dict:
    """Extract {'file', 'enable'} from a shared_prefs dsp_liveprog XML string."""
    file_key, enable_key = _pref_keys(slot)
    file_m = re.search(
        rf'<string name="{file_key}">(.*?)</string>', text, flags=re.DOTALL
    )
    enable_m = re.search(
        rf'<boolean name="{enable_key}" value="(true|false)"', text
    )
    return {
        "file": file_m.group(1) if file_m else None,
        "enable": enable_m.group(1) == "true" if enable_m else None,
    }


def set_liveprog_xml(
    text: str,
    slot: int = 1,
    file: str | None = None,
    enable: bool | None = None,
) -> str:
    """Return XML text with the slot's liveprog file/enable set.

    Existing tags are replaced in place; missing tags are inserted before
    ``</map>``. This mirrors the documented on-device edit but is done as a
    pure, testable transformation.
    """
    file_key, enable_key = _pref_keys(slot)
    out = text

    if file is not None:
        tag = f'<string name="{file_key}">{file}</string>'
        if f'name="{file_key}"' in out:
            out = re.sub(
                rf'<string name="{file_key}">.*?</string>', tag, out, flags=re.DOTALL
            )
        else:
            out = _insert_before_map(out, tag)

    if enable is not None:
        tag = f'<boolean name="{enable_key}" value="{"true" if enable else "false"}" />'
        if f'name="{enable_key}"' in out:
            out = re.sub(
                rf'<boolean name="{enable_key}" value="(true|false)"', tag, out
            )
        else:
            out = _insert_before_map(out, tag)

    return out


def _insert_before_map(xml: str, tag: str) -> str:
    if "</map>" in xml:
        indent = "    "
        return xml.replace("</map>", f"{indent}{tag}\n</map>", 1)
    # No <map> wrapper — build a minimal document around the tag.
    return f'<?xml version=\'1.0\' encoding=\'utf-8\' standalone=\'yes\' ?>\n<map>\n    {tag}\n</map>\n'


def blank_liveprog_xml() -> str:
    return (
        "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n"
        "<map>\n"
        "</map>\n"
    )


def parse_stat_ticks(stat_line: str) -> tuple[int, int] | None:
    """Return (utime, stime) in clock ticks from a /proc/<pid>/stat line."""
    head, _, rest = stat_line.partition(")")
    if not rest:
        return None
    fields = rest.split()  # fields[0] is field 3 (state)
    if len(fields) < 13:
        return None
    try:
        return int(fields[11]), int(fields[12])  # field 14 (utime), 15 (stime)
    except ValueError:
        return None


def cpu_percent_from_ticks(t0: tuple[int, int], t1: tuple[int, int], dt_seconds: float) -> float:
    """CPU% of one core from two utime/stime samples and elapsed wall time."""
    if dt_seconds <= 0:
        return 0.0
    dticks = (t1[0] + t1[1]) - (t0[0] + t0[1])
    return dticks / CLK_TCK / dt_seconds * 100.0


def liveprog_dir(package: str) -> str:
    """On-device Liveprog directory for a variant package."""
    return f"/storage/emulated/0/Android/data/{package}/files/Liveprog"


def pref_path(package: str, slot: int = 1) -> str:
    """shared_prefs path holding a variant's liveprog slot config."""
    fname = "dsp_liveprog.xml" if slot == 1 else f"dsp_liveprog{slot}.xml"
    return f"/data/data/{package}/shared_prefs/{fname}"


def engine_process_name(package: str) -> str:
    """The engine child-process name (spawned only while audio plays)."""
    return f"{package}.rjdsp.debug"


def remote_liveprog_filename(processor: str) -> str:
    """Canonical on-device filename for a vault processor."""
    return f"vault-{processor}.eel"


# ------------------------------------------------------------- shell layer ----

def run(args: list[str], input: str | None = None, timeout: int = 60) -> tuple[int, str, str]:
    """Run a command, returning (returncode, stdout, stderr).

    MSYS path conversion is disabled so /data/... device paths survive on
    Git Bash for Windows.
    """
    env = dict(os.environ)
    env["MSYS_NO_PATHCONV"] = "1"
    env["MSYS2_ARG_CONV_EXCL"] = "*"
    proc = subprocess.run(
        args, input=input, capture_output=True, text=True, timeout=timeout, env=env
    )
    return proc.returncode, proc.stdout, proc.stderr


def adb(*args: str, input: str | None = None) -> tuple[int, str, str]:
    if TARGET_SERIAL is not None:
        return run(["adb", "-s", TARGET_SERIAL, *args], input=input)
    return run(["adb", *args], input=input)


def shell(cmd: str, input: str | None = None) -> tuple[int, str, str]:
    """Run a single command string inside the device's shell."""
    return adb("shell", cmd, input=input)


def ensure_root() -> bool:
    """Make adbd run as root (restarting it if needed). Returns final root state."""
    rc, out, _ = shell("id")
    if rc == 0 and is_root_uid(out):
        return True
    adb("root")
    adb("wait-for-device")
    time.sleep(1.5)  # let adbd come back after the restart
    rc, out, _ = shell("id")
    return rc == 0 and is_root_uid(out)


def read_file(path: str) -> str | None:
    rc, out, _ = shell(f"cat {path}")
    return out if rc == 0 else None


def write_file_root(path: str, content: str, uid: int | None = None) -> bool:
    """Overwrite a file on-device as root, fixing ownership/SELinux context."""
    fix = ""
    if uid is not None:
        fix = f" && chown {uid}:{uid} {path} && restorecon {path}"
    rc, _, _ = shell(f"cat > {path}{fix}", input=content)
    return rc == 0


def app_uid(package: str) -> int | None:
    rc, out, _ = shell(f"dumpsys package {package}")
    if rc != 0:
        return None
    return parse_app_uid(out)


def engine_pid(package: str) -> int | None:
    name = engine_process_name(package)
    rc, out, _ = shell(f"pidof {name}")
    if rc == 0 and out.strip().isdigit():
        return int(out.strip())
    # Fallback: find it in the process table (names can be truncated).
    rc, out, _ = shell("ps -A -o PID,NAME")
    if rc == 0:
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and name in parts[1]:
                try:
                    return int(parts[0])
                except ValueError:
                    continue
    return None


def cpu_percent(package: str, window: float = 1.0) -> tuple[float | None, int | None]:
    """Sample the engine's CPU% over `window` seconds. Returns (cpu%, pid)."""
    pid = engine_pid(package)
    if pid is None:
        return None, None
    path = f"/proc/{pid}/stat"

    def sample() -> tuple[int, int] | None:
        rc, out, _ = shell(f"cat {path}")
        return parse_stat_ticks(out) if rc == 0 else None

    t0 = sample()
    if t0 is None:
        return None, pid
    w0 = time.monotonic()
    time.sleep(window)
    t1 = sample()
    w1 = time.monotonic()
    if t1 is None:
        return None, pid
    return cpu_percent_from_ticks(t0, t1, w1 - w0), pid


# -------------------------------------------------------------- high level ----

def status() -> dict:
    """Gather device status into a dict (all data, no formatting)."""
    report: dict = {"root": False, "devices": [], "variants": {}}

    rc, out, _ = adb("devices", "-l")
    devices = parse_device_list(out) if rc == 0 else []
    report["devices"] = devices
    report["connected"] = any(d.get("state") == "device" for d in devices)

    if not report["connected"]:
        return report

    rc, out, _ = shell("getprop ro.product.model")
    report["model"] = out.strip() if rc == 0 else None
    rc, out, _ = shell("getprop ro.build.version.release")
    report["android"] = out.strip() if rc == 0 else None
    rc, out, _ = shell("getprop ro.build.version.sdk")
    report["sdk"] = out.strip() if rc == 0 else None

    report["root"] = ensure_root()

    rc, out, _ = shell("pm list packages")
    installed = out if rc == 0 else ""
    for variant, pkg in VARIANT_PACKAGES.items():
        if f"package:{pkg}" not in installed:
            continue
        entry: dict = {"package": pkg, "slots": {}}
        if report["root"]:
            for slot in range(1, 5):
                xml = read_file(pref_path(pkg, slot))
                if xml is None:
                    continue
                prefs = parse_liveprog_xml(xml, slot)
                if prefs["file"] is None and prefs["enable"] is None:
                    continue
                entry["slots"][slot] = prefs
            entry["engine_pid"] = engine_pid(pkg)
            if entry["engine_pid"] is not None:
                entry["cpu_percent"], _ = cpu_percent(pkg)
        report["variants"][variant] = entry
    return report


def deploy(processor: str, variant: str, slot: int, enable: bool, dry_run: bool) -> dict:
    """Push a processor .eel to a variant and set its liveprog pref. Returns result."""
    pkg = VARIANT_PACKAGES[variant]
    local = f"dsp/{processor}/{processor}.eel"
    remote_dir = liveprog_dir(pkg)
    remote_file = f"{remote_dir}/{remote_liveprog_filename(processor)}"
    liveprog_ref = f"Liveprog/{remote_liveprog_filename(processor)}"
    target_pref = pref_path(pkg, slot)

    commands = [
        f"adb push {local} {remote_file}",
        f"adb shell \"cat > {target_pref} && chown <uid>:<uid> {target_pref} && restorecon {target_pref}\"",
    ]
    result = {"package": pkg, "local": local, "remote_file": remote_file,
              "liveprog_ref": liveprog_ref, "slot": slot, "enable": enable,
              "dry_run": dry_run, "commands": commands}

    if dry_run:
        return result

    rc, out, err = adb("push", local, remote_file)
    result["push_rc"] = rc
    result["push_out"] = (out + err).strip()
    if rc != 0:
        result["ok"] = False
        return result

    uid = app_uid(pkg)
    existing = read_file(target_pref)
    xml = existing if existing is not None else blank_liveprog_xml()
    xml = set_liveprog_xml(xml, slot, file=liveprog_ref, enable=enable)
    ok = write_file_root(target_pref, xml, uid=uid)
    result["ok"] = ok
    result["uid"] = uid
    if ok:
        verify = read_file(target_pref)
        result["pref_now"] = parse_liveprog_xml(verify or "", slot)
    return result


def push_liveprog_files(paths: list[Path], variant: str, dry_run: bool = False) -> dict:
    """Push EEL files to shared storage and verify each remote SHA-256."""
    package = VARIANT_PACKAGES[variant]
    remote_dir = liveprog_dir(package)
    result: dict = {"package": package, "remote_dir": remote_dir, "files": [], "ok": True}
    for source in paths:
        source = Path(source)
        if source.suffix.lower() != ".eel" or not source.is_file():
            raise ValueError(f"not an EEL file: {source}")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        remote = f"{remote_dir}/{source.name}"
        entry = {"local": str(source), "remote": remote, "sha256": digest, "verified": False}
        result["files"].append(entry)
        if dry_run:
            continue
        rc, _, err = adb("shell", "mkdir", "-p", remote_dir)
        if rc != 0:
            entry["error"] = err.strip()
            result["ok"] = False
            continue
        rc, out, err = adb("push", str(source), remote)
        if rc != 0:
            entry["error"] = (out + err).strip()
            result["ok"] = False
            continue
        rc, out, err = adb("shell", "sha256sum", remote)
        remote_digest = out.split()[0].lower() if rc == 0 and out.split() else ""
        entry["verified"] = remote_digest == digest
        if not entry["verified"]:
            entry["error"] = err.strip() or f"remote hash {remote_digest or 'unavailable'}"
            result["ok"] = False
    return result


# ------------------------------------------------------------- capture ----

AUDIOGATE_REMOTE = "/data/local/tmp/audiogate"
AUDIOGATE_LOCAL = "tools/audiogate/audiogate"


def _wav_to_f32_pcm(wav_path: str) -> tuple[list[float], int, int]:
    """Read a WAV, return (interleaved float32 samples, sr, channels).

    Uses wavio from the analysis package.
    """
    import wavio
    sr, chans = wavio.read_wav(wav_path)
    interleaved = []
    n_ch = len(chans)
    n_frames = len(chans[0])
    for i in range(n_frames):
        for c in range(n_ch):
            interleaved.append(chans[c][i])
    return interleaved, sr, n_ch


def _f32_pcm_to_wav(pcm_data: bytes, sr: int, channels: int, out_path: str) -> None:
    """Write interleaved float32 PCM bytes as a WAV file."""
    import wavio
    n_floats = len(pcm_data) // 4
    n_frames = n_floats // channels
    floats = struct.unpack(f"{n_floats}f", pcm_data)
    chans = []
    for c in range(channels):
        chans.append([floats[i * channels + c] for i in range(n_frames)])
    wavio.write_wav(out_path, sr, chans)


def audiogate_installed() -> bool:
    """Check if the audiogate binary is on the device."""
    rc, out, _ = shell(f"test -x {AUDIOGATE_REMOTE} && echo ok")
    return rc == 0 and "ok" in out


def install_audiogate() -> dict:
    """Push the audiogate binary to the device. Returns result dict."""
    result = {"local": AUDIOGATE_LOCAL, "remote": AUDIOGATE_REMOTE}
    if not Path(AUDIOGATE_LOCAL).exists():
        result["ok"] = False
        result["error"] = (
            f"audiogate binary not found at {AUDIOGATE_LOCAL}. "
            "Build it: bash tools/audiogate/build.sh"
        )
        return result
    rc, out, err = adb("push", AUDIOGATE_LOCAL, AUDIOGATE_REMOTE)
    result["push_rc"] = rc
    result["push_out"] = (out + err).strip()
    if rc != 0:
        result["ok"] = False
        result["error"] = result["push_out"]
        return result
    rc, _, _ = shell(f"chmod 755 {AUDIOGATE_REMOTE}")
    result["ok"] = rc == 0
    if not result["ok"]:
        result["error"] = "failed to chmod audiogate"
    return result


def parse_audio_flinger_effect_chains(text: str) -> dict:
    """Summarize effect-chain counts reported by AudioFlinger.

    Android dumpsys output commonly uses either ``0 Effect Chains`` or
    ``Effect Chains: 1``. A missing count is kept as unknown rather than
    interpreted as zero.
    """
    values: list[int] = []
    for pattern in (
        r"(?im)^\s*(\d+)\s+Effect\s+Chains?\b",
        r"(?im)Effect\s+Chains?\s*:\s*(\d+)\b",
    ):
        values.extend(int(value) for value in re.findall(pattern, text))
    return {
        "reported": bool(values),
        "counts": values,
        "total": sum(values) if values else None,
        "nonzero": any(value > 0 for value in values) if values else None,
    }


def parse_media_session_dump(text: str) -> dict:
    """Extract conservative media-session evidence from dumpsys output."""
    playing = bool(
        re.search(r"(?i)\bPLAYING\s*\(\s*3\s*\)", text)
        or re.search(r"(?i)\bstate\s*=\s*3\b", text)
    )
    packages = sorted(set(re.findall(
        r"(?i)(?:package(?:Name)?|pkg)\s*[=:]\s*([A-Za-z0-9_.]+)", text
    )))
    return {
        "playing": playing,
        "packages": packages,
        "reported": bool(text.strip()),
    }


def audio_path_check() -> dict:
    """Inspect media sessions and AudioFlinger without starting playback."""
    rc_effects, effects, effects_err = shell("dumpsys media.audio_flinger")
    rc_sessions, sessions, sessions_err = shell("dumpsys media_session")
    effect_info = parse_audio_flinger_effect_chains(effects if rc_effects == 0 else "")
    session_info = parse_media_session_dump(sessions if rc_sessions == 0 else "")
    return {
        "ok": rc_effects == 0 and rc_sessions == 0,
        "effects": effect_info,
        "sessions": session_info,
        "effects_error": effects_err.strip() if rc_effects else None,
        "sessions_error": sessions_err.strip() if rc_sessions else None,
        "media_path_ready": effect_info["nonzero"] is True and session_info["playing"],
    }


def capture(
    wav_path: str,
    out_wav: str,
    preset: int = 0,
    dur_s: float | None = None,
    require_media_path: bool = False,
    dry_run: bool = False,
) -> dict:
    """Play a WAV through the device and capture the processed output.

    Returns a result dict with 'ok', 'captured_path', 'peak_sample', etc.
    When dry_run=True, reports what WOULD happen without touching the device.
    """
    result = {"wav_in": wav_path, "wav_out": out_wav, "dry_run": dry_run}

    if require_media_path:
        if dry_run:
            result["audio_path"] = {"dry_run": True, "note": "would run audio_path_check()"}
        else:
            path_check = audio_path_check()
            result["audio_path"] = path_check
            if path_check.get("media_path_ready") is not True:
                result["ok"] = False
                result["error"] = (
                    "media path is not verified: start playback in a real media player "
                    "and confirm a nonzero AudioFlinger effect chain before capture"
                )
                return result

    # 1. Convert WAV to float32 interleaved PCM
    try:
        interleaved, sr, n_ch = _wav_to_f32_pcm(wav_path)
    except Exception as e:
        result["ok"] = False
        result["error"] = f"failed to read input WAV: {e}"
        return result

    result["sr"] = sr
    result["channels"] = n_ch
    dur = len(interleaved) / (sr * n_ch)
    result["dur_s"] = dur

    # 2. Write PCM to local temp file, push to device via adb push
    pcm_bytes = struct.pack(f"{len(interleaved)}f", *interleaved)
    remote_pcm_in = "/data/local/tmp/audiogate_in.pcm"
    remote_pcm_out = "/data/local/tmp/audiogate_out.pcm"

    cap_dur = dur_s if dur_s is not None else dur + 1.0
    result["commands"] = [
        f"# adb push <tempfile> {remote_pcm_in}",
        f"# => {len(pcm_bytes)} bytes of f32 PCM ({sr} Hz, {n_ch} ch, {dur:.2f}s)",
    ]
    if not audiogate_installed() and not dry_run:
        result["commands"].append("# adb push tools/audiogate/audiogate /data/local/tmp/audiogate")
        result["commands"].append("# adb shell chmod 755 /data/local/tmp/audiogate")
    result["commands"].append(
        f"# audiogate {remote_pcm_in} {remote_pcm_out}"
        f" --sr {sr} --ch {n_ch} --dur {cap_dur:.2f} --preset {preset}"
    )
    result["commands"].append(f"# adb pull {remote_pcm_out} <tempfile>")
    result["commands"].append(f"# => wrap as WAV -> {out_wav}")

    if dry_run:
        result["ok"] = True
        result["captured_path"] = "(dry run — no capture performed)"
        return result

    local_pcm = None
    local_cap = None
    try:
        # Write local temp PCM file
        with tempfile.NamedTemporaryFile(suffix=".pcm", delete=False) as tmp:
            tmp.write(pcm_bytes)
            local_pcm = tmp.name

        # Push to device
        rc, out, err = adb("push", local_pcm, remote_pcm_in)
        if rc != 0:
            result["ok"] = False
            result["error"] = f"failed to push PCM to device: {out} {err}"
            return result

        # 3. Ensure audiogate is installed
        if not audiogate_installed():
            inst = install_audiogate()
            if not inst.get("ok"):
                result["ok"] = False
                result["error"] = f"audiogate install failed: {inst.get('error')}"
                return result

        # 4. Run audiogate
        cap_dur = dur_s if dur_s is not None else dur + 1.0
        cmd = (
            f"{AUDIOGATE_REMOTE} {remote_pcm_in} {remote_pcm_out}"
            f" --sr {sr} --ch {n_ch} --dur {cap_dur:.2f} --preset {preset}"
        )
        rc, stdout, stderr = shell(cmd)
        result["audiogate_rc"] = rc
        result["audiogate_stderr"] = stderr.strip()
        if rc != 0:
            result["ok"] = False
            result["error"] = f"audiogate failed (rc={rc}): {stderr.strip()}"
            return result

        # Parse captured frame count from stderr
        frame_match = re.search(r"captured (\d+) frames", stderr)
        if frame_match:
            result["frames_captured"] = int(frame_match.group(1))

        # 5. Pull captured PCM
        with tempfile.NamedTemporaryFile(suffix=".pcm", delete=False) as tmp:
            local_cap = tmp.name
        rc, out, err = adb("pull", remote_pcm_out, local_cap)
        if rc != 0:
            result["ok"] = False
            result["error"] = f"failed to pull captured PCM: {out} {err}"
            return result
        cap_data = Path(local_cap).read_bytes()

        # 6. Wrap as WAV
        try:
            _f32_pcm_to_wav(cap_data, sr, n_ch, out_wav)
        except Exception as e:
            result["ok"] = False
            result["error"] = f"failed to write output WAV: {e}"
            return result

        result["ok"] = True
        result["captured_path"] = out_wav

        # Quick peak check
        if len(cap_data) >= len(pcm_bytes):
            n_flt = len(pcm_bytes) // 4
            peak = max(abs(v) for v in struct.unpack(f"{n_flt}f", cap_data[:len(pcm_bytes)]))
            result["peak_sample"] = peak

    finally:
        # Clean up
        if local_pcm:
            Path(local_pcm).unlink(missing_ok=True)
        if local_cap:
            Path(local_cap).unlink(missing_ok=True)
        shell(f"rm -f {remote_pcm_in} {remote_pcm_out}")

    return result
