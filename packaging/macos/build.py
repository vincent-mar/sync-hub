"""Build a relocatable Sync Hub app and downloadable macOS archives."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APP_NAME = "Sync Hub.app"
PYTHON = "python3.11"
APP_ID = "io.github.vincent-mar.sync-hub"


def command(*args, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=True, **kwargs)


def binary_arch(binary, arch):
    available = command("lipo", "-archs", binary, text=True, capture_output=True).stdout.split()
    if arch not in available:
        raise ValueError(f"{binary.name} does not contain a {arch} slice.")
    build = command("xcrun", "vtool", "-arch", arch, "-show-build", binary, text=True, capture_output=True).stdout
    field = re.search(r"\bminos\s+(\d+(?:\.\d+)*)", build)
    return tuple(map(int, field.group(1).split("."))) if field else (13, 0)


def distribution_requirements():
    for requirement in (HERE / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if requirement.strip():
            name, version = requirement.split("==")
            yield name.lower().replace("-", "_"), version


def copy_dependencies(target, args):
    if args.dependencies:
        for name, version in distribution_requirements():
            if not (args.dependencies / f"{name}-{version}.dist-info").is_dir():
                raise ValueError(f"Missing pinned dependency {name}=={version}.")
        shutil.copytree(args.dependencies, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "bin"))
    elif args.uv_cache:
        for name, version in distribution_requirements():
            matches = list(args.uv_cache.glob(f"*/{name}-{version}.dist-info"))
            if len(matches) != 1:
                raise ValueError(f"The supplied uv archive has no unique {name}=={version}.")
            shutil.copytree(matches[0].parent, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "bin"))
    else:
        command(sys.executable, "-m", "pip", "--disable-pip-version-check", "install",
                "--only-binary=:all:", "--target", target, "-r", HERE / "requirements.txt")


def bundle_python(resources, args):
    prefix = Path(sys.base_prefix)
    stdlib = Path(sysconfig.get_path("stdlib"))
    embedded = resources / "runtime"
    lib = embedded / "lib"
    scripts = embedded / "bin"
    scripts.mkdir(parents=True)
    shutil.copy2(prefix / "bin" / PYTHON, scripts / PYTHON)
    shutil.copytree(stdlib, lib / PYTHON, ignore=shutil.ignore_patterns(
        "site-packages", "__pycache__", "test", "tests", "ensurepip", "idlelib", "tkinter", "_tkinter.*",
    ))
    shared = prefix / "lib" / "libpython3.11.dylib"
    if shared.is_file():
        shutil.copy2(shared, lib / shared.name)
    site = lib / PYTHON / "site-packages"
    site.mkdir()
    copy_dependencies(site, args)
    shutil.copytree(ROOT / "synchub", site / "synchub", ignore=shutil.ignore_patterns("__pycache__"))
    # The packaged Web UI shares its assets with the offline prototype.
    prototype = site / "prototype"
    prototype.mkdir()
    for filename in ("styles.css", "folder-drag.js"):
        shutil.copy2(ROOT / "prototype" / filename, prototype / filename)
    shutil.copytree(ROOT / "prototype" / "locales", prototype / "locales")
    profiles = site / "profiles"
    profiles.mkdir()
    for filename in ("AGENTS.md", "example.json", "example-multidevice.json", "profile.schema.json"):
        shutil.copy2(ROOT / "profiles" / filename, profiles / filename)


def write_plist(directory, version, minimum):
    with (directory / "Info.plist").open("wb") as stream:
        plistlib.dump({
            "CFBundleExecutable": "SyncHub",
            "CFBundleIdentifier": APP_ID,
            "CFBundleName": "Sync Hub",
            "CFBundleDisplayName": "Sync Hub",
            "CFBundleInfoDictionaryVersion": "6.0",
            "CFBundleShortVersionString": version,
            "CFBundleVersion": version,
            "CFBundlePackageType": "APPL",
            "CFBundleDevelopmentRegion": "en",
            "LSMinimumSystemVersion": ".".join(map(str, minimum)),
            "NSHighResolutionCapable": True,
        }, stream)


def build_app(root, args):
    contents = root / APP_NAME / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    macos.mkdir(parents=True)
    resources.mkdir()
    for language in ("en", "zh-Hans"):
        shutil.copytree(HERE / f"{language}.lproj", resources / f"{language}.lproj")

    bundle_python(resources, args)
    shutil.copy2(args.rclone, macos / "rclone")
    shutil.copy2(args.rclone_license, resources / "Rclone-LICENSE.txt")
    command(
        "xcrun", "clang", "-arch", args.arch, "-mmacosx-version-min=13.0", "-fobjc-arc", "-Wall", "-Wextra",
        "-Wno-unused-parameter", "-Werror", "-framework", "Cocoa", "-framework", "WebKit",
        HERE / "SyncHub.m", "-o", macos / "SyncHub",
    )
    runtime = resources / "runtime"
    binaries = [macos / "SyncHub", macos / "rclone", runtime / "bin" / PYTHON]
    binaries.extend(file for file in runtime.rglob("*") if file.suffix in {".so", ".dylib"} and file.is_file())
    minimum = max((binary_arch(binary, args.arch) for binary in binaries), default=(13, 0))
    write_plist(contents, args.version, minimum)
    # Signing the outer bundle signs its main executable and seals the Resources.
    for binary in binaries[1:]:
        signed = subprocess.run(["codesign", "--force", "--sign", "-", str(binary)], text=True, capture_output=True)
        if signed.returncode:
            raise ValueError(f"Could not sign {binary}: {signed.stderr.strip()}")
    app = contents.parent
    command("codesign", "--force", "--sign", "-", app)
    command("codesign", "--verify", "--deep", "--strict", app)
    command(macos / "SyncHub", "--self-test")
    return app


def create_image(staging, output, work):
    options = ("-srcfolder", staging, "-volname", "Sync Hub", "-format", "UDZO")
    direct = subprocess.run(["hdiutil", "create", *(str(arg) for arg in options), str(output)], capture_output=True)
    if direct.returncode:
        output.unlink(missing_ok=True)
        # The hybrid builder can populate a file image when a host cannot attach a writable disk image.
        raw = work / "synchub-hfs.dmg"
        command("hdiutil", "makehybrid", "-hfs", "-hfs-volume-name", "Sync Hub", "-o", raw, staging)
        command("hdiutil", "convert", raw, "-format", "UDZO", "-o", output)
    command("hdiutil", "verify", output)


def checksum(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--version", default="0.3.2")
    parser.add_argument("--arch", choices=("arm64", "x86_64"), default=platform.machine())
    parser.add_argument("--rclone", type=Path, required=True)
    parser.add_argument("--rclone-license", type=Path, required=True)
    parser.add_argument("--zip-only", action="store_true")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--dependencies", type=Path, help="Directory staged by pip or uv --target")
    source.add_argument("--uv-cache", type=Path, help="Local uv archive-v0 for an offline build")
    args = parser.parse_args()
    if sys.platform != "darwin" or sys.version_info[:2] != (3, 11) or platform.machine() != args.arch:
        parser.error("Build natively on macOS with a relocatable Python 3.11 for the requested architecture.")
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        parser.error("Use a three-part numeric version.")
    if not args.rclone.is_file() or not args.rclone_license.is_file():
        parser.error("Supply Rclone and its license.")
    stem = f"Sync-Hub-{args.version}-preview-macos-{args.arch}"
    out = args.output.resolve()
    names = [APP_NAME, f"{stem}.zip", f"{stem}.sha256"]
    if not args.zip_only:
        names.append(f"{stem}.dmg")
    if any(os.path.lexists(out / name) for name in names):
        parser.error("Choose an output directory without the same build artifacts.")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".synchub-build-", dir=out) as directory:
        work = Path(directory)
        staging = work / "distribution"
        app = build_app(staging, args)

        zip_file = work / f"{stem}.zip"
        command("ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app, zip_file)
        products = [zip_file]
        if not args.zip_only:
            (staging / "Applications").symlink_to("/Applications", target_is_directory=True)
            dmg = work / f"{stem}.dmg"
            create_image(staging, dmg, work)
            products.append(dmg)
        manifest = work / f"{stem}.sha256"
        manifest.write_text("".join(f"{checksum(file)}  {file.name}\n" for file in products), encoding="utf-8")
        for product in (app, *products, manifest):
            product.rename(out / product.name)
            print(out / product.name)


if __name__ == "__main__":
    main()
