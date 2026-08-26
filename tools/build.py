#!/usr/bin/env python3
"""Build and inspect local RootlessJamesDSP APKs.

Usage from the workbench repository:

    python tools/build.py doctor
    python tools/build.py build
    python tools/build.py certs

The helper intentionally uses the local working trees and never uploads or
installs anything. Release-like APKs are built with the repository's preview
build type because local release builds are unsigned; debug builds retain the
separate debug application ids.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE = Path.home() / "Documents" / "RootlessJamesDSP"
DEFAULT_V4A = Path.home() / "Documents" / "RootlessJamesDSP-ViPER4Android"
DEFAULT_JDK = Path.home() / "jdk21" / "jdk-21.0.12.1+1"


def _windows_home_candidates(*parts: str) -> list[Path]:
    candidates = [Path.home().joinpath(*parts)]
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        candidates.append(Path(user_profile).joinpath(*parts))
    return candidates


def find_sdk(explicit: str | None = None) -> Path | None:
    values = [explicit, os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    values += [str(p) for p in _windows_home_candidates("AppData", "Local", "Android", "Sdk")]
    values += [str(Path.home() / "Android" / "Sdk")]
    for value in values:
        if value and (p := Path(value)).is_dir() and (p / "platform-tools").is_dir():
            return p
    return None


def find_java(explicit: str | None = None) -> Path | None:
    # Gradle/Kotlin in these trees is known to work with JDK 21. Prefer that
    # pinned install over a newer system JDK, which may be incompatible.
    values = [explicit, str(DEFAULT_JDK), os.environ.get("JAVA_HOME")]
    for value in values:
        if not value:
            continue
        p = Path(value)
        java = p / "bin" / ("java.exe" if os.name == "nt" else "java")
        if java.is_file():
            return p
    return None


def find_tool(sdk: Path | None, name: str, subdir: str) -> Path | None:
    if not sdk:
        return None
    direct = [sdk / subdir / name, sdk / subdir / f"{name}.exe", sdk / subdir / f"{name}.bat"]
    for candidate in direct:
        if candidate.is_file():
            return candidate
    versions = sorted((sdk / subdir).glob(f"*/{name}"))
    versions += sorted((sdk / subdir).glob(f"*/{name}.exe"))
    versions += sorted((sdk / subdir).glob(f"*/{name}.bat"))
    return versions[-1] if versions else None


def command_for(path: Path, *args: str) -> list[str]:
    if path.suffix.lower() == ".bat":
        return ["cmd.exe", "/d", "/c", str(path), *args]
    return [str(path), *args]


def run(command: list[str], cwd: Path | None = None, env: dict[str, str] | None = None,
        quiet: bool = False) -> tuple[int, str]:
    if not quiet:
        print("$ " + " ".join(str(x) for x in command))
    proc = subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True)
    output = (proc.stdout + proc.stderr).strip()
    if output and not quiet:
        print(output)
    return proc.returncode, output


def toolchain(args: argparse.Namespace) -> tuple[Path | None, Path | None, dict[str, str]]:
    sdk = find_sdk(args.android_sdk)
    java = find_java(args.java_home)
    env = dict(os.environ)
    if sdk:
        env["ANDROID_HOME"] = str(sdk)
        env["ANDROID_SDK_ROOT"] = str(sdk)
        env["PATH"] = str(sdk / "platform-tools") + os.pathsep + env.get("PATH", "")
    if java:
        env["JAVA_HOME"] = str(java)
        env["PATH"] = str(java / "bin") + os.pathsep + env.get("PATH", "")
    return sdk, java, env


def print_doctor(args: argparse.Namespace) -> int:
    sdk, java, env = toolchain(args)
    print(f"workspace: {ROOT}")
    print(f"android sdk: {sdk or 'NOT FOUND'}")
    print(f"java home: {java or 'NOT FOUND'}")
    if java:
        rc, output = run([str(java / "bin" / ("java.exe" if os.name == "nt" else "java")), "-version"], env=env)
        if output:
            print("\n".join(output.splitlines()[:3]))
        if rc != 0:
            return rc
    adb = shutil.which("adb", path=env.get("PATH"))
    print(f"adb: {adb or 'NOT FOUND'}")
    apksigner = find_tool(sdk, "apksigner", "build-tools")
    print(f"apksigner: {apksigner or 'NOT FOUND'}")
    v4a_keystore = DEFAULT_V4A / "keystore" / "debug.keystore"
    print(f"V4A preview keystore: {v4a_keystore if v4a_keystore.is_file() else 'NOT FOUND'}")
    ok = sdk is not None and java is not None and adb is not None and v4a_keystore.is_file()
    print("toolchain: ready" if ok else "toolchain: incomplete")
    return 0 if ok else 1


def gradlew(repo: Path) -> str:
    return str(repo / ("gradlew.bat" if os.name == "nt" else "gradlew"))


def preview_signing_env(repo: Path, env: dict[str, str]) -> dict[str, str]:
    """Return an environment with local preview signing enabled when needed.

    The base tree assigns its preview build to the debug signing config. The
    V4A tree deliberately requires an explicit release key for preview, so use
    its stable local debug keystore only for this development artifact. This
    does not change the repository's official release signing configuration.
    """
    if repo.name != DEFAULT_V4A.name:
        return env
    keystore = repo / "keystore" / "debug.keystore"
    if not keystore.is_file():
        print(f"error: V4A preview keystore not found: {keystore}", file=sys.stderr)
        return env
    configured = dict(env)
    configured.update({
        "RELEASE_KEYSTORE_PATH": str(keystore),
        "RELEASE_KEYSTORE_PASSWORD": "android",
        "RELEASE_KEY_ALIAS": "androiddebugkey",
        "RELEASE_KEY_PASSWORD": "android",
    })
    return configured


def build_repo(repo: Path, build_types: list[str], env: dict[str, str]) -> int:
    if not (repo / "gradlew").is_file() and not (repo / "gradlew.bat").is_file():
        print(f"error: Gradle wrapper not found: {repo}", file=sys.stderr)
        return 1
    tasks = [f":app:assembleRootlessFdroid{build_type.title()}" for build_type in build_types]
    wrapper = Path(gradlew(repo))
    command = command_for(wrapper, *tasks, "--console=plain")
    rc, _ = run(command, cwd=repo, env=preview_signing_env(repo, env))
    return rc


def apk_files(repo: Path, build_type: str, abi: str | None = None) -> list[Path]:
    root = repo / "app" / "build" / "outputs" / "apk" / "rootlessFdroid" / build_type
    paths = sorted(root.glob("*.apk"))
    if abi:
        suffix = f"-{abi}-{build_type}.apk"
        paths = [path for path in paths if path.name.endswith(suffix)]
    return paths


def artifact_info(path: Path, sdk: Path | None) -> dict[str, str]:
    data = path.read_bytes()
    info = {"file": str(path), "size": str(path.stat().st_size), "sha256": hashlib.sha256(data).hexdigest()}
    aapt = find_tool(sdk, "aapt2", "build-tools")
    if aapt:
        rc, output = run(command_for(aapt, "dump", "badging", str(path)), quiet=True)
        if rc == 0:
            for pattern, key in ((r"package: name='([^']+)'", "package"), (r"versionName='([^']+)'", "version_name"), (r"versionCode='([^']+)'", "version_code")):
                match = re.search(pattern, output)
                if match:
                    info[key] = match.group(1)
    return info


def print_artifacts(
    repos: list[Path],
    build_types: list[str],
    sdk: Path | None,
    abi: str | None = None,
) -> int:
    found = 0
    for repo in repos:
        for build_type in build_types:
            for apk in apk_files(repo, build_type, abi=abi):
                found += 1
                info = artifact_info(apk, sdk)
                print(" | ".join(f"{key}={value}" for key, value in info.items()))
    if not found:
        scope = f" for ABI {abi}" if abi else ""
        print(f"No APKs found for the requested build types{scope}.", file=sys.stderr)
        return 1
    return 0


def publish_artifacts(
    repos: list[Path],
    build_types: list[str],
    abi: str,
    destination: Path,
    overwrite: bool,
) -> int:
    """Copy selected APKs to an explicit folder without changing the builds."""
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    for repo in repos:
        for build_type in build_types:
            for source in apk_files(repo, build_type, abi=abi):
                target = destination / source.name
                if target.exists() and not overwrite:
                    print(
                        f"error: destination exists (use --overwrite to replace): {target}",
                        file=sys.stderr,
                    )
                    return 1
                shutil.copy2(source, target)
                copied += 1
                print(f"published={target} | source={source}")
    if not copied:
        print(f"No APKs found for ABI {abi}.", file=sys.stderr)
        return 1
    return 0


def print_certs(args: argparse.Namespace) -> int:
    sdk, _, env = toolchain(args)
    if not sdk:
        print("error: Android SDK not found", file=sys.stderr)
        return 1
    apksigner = find_tool(sdk, "apksigner", "build-tools")
    if not apksigner:
        print("error: apksigner not found", file=sys.stderr)
        return 1
    paths: list[Path] = []
    for repo in (Path(args.base_repo), Path(args.v4a_repo)):
        for build_type in ("preview", "debug"):
            paths.extend(apk_files(repo, build_type))
    for apk in paths:
        rc, output = run(command_for(apksigner, "verify", "--print-certs", str(apk)), env=env, quiet=True)
        print(f"certificate file={apk} rc={rc}")
        if output:
            for line in output.splitlines():
                if "certificate" in line.lower() or "signer" in line.lower() or "sha-256" in line.lower():
                    print(line)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-repo", default=str(DEFAULT_BASE))
    parser.add_argument("--v4a-repo", default=str(DEFAULT_V4A))
    parser.add_argument("--android-sdk")
    parser.add_argument("--java-home")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    build = sub.add_parser("build", help="build preview and debug APKs for both repositories")
    build.add_argument("--no-preview", action="store_true")
    build.add_argument("--no-debug", action="store_true")
    artifacts = sub.add_parser("artifacts", help="summarize existing APK outputs")
    artifacts.add_argument("--build-type", choices=["preview", "debug"], action="append")
    artifacts.add_argument("--abi", choices=["arm64-v8a", "universal", "armeabi-v7a", "x86", "x86_64"])
    publish = sub.add_parser(
        "publish",
        help="copy selected APKs to an explicit folder (default: arm64 preview)",
    )
    publish.add_argument("--destination", required=True, help="destination folder")
    publish.add_argument("--build-type", choices=["preview", "debug"], action="append")
    publish.add_argument("--abi", choices=["arm64-v8a", "universal", "armeabi-v7a", "x86", "x86_64"], default="arm64-v8a")
    publish.add_argument("--overwrite", action="store_true", help="replace existing files")
    sub.add_parser("certs", help="print signing certificate details for existing APKs")
    args = parser.parse_args(argv)

    sdk, java, env = toolchain(args)
    if args.command == "doctor":
        return print_doctor(args)
    if args.command == "artifacts":
        types = args.build_type or ["preview", "debug"]
        return print_artifacts([Path(args.base_repo), Path(args.v4a_repo)], types, sdk, abi=args.abi)
    if args.command == "publish":
        types = args.build_type or ["preview"]
        return publish_artifacts(
            [Path(args.base_repo), Path(args.v4a_repo)],
            types,
            args.abi,
            Path(args.destination),
            args.overwrite,
        )
    if args.command == "certs":
        return print_certs(args)
    if sdk is None or java is None:
        print_doctor(args)
        return 1
    types = []
    if not args.no_preview:
        types.append("preview")
    if not args.no_debug:
        types.append("debug")
    if not types:
        parser.error("at least one of preview/debug must be enabled")
    for repo in (Path(args.base_repo), Path(args.v4a_repo)):
        if not repo.is_dir():
            print(f"error: repository not found: {repo}", file=sys.stderr)
            return 1
        if build_repo(repo, types, env) != 0:
            return 1
    return print_artifacts([Path(args.base_repo), Path(args.v4a_repo)], types, sdk)


if __name__ == "__main__":
    raise SystemExit(main())
