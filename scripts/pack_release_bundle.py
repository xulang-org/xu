#!/usr/bin/env python3
"""Xu Programming Language — Cross-platform Development Environment Bundler.

Packages self-contained, production-grade SDK distribution archives for:
  - macos-arm64, macos-x64
  - linux-x64, linux-arm64, linux-loongarch64, linux-riscv64
  - windows-x64, windows-arm64
  - devkit-all (all-in-one multi-platform devkit)

Each bundle contains:
  1. bin/ (xu compiler + xu-doctor + xu-fmt + xu-doc + xu-map + xu-desktop + xu-phone + xu-setup + xu-update + xu-lsp + xu-native + xu-xacp)
  2. src/ (standard library + UI runtime host source)
  3. packages/ (optional external ecosystem drivers: redis, mysql, postgres, sqlite, etcd, etc.)
  4. include/ (C FFI header xu_native.h)
  5. editors/ (VS Code syntax & language extension vsix)
  6. examples/ (getting started examples)
  7. install.sh / install.ps1 (one-click offline & online installers)
  8. env.sh / env.ps1 (instant session environment activators)
  9. uninstall.sh / uninstall.ps1 (clean uninstallers)
 10. README.md, LICENSE, VERSION
"""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from companion_repos import (
    EXAMPLES_SKIP_NAMES,
    examples_source_root,
    package_directories,
    project_root,
    vscode_package_files,
)
from inject_offline_payload import create_offline_installer
from windows_setup_manifest import embed_invoker_manifest

REPO_ROOT = Path(__file__).resolve().parent.parent

SUPPORTED_TARGETS = [
    "macos-arm64",
    "macos-x64",
    "linux-x64",
    "linux-arm64",
    "linux-loongarch64",
    "linux-riscv64",
    "windows-x64",
    "windows-arm64",
]

def discover_sibling_tools() -> list[tuple[str, str]]:
    cmd_dir = REPO_ROOT / "src" / "cmd"
    tools = []
    if cmd_dir.is_dir():
        for d in sorted(cmd_dir.iterdir()):
            if d.is_dir() and d.name != "compile" and not d.name.startswith("."):
                tools.append((f"xu-{d.name}", f"src/cmd/{d.name}"))
    return tools or [
        ("xu-doctor", "src/cmd/doctor"),
        ("xu-fmt", "src/cmd/fmt"),
        ("xu-doc", "src/cmd/doc"),
        ("xu-map", "src/cmd/map"),
        ("xu-desktop", "src/cmd/desktop"),
        ("xu-phone", "src/cmd/phone"),
        ("xu-setup", "src/cmd/setup"),
        ("xu-update", "src/cmd/update"),
        ("xu-lsp", "src/cmd/lsp"),
        ("xu-native", "src/cmd/native"),
        ("xu-xacp", "src/cmd/xacp"),
    ]


SIBLING_TOOLS = discover_sibling_tools()


def get_host_target() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()

    if system == "darwin":
        os_name = "macos"
    elif system == "linux":
        os_name = "linux"
    elif system in ("windows", "msys", "cygwin"):
        os_name = "windows"
    else:
        os_name = "unknown"

    if machine in ("x86_64", "amd64"):
        arch_name = "x64"
    elif machine in ("arm64", "aarch64"):
        arch_name = "arm64"
    elif machine == "loongarch64":
        arch_name = "loongarch64"
    elif machine == "riscv64":
        arch_name = "riscv64"
    else:
        arch_name = machine

    return f"{os_name}-{arch_name}"


def read_version() -> str:
    version_file = REPO_ROOT / "VERSION"
    if version_file.exists():
        return version_file.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"missing release VERSION: {version_file}")


def compute_sha256(file_path: Path) -> str:
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def validate_binary(path: Path, target: str) -> None:
    """Reject placeholders and wrong-OS/ISA executables without a runner."""
    with path.open("rb") as source:
        header = source.read(64)
        if target.startswith("windows-") and header[:2] == b"MZ" and len(header) == 64:
            source.seek(struct.unpack_from("<I", header, 60)[0])
            pe = source.read(6)
            machine = {"windows-x64": 0x8664, "windows-arm64": 0xAA64}[target]
            if len(pe) == 6 and pe[:4] == b"PE\0\0" and struct.unpack_from("<H", pe, 4)[0] == machine:
                return
        elif target.startswith("linux-") and len(header) >= 20 and header[:6] == b"\x7fELF\x02\x01":
            machine = {"linux-x64": 62, "linux-arm64": 183, "linux-riscv64": 243, "linux-loongarch64": 258}[target]
            if struct.unpack_from("<H", header, 18)[0] == machine:
                return
        elif target.startswith("macos-") and len(header) >= 8 and header[:4] == b"\xcf\xfa\xed\xfe":
            cpu = {"macos-x64": 0x01000007, "macos-arm64": 0x0100000C}[target]
            if struct.unpack_from("<I", header, 4)[0] == cpu:
                return
    raise ValueError(f"Executable does not match {target}: {path}")


def build_environment() -> dict[str, str]:
    env = os.environ.copy()
    env["XUPATH"] = ""
    env["XU_STDLIB_ROOT"] = str(REPO_ROOT / "src")
    for key in ("XUOS", "XUARCH", "XU_BOOT_EXTRA", "XU_HEAP_STATS"):
        env.pop(key, None)
    return env


def ensure_compiler_built(xu_bin: Path, target: str, cache_dir: Path, build_flags: list[str] | None = None) -> None:
    if target == get_host_target():
        return
    output = cache_dir / target / ("xu.exe" if target.startswith("windows-") else "xu")
    if not output.is_file():
        output.parent.mkdir(parents=True, exist_ok=True)
        main = REPO_ROOT / "src/cmd/compile/main.xu"
        sources = [main] + [p for p in sorted(main.parent.glob("*.xu")) if p != main]
        print(f"  [cross-compile] Building xu for {target}...")
        flags = list(build_flags or [])
        result = subprocess.run([str(xu_bin), "build", *flags, *map(str, sources), "--target", target, "-o", str(output)],
                                cwd=REPO_ROOT, env=build_environment(), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        if result.returncode:
            output.unlink(missing_ok=True)
            raise RuntimeError(
                f"Failed to build xu for {target} (exit {result.returncode}):\n"
                f"{result.stdout.decode(errors='replace')}"
            )
    validate_binary(output, target)


def macos_setup_command(xu_bin: Path, target: str, output: Path) -> list[str]:
    return [sys.executable, str(REPO_ROOT / "scripts/pack_macos_ui_oneexe.py"),
            "--src", str(REPO_ROOT / "src/cmd/setup/main.xu"), "--no-webview",
            "--arch", target.removeprefix("macos-"), "--xu", str(xu_bin), "-o", str(output)]


def ensure_tool_built(xu_bin: Path, target: str, tool_name: str, src_dir: str, cache_dir: Path, build_flags: list[str] | None = None) -> Path:
    """Ensures sibling tool is built for the given target."""
    is_windows = target.startswith("windows")
    exe_suffix = ".exe" if is_windows else ""
    target_tool_name = f"{tool_name}{exe_suffix}"
    cached_tool = cache_dir / target / target_tool_name

    if cached_tool.exists() and cached_tool.stat().st_size > 0:
        validate_binary(cached_tool, target)
        return cached_tool

    cached_tool.parent.mkdir(parents=True, exist_ok=True)
    # Otherwise cross-compile with xu
    print(f"  [cross-compile] Building {tool_name} for {target}...")
    flags = list(build_flags or [])
    cmd = [
        str(xu_bin),
        "build",
        *flags,
        str(REPO_ROOT / src_dir),
        "--target",
        target,
        "-o",
        str(cached_tool),
    ]
    if tool_name == "xu-setup" and target.startswith("macos-") and sys.platform == "darwin":
        cmd = macos_setup_command(xu_bin, target, cached_tool)
    elif tool_name == "xu-setup" and target == "windows-x64":
        cross_cxx = shutil.which("x86_64-w64-mingw32-g++") or (shutil.which("g++") if os.name == "nt" else None)
        if cross_cxx:
            cmd = [sys.executable, str(REPO_ROOT / "scripts/pack_windows_ui_oneexe.py"),
                   "--src", str(REPO_ROOT / src_dir / "main.xu"), "--no-webview", "--no-publish",
                   "--xu", str(xu_bin), "-o", str(cached_tool)]
        else:
            print("    [note] mingw cross-compiler unavailable; using direct native PE compiler for xu-setup")
    run_res = subprocess.run(cmd, cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=build_environment())
    if run_res.returncode != 0:
        cached_tool.unlink(missing_ok=True)
        raise RuntimeError(
            f"Failed to build {tool_name} for {target} (exit {run_res.returncode}):\n"
            f"{run_res.stdout.decode(errors='replace')}"
        )

    # Windows may emit .exe; promote to the unsuffixed tool name.
    exe_file = Path(f"{cached_tool}.exe")
    if exe_file.exists() and not cached_tool.exists():
        shutil.move(exe_file, cached_tool)
    cached_tool.chmod(0o755)
    validate_binary(cached_tool, target)
    return cached_tool


def find_prebuilt_archive(prebuilt_dir: Path, target: str, version: str) -> Path | None:
    ext = ".zip" if target.startswith("windows-") else ".tar.gz"
    name = f"xu-v{version}-{target}{ext}"
    candidates = [
        prebuilt_dir / f"xu-sdk-product-{target}" / "dist" / "sdk-ci" / name,
        prebuilt_dir / name,
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _extract_archive_members(archive_path: Path, prefix: str, wanted: set[str]) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    if archive_path.suffix == ".zip":
        with zipfile.ZipFile(archive_path) as zf:
            for member in wanted:
                full = prefix + member
                try:
                    with zf.open(full) as src:
                        found[member] = src.read()
                except KeyError:
                    pass
    else:
        with tarfile.open(archive_path, "r:gz") as tf:
            for entry in tf:
                if not entry.isfile() or not entry.name.startswith(prefix):
                    continue
                rel = entry.name[len(prefix):]
                if rel in wanted:
                    with tf.extractfile(entry) as src:
                        if src is not None:
                            found[rel] = src.read()
    return found


def import_prebuilt_sdks(
    prebuilt_dir: Path,
    targets: list[str],
    version: str,
    cache_dir: Path,
    provenance_meta: dict | None,
    build_flags: list[str],
) -> list[str]:
    """Verify and import prebuilt native product SDK binaries into cache_dir."""
    if provenance_meta is None:
        raise ValueError("--prebuilt-sdk-dir requires --lane product with verified provenance")
    if build_flags:
        raise ValueError("--prebuilt-sdk-dir cannot be combined with custom --opt-size or --strip flags")
    if not prebuilt_dir.is_dir():
        raise FileNotFoundError(f"Prebuilt SDK directory not found: {prebuilt_dir}")

    imported: list[str] = []
    expected_closure = provenance_meta["source_closure_sha256"]
    prefix = f"xu-v{version}/"

    for target in targets:
        archive_path = find_prebuilt_archive(prebuilt_dir, target, version)
        if archive_path is None:
            continue
        is_windows = target.startswith("windows-")
        exe_suffix = ".exe" if is_windows else ""
        expected_bins = [f"xu{exe_suffix}"] + [f"{tool_name}{exe_suffix}" for tool_name, _ in SIBLING_TOOLS]
        wanted = {"bundle.json"} | {f"bin/{name}" for name in expected_bins}
        blobs = _extract_archive_members(archive_path, prefix, wanted)
        if "bundle.json" not in blobs:
            raise ValueError(f"Prebuilt archive missing bundle.json: {archive_path}")
        metadata = json.loads(blobs["bundle.json"])
        if metadata.get("lane") != "product":
            raise ValueError(f"Prebuilt SDK lane mismatch for {target}: {metadata.get('lane')!r}")
        if metadata.get("version") != version or metadata.get("target") != target:
            raise ValueError(f"Prebuilt SDK version/target mismatch for {target}: {metadata.get('version')!r}/{metadata.get('target')!r}")
        prov = metadata.get("provenance") or {}
        if prov.get("source_closure_sha256") != expected_closure:
            raise ValueError(
                f"Prebuilt SDK closure mismatch for {target}: "
                f"{prov.get('source_closure_sha256')!r} != {expected_closure!r}"
            )
        if prov.get("fixed_point_pair") not in ("gen2_gen3", "gen3_gen4"):
            raise ValueError(f"Prebuilt SDK fixed-point pair invalid for {target}: {prov.get('fixed_point_pair')!r}")

        bin_hashes = metadata.get("binaries") or {}
        target_cache = cache_dir / target
        target_cache.mkdir(parents=True, exist_ok=True)
        for name in expected_bins:
            rel = f"bin/{name}"
            if name not in bin_hashes or rel not in blobs:
                raise ValueError(f"Prebuilt SDK for {target} missing binary {name}")
            raw = blobs[rel]
            actual_sha = hashlib.sha256(raw).hexdigest()
            if actual_sha != bin_hashes[name]:
                raise ValueError(f"Prebuilt SDK SHA-256 mismatch for {target}/{name}: {actual_sha} != {bin_hashes[name]}")
            fd, tmp_name = tempfile.mkstemp(prefix=f".prebuilt-{name}-", dir=target_cache)
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(raw)
                tmp_path.chmod(0o755)
                validate_binary(tmp_path, target)
                os.replace(tmp_path, target_cache / name)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
        print(f"  [prebuilt] Verified & imported {len(expected_bins)} native binaries for {target}")
        imported.append(target)

    return imported


def sign_macos_executable(path: Path) -> None:
    if subprocess.run(
        ["codesign", "--verify", "--strict", str(path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode == 0:
        return
    subprocess.run(["codesign", "--force", "--sign", "-", str(path)], check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(path)], check=True)


def assemble_bundle_dir(target: str, stage_dir: Path, xu_bin: Path, cache_dir: Path, version: str, build_flags: list[str] | None = None):
    """Assembles all files into stage_dir for the given target."""
    is_windows = target.startswith("windows")
    bin_dir = stage_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)

    # 1. Compiler binary
    xu_target_name = "xu.exe" if is_windows else "xu"
    cached_xu = cache_dir / target / xu_target_name
    target_xu = xu_bin if target == get_host_target() else cached_xu
    if not target_xu.exists():
        target_xu = REPO_ROOT / "bin" / "platform" / target / xu_target_name
    if not target_xu.exists() and target == get_host_target():
        target_xu = xu_bin

    if not target_xu.exists():
        raise FileNotFoundError(f"Missing compiler binary for target {target}: {target_xu}")

    validate_binary(target_xu, target)
    shutil.copy2(target_xu, bin_dir / xu_target_name)
    (bin_dir / xu_target_name).chmod(0o755)

    # 2. Sibling tools (built concurrently; each writes a distinct cache path and temp dir)
    max_workers = min(4, max(1, os.cpu_count() or 2), len(SIBLING_TOOLS))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [
            (tool_name, pool.submit(ensure_tool_built, xu_bin, target, tool_name, src_dir, cache_dir, build_flags))
            for tool_name, src_dir in SIBLING_TOOLS
        ]
        built_tools = [(tool_name, future.result()) for tool_name, future in futures]
    for tool_name, built_tool in built_tools:
        dest_name = f"{tool_name}.exe" if is_windows else tool_name
        shutil.copy2(built_tool, bin_dir / dest_name)
        if is_windows and tool_name in ("xu-setup", "xu-update"):
            embed_invoker_manifest(bin_dir / dest_name)
        (bin_dir / dest_name).chmod(0o755)

    if target.startswith("macos-") and sys.platform == "darwin":
        for executable in sorted(bin_dir.iterdir()):
            sign_macos_executable(executable)

    # Keep a root entry point while storing the macOS UI host only in bin/.
    exe_suffix = ".exe" if is_windows else ""
    setup_name = f"xu-setup{exe_suffix}"
    if (bin_dir / setup_name).exists():
        root_setup = stage_dir / setup_name
        if target.startswith("macos-"):
            root_setup.write_text('#!/bin/sh\nexec "$(dirname "$0")/bin/xu-setup" "$@"\n', encoding="ascii")
        else:
            shutil.copy2(bin_dir / setup_name, root_setup)
        root_setup.chmod(0o755)


    # 3. Standard Library (src/)
    dest_src = stage_dir / "src"
    dest_src.mkdir(parents=True, exist_ok=True)
    for sub in sorted(p.name for p in (REPO_ROOT / "src").iterdir() if p.is_dir()):
        src_sub = REPO_ROOT / "src" / sub
        if src_sub.exists():
            shutil.copytree(
                src_sub,
                dest_src / sub,
                ignore=shutil.ignore_patterns("*.o", "*.a", "*.obj", "*.xulib", "*.lib", "*.so", "*.so.*", "*.dll", "*.dylib", ".DS_Store", "__pycache__"),
            )

    # 4. Drivers & Packages (packages/)
    dest_packages = stage_dir / "packages"
    packages_source = project_root("packages")
    if os.environ.get("XU_PACKAGES_ROOT") and not packages_source.is_dir():
        raise FileNotFoundError(f"XU_PACKAGES_ROOT does not exist: {packages_source}")
    if packages_source.is_dir():
        if (packages_source / "xu.xun").is_file():
            dest_packages.mkdir(parents=True, exist_ok=True)
            shutil.copy2(packages_source / "xu.xun", dest_packages / "xu.xun")
        for module in package_directories(packages_source):
            shutil.copytree(module, dest_packages / module.name,
                ignore=shutil.ignore_patterns("*.o", "*.a", "*.obj", "*.xulib", "*.lib", "*.so", "*.so.*", "*.dll", "*.dylib", ".DS_Store",
                    "__pycache__", ".git", ".pytest_cache", "docs", "reports", "notes", "tmp", "build"))

    # 5. C Native Headers (include/)
    dest_include = stage_dir / "include"
    if (REPO_ROOT / "include").exists():
        shutil.copytree(REPO_ROOT / "include", dest_include)

    # 6. Editors (VS Code)
    dest_editors = stage_dir / "editors"
    dest_editors.mkdir(parents=True, exist_ok=True)
    vscode_src = project_root("vscode")
    extension_files = vscode_package_files(vscode_src)
    if extension_files:
        dest_vscode = dest_editors / "vscode"
        dest_vscode.mkdir(parents=True, exist_ok=True)
        for source in extension_files:
            shutil.copy2(source, dest_vscode / source.name)

    # 7. Examples
    dest_examples = stage_dir / "examples"
    examples_src = examples_source_root(project_root("examples"))
    if examples_src.exists():
        common_ignore = shutil.ignore_patterns(
            "*.exe", "*.o", "*.a", "*.obj", "*.xuobj", "*.xulib",
            "*.lib", "*.so", "*.so.*", "*.dll", "*.dylib", "*.pdb",
            "test_go_bin", "test_rust_bin", "test_static_bin",
            "*.pyc", "*.pyo", "*.local.md", ".DS_Store", "__pycache__", ".pytest_cache",
        )

        def ignore_examples(directory: str, names: list[str]) -> set[str]:
            ignored = set(common_ignore(directory, names))
            if Path(directory) == examples_src:
                ignored.update(name for name in names if name in EXAMPLES_SKIP_NAMES)
            return ignored

        shutil.copytree(
            examples_src,
            dest_examples,
            ignore=ignore_examples,
        )
        # Companion checkout paths have one more parent than installed examples.
        # Rebase only the official module locator; local example assets keep
        # their existing relative paths and the source checkout stays untouched.
        for manifest in dest_examples.rglob("xu.xun"):
            relative = os.path.relpath(dest_packages, manifest.parent).replace(os.sep, "/")
            text = manifest.read_text(encoding="utf-8")
            text = re.sub(r'(?m)^(\s*"?github\.com/xulang-org/packages"?\s*:\s*)file:[^\r\n]+',
                          lambda match: match[1] + "file:" + relative, text)
            manifest.write_text(text, encoding="utf-8")

    # 8. Scripts & Metadata
    scripts_to_copy = [
        "install.sh",
        "install.ps1",
        "uninstall.sh",
        "uninstall.ps1",
        "env.sh",
        "env.ps1",
    ]
    for script_name in scripts_to_copy:
        src_path = REPO_ROOT / "scripts" / script_name
        if src_path.exists():
            shutil.copy2(src_path, stage_dir / script_name)
            if script_name.endswith(".sh"):
                (stage_dir / script_name).chmod(0o755)

    for doc_name in ["README.md", "LICENSE", "VERSION"]:
        doc_path = REPO_ROOT / doc_name
        if doc_path.exists():
            shutil.copy2(doc_path, stage_dir / doc_name)

    # Generate custom README for the bundle
    bundle_readme = stage_dir / "README.md"
    bundle_readme_content = f"""# Xu Programming Language Development Environment (v{version})

Platform: **{target}**

Xu is a fast, safe, GC-free systems programming language combining Go-style tooling, Rust-style memory safety without garbage collection, and V-style clean syntax.

## Package Contents

- **`bin/`**: Complete CLI toolchain
  - `xu`: Compiler (`xu build`, `xu run`, `xu check`, `xu test`, etc.)
  - `xu-doctor`: Platform toolchain & desktop readiness diagnosis
  - `xu-fmt`: Fast source code formatter
  - `xu-doc`: Markdown API documentation generator & HTTP server
  - `xu-map`: Visual flowchart & architecture graph generator
  - `xu-desktop`: Cross-platform desktop native app & webview packager
  - `xu-phone`: ARM64 iOS / Android application project generator
  - `xu-update`: SDK self-updater using Xu HTTP and archive libraries
  - `xu-lsp`: Language Server Protocol (LSP) daemon for IDE code completion & diagnostics
  - `xu-native`: Native C module compilation, archiving & multi-target container packaging
  - `xu-xacp`: XACP discovery and safe process launcher
- **`src/`**: Standard library source code (`#os`, `#io`, `#net`, `#crypto`, `#database/sql`, `#ui`, etc.)
- **`packages/`**: Optional external database, storage and messaging modules from the independent packages repository (when available at packaging time)
- **`include/`**: C ABI FFI headers (`xu_native.h`)
- **`editors/`**: Official Visual Studio Code extension (`xu-language-*.vsix`)
- **`examples/`**: Official hands-on example programs

## Quick Installation

### Windows:
Directly run `xu-setup.exe` in this directory (or execute `xu-setup.exe` in a terminal) to install and configure environment variables automatically.

### macOS / Linux:
Run the native installer in a terminal:
```bash
./xu-setup
```

### Instant Try (No System Modification):
- Unix: `source env.sh`
- Windows: `. .\\env.ps1`

## Verify Installation

```bash
xu --version
xu doctor
xu run examples/01_hello/main.xu
```

The compiler finds `src/` beside its own `bin/` directory. Activation also sets
`XU_STDLIB_ROOT` explicitly and preserves existing `XUPATH` entries. `XUPATH`
uses `:` on Unix and `;` on Windows, including when cross-compiling. Declare
external module identities in your application's `xu.xun` `require:` entries;
`XUPATH` does not replace those declarations. Bundled drivers are one module,
`github.com/xulang-org/packages`, whose local `file:` locator is the installed
`packages/` directory. Native FFI and desktop builds need their platform's
C/linker and UI SDK dependencies; `xu doctor` reports their availability.
External native libraries are built from their packaged sources on the target
platform; build outputs from the developer checkout are excluded from the SDK.
"""
    bundle_readme.write_text(bundle_readme_content, encoding="utf-8")


def package_tar_gz(source_dir: Path, output_file: Path, archive_root_name: str):
    """Packages directory into .tar.gz with balanced compression speed."""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output_file, "w:gz", compresslevel=6) as tar:
        tar.add(source_dir, arcname=archive_root_name)


def assemble_seed_dir(target: str, stage_dir: Path, xu_bin: Path, cache_dir: Path) -> None:
    """Populate a minimal seed stage directory containing only the target compiler binary."""
    is_windows = target.startswith("windows")
    bin_dir = stage_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    xu_target_name = "xu.exe" if is_windows else "xu"
    target_xu = xu_bin if target == get_host_target() else cache_dir / target / xu_target_name
    if not target_xu.exists():
        raise FileNotFoundError(f"Missing compiler binary for target {target}: {target_xu}")
    validate_binary(target_xu, target)
    dest_xu = bin_dir / xu_target_name
    shutil.copy2(target_xu, dest_xu)
    dest_xu.chmod(0o755)
    if target.startswith("macos-") and sys.platform == "darwin":
        sign_macos_executable(dest_xu)


def write_bundle_metadata(stage_dir: Path, target: str, lane: str, version: str, provenance_meta: dict | None) -> None:
    """Write TARGET and bundle.json for a staged SDK or compiler seed directory."""
    (stage_dir / "TARGET").write_text(target + "\n", encoding="utf-8")
    bundle_payload = {
        "schema": 1,
        "version": version,
        "target": target,
        "lane": lane,
        "binaries": {p.name: compute_sha256(p) for p in sorted((stage_dir / "bin").iterdir())},
        "files": {
            p.relative_to(stage_dir).as_posix(): compute_sha256(p)
            for p in sorted(stage_dir.rglob("*"))
            if p.is_file() and p.relative_to(stage_dir).as_posix() != "bundle.json"
        },
    }
    if provenance_meta is not None:
        bundle_payload["provenance"] = provenance_meta
    (stage_dir / "bundle.json").write_text(json.dumps(bundle_payload, indent=2) + "\n", encoding="utf-8")


def package_zip(source_dir: Path, output_file: Path, archive_root_name: str):
    """Packages directory into .zip."""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_file, "w", zipfile.ZIP_DEFLATED) as zip_f:
        for root, _, files in os.walk(source_dir):
            for file in files:
                full_path = Path(root) / file
                rel_path = full_path.relative_to(source_dir)
                zip_f.write(full_path, arcname=f"{archive_root_name}/{rel_path}")


def main():
    parser = argparse.ArgumentParser(description="Package cross-platform Xu development environment release bundles.")
    parser.add_argument("--target", choices=SUPPORTED_TARGETS + ["host"], help="Target platform to package")
    parser.add_argument("--targets", help="Comma-separated list of target platforms to package")
    parser.add_argument("--all", action="store_true", help="Package all supported platforms")
    parser.add_argument("--seeds-only", action="store_true", help="Package minimal compiler seed archives only (skip sibling tools, docs, and installers)")
    parser.add_argument("--bundle-devkit", action="store_true", help="Also build devkit-all universal archive")
    parser.add_argument("--out-dir", default="dist/release", help="Output directory for generated archives")
    parser.add_argument("--compiler", type=Path, help="Hosted compiler used to build the SDK (native host)")
    parser.add_argument("--lane", choices=("product", "oracle"), default="product", help="Evidence lane; oracle archives are CI diagnostics")
    parser.add_argument("--strip", action="store_true", help="Pass --strip when building bundled binaries")
    parser.add_argument("--opt-size", choices=("s", "z"), default=None, help="Pass --opt-size when building bundled binaries")
    parser.add_argument("--prebuilt-sdk-dir", type=Path, default=None, help="Directory of verified Stage-1 xu-sdk-product-* archives to reuse")
    args = parser.parse_args()
    build_flags: list[str] = []
    if args.opt_size:
        build_flags.append(f"--opt-size={args.opt_size}")
    if args.strip:
        build_flags.append("--strip")

    version = read_version()
    host_target = get_host_target()
    out_dir = REPO_ROOT / args.out_dir
    stage_root = REPO_ROOT / "dist" / "staging"

    xu_bin = (args.compiler or REPO_ROOT / "bin" / ("xu.exe" if host_target.startswith("windows-") else "xu")).resolve()
    if not xu_bin.exists():
        print(f"Error: {xu_bin} not found. Please build xu first (make xu).", file=sys.stderr)
        sys.exit(1)
    validate_binary(xu_bin, host_target)
    from check_release_identity import xu_cli_version
    if xu_cli_version(xu_bin) != version:
        raise ValueError(f"Compiler version does not match VERSION ({version}): {xu_bin}")
    provenance_meta = None
    if args.lane == "product":
        from verify_product_provenance import verify
        report = subprocess.run([sys.executable, str(REPO_ROOT / "scripts/check_bootstrap_xu_boundary.py"),
                                 "--strict-freeze", "--json"], cwd=REPO_ROOT,
                                capture_output=True, text=True, check=True)
        closure = json.loads(report.stdout)["source_manifest"]
        if not closure["complete"]:
            raise ValueError("Product SDK requires a complete current source closure")
        provenance = verify(xu_bin, closure["closure_sha256"])
        provenance_meta = {
            "source_closure_sha256": provenance["source_closure_sha256"],
            "seed_sha256": provenance["seed_sha256"],
            "fixed_point_pair": provenance["fixed_point_pair"],
            "host_target": host_target,
            "host_compiler_sha256": provenance["confirmed_sha256"],
        }
    else:
        sidecar = xu_bin.parent / "chain.env"
        values = dict(line.split("=", 1) for line in sidecar.read_text().splitlines() if "=" in line)
        if values.get("status") != "PASS" or values.get("lane") != "oracle" or values.get("gen4_sha256") != compute_sha256(xu_bin):
            raise ValueError("Oracle SDK requires a confirmed native oracle chain")
    # A tool cache is valid only for this compiler and this complete source tree.
    source_hash = hashlib.sha256()
    for source in sorted((REPO_ROOT / "src").rglob("*")):
        if source.is_file() and source.suffix in (".xu", ".xun", ".h", ".c", ".cc"):
            source_hash.update(source.relative_to(REPO_ROOT).as_posix().encode())
            source_hash.update(source.read_bytes())
    for name in ("pack_windows_ui_oneexe.py", "xuobj_to_coff_o.py", "ar_xu_host.py"):
        source_hash.update((REPO_ROOT / "scripts" / name).read_bytes())
    flag_key = "_".join(build_flags) if build_flags else "default"
    cache_dir = REPO_ROOT / "dist" / "tool_cache" / version / compute_sha256(xu_bin) / f"{source_hash.hexdigest()}-{flag_key}"

    targets_to_build = []
    if args.targets is not None:
        if args.all or args.target:
            parser.error("--targets cannot be combined with --all or --target")
        requested = [item.strip() for item in args.targets.split(",") if item.strip()]
        if not requested:
            parser.error("--targets requires at least one target")
        invalid = [item for item in requested if item not in SUPPORTED_TARGETS]
        if invalid:
            parser.error(f"Unsupported targets in --targets: {', '.join(invalid)}")
        targets_to_build = list(dict.fromkeys(requested))
    elif args.all:
        targets_to_build = SUPPORTED_TARGETS
    elif args.target:
        targets_to_build = [host_target if args.target == "host" else args.target]
    else:
        # Default to host target
        targets_to_build = [host_target]
    if args.seeds_only and args.bundle_devkit:
        parser.error("--seeds-only cannot be combined with --bundle-devkit")

    print("================================================================")
    print(f"Xu Development Environment Packaging (v{version})")
    print(f"Host: {host_target}")
    print(f"Targets: {', '.join(targets_to_build)}")
    print(f"Output: {out_dir}")
    print("================================================================")

    out_dir.mkdir(parents=True, exist_ok=True)
    generated_archives = []

    if args.prebuilt_sdk_dir is not None:
        import_prebuilt_sdks(
            args.prebuilt_sdk_dir.resolve(),
            targets_to_build,
            version,
            cache_dir,
            provenance_meta,
            build_flags,
        )

    missing_compilers = [
        t for t in targets_to_build
        if t != host_target and not (cache_dir / t / ("xu.exe" if t.startswith("windows-") else "xu")).is_file()
    ]
    if len(missing_compilers) > 1:
        with ThreadPoolExecutor(max_workers=min(2, len(missing_compilers))) as pool:
            futs = [pool.submit(ensure_compiler_built, xu_bin, t, cache_dir, build_flags) for t in missing_compilers]
            for fut in futs:
                fut.result()

    for target in targets_to_build:
        kind = "compiler seed archive" if args.seeds_only else "development environment bundle"
        print(f"\n[Packaging] Building {kind} for {target}...")
        stage_dir = stage_root / target / f"xu-{version}"
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        stage_dir.mkdir(parents=True, exist_ok=True)

        ensure_compiler_built(xu_bin, target, cache_dir, build_flags)
        if args.seeds_only:
            assemble_seed_dir(target, stage_dir, xu_bin, cache_dir)
        else:
            assemble_bundle_dir(target, stage_dir, xu_bin, cache_dir, version, build_flags)
        write_bundle_metadata(stage_dir, target, args.lane, version, provenance_meta)

        archive_stem = f"xu-v{version}-{target}"
        if target.startswith("windows"):
            archive_file = out_dir / f"{archive_stem}.zip"
            print(f"  [archive] Creating ZIP: {archive_file.name}...")
            package_zip(stage_dir, archive_file, f"xu-v{version}")
        else:
            archive_file = out_dir / f"{archive_stem}.tar.gz"
            print(f"  [archive] Creating TAR.GZ: {archive_file.name}...")
            package_tar_gz(stage_dir, archive_file, f"xu-v{version}")

        size_mb = archive_file.stat().st_size / (1024 * 1024)
        sha256 = compute_sha256(archive_file)
        print(f"  [ok] {archive_file.name} ({size_mb:.2f} MB) - SHA256: {sha256[:12]}...")
        generated_archives.append((archive_file, target, size_mb, sha256))

        if args.seeds_only:
            continue

        # Emit standalone installer program (e.g. xu-v0.8.8-windows-x64-setup.exe and xu-setup-windows-x64.exe)
        exe_suffix = ".exe" if target.startswith("windows") else ""
        setup_bin_name = f"xu-setup{exe_suffix}"
        stage_setup = stage_dir / "bin" / setup_bin_name
        if stage_setup.exists():
            versioned_installer = out_dir / f"xu-v{version}-{target}-setup{exe_suffix}"
            if target.startswith("macos-") and sys.platform == "darwin":
                subprocess.run(
                    [*macos_setup_command(xu_bin, target, versioned_installer.resolve()),
                     "--offline-payload", str(archive_file.resolve())],
                    cwd=REPO_ROOT, env=build_environment(), check=True,
                )
                sign_macos_executable(versioned_installer)
            else:
                create_offline_installer(stage_setup, archive_file, versioned_installer)
            inst_size = versioned_installer.stat().st_size / (1024 * 1024)
            inst_sha = compute_sha256(versioned_installer)
            print(f"  [installer] {versioned_installer.name} ({inst_size:.2f} MB) - SHA256: {inst_sha[:12]}...")
            generated_archives.append((versioned_installer, f"{target}-setup", inst_size, inst_sha))

            canonical_installer = out_dir / f"xu-setup-{target}{exe_suffix}"
            shutil.copy2(versioned_installer, canonical_installer)
            can_size = canonical_installer.stat().st_size / (1024 * 1024)
            can_sha = compute_sha256(canonical_installer)
            generated_archives.append((canonical_installer, f"{target}-setup-alias", can_size, can_sha))

        # On macOS host packaging for macos target, also generate authentic .pkg installer
        if target.startswith("macos") and platform.system().lower() == "darwin":
            pkg_file = out_dir / f"{archive_stem}.pkg"
            pkg_script = REPO_ROOT / "scripts" / "build_macos_pkg.sh"
            if pkg_script.exists():
                print(f"  [pkg] Creating macOS installer package: {pkg_file.name}...")
                subprocess.run(["bash", str(pkg_script), str(stage_dir), str(pkg_file), version],
                               cwd=REPO_ROOT, check=True)
                pkg_size = pkg_file.stat().st_size / (1024 * 1024)
                pkg_sha = compute_sha256(pkg_file)
                print(f"  [ok] {pkg_file.name} ({pkg_size:.2f} MB) - SHA256: {pkg_sha[:12]}...")
                generated_archives.append((pkg_file, f"{target}-pkg", pkg_size, pkg_sha))

    # Also build universal devkit if requested or if --all is specified
    if (args.bundle_devkit or args.all) and not args.seeds_only:
        print(f"\n[Packaging] Building universal all-in-one DevKit archive...")
        devkit_stage = stage_root / "devkit-all" / f"xu-{version}-devkit"
        if devkit_stage.exists():
            shutil.rmtree(devkit_stage)
        devkit_stage.mkdir(parents=True, exist_ok=True)

        # Use host target as base structure
        assemble_bundle_dir(host_target, devkit_stage, xu_bin, cache_dir, version)

        # Every platform needs its own compiler AND sibling tools.
        bin_platform_dir = devkit_stage / "bin" / "platform"
        for target in SUPPORTED_TARGETS:
            existing_bin = stage_root / target / f"xu-{version}" / "bin"
            if existing_bin.is_dir():
                shutil.copytree(existing_bin, bin_platform_dir / target)
                continue
            ensure_compiler_built(xu_bin, target, cache_dir)
            platform_stage = stage_root / "devkit-platforms" / target
            if platform_stage.exists():
                shutil.rmtree(platform_stage)
            assemble_bundle_dir(target, platform_stage, xu_bin, cache_dir, version)
            shutil.copytree(platform_stage / "bin", bin_platform_dir / target)
        (devkit_stage / "TARGET").write_text("devkit-all\n", encoding="utf-8")
        devkit_payload = {
            "schema": 1, "version": version, "target": "devkit-all", "lane": args.lane,
            "platforms": SUPPORTED_TARGETS,
            "files": {p.relative_to(devkit_stage).as_posix(): compute_sha256(p)
                      for p in sorted(devkit_stage.rglob("*")) if p.is_file() and p.relative_to(devkit_stage).as_posix() != "bundle.json"},
        }
        if provenance_meta is not None:
            devkit_payload["provenance"] = provenance_meta
        (devkit_stage / "bundle.json").write_text(json.dumps(devkit_payload, indent=2) + "\n", encoding="utf-8")

        devkit_archive = out_dir / f"xu-v{version}-devkit-all.tar.gz"
        print(f"  [archive] Creating TAR.GZ: {devkit_archive.name}...")
        package_tar_gz(devkit_stage, devkit_archive, f"xu-v{version}-devkit")
        size_mb = devkit_archive.stat().st_size / (1024 * 1024)
        sha256 = compute_sha256(devkit_archive)
        print(f"  [ok] {devkit_archive.name} ({size_mb:.2f} MB)")
        generated_archives.append((devkit_archive, "universal-devkit", size_mb, sha256))

    if args.seeds_only:
        print("\nAll seed packaging tasks completed successfully!")
        return

    # Write SHA256SUMS
    sha_file = out_dir / "SHA256SUMS"
    with open(sha_file, "w", encoding="utf-8") as f:
        for archive, _, _, sha in generated_archives:
            f.write(f"{sha}  {archive.name}\n")
    print(f"\n[OK] Checksums saved to: {sha_file}")

    # Generate RELEASE_MANIFEST.md
    manifest_file = out_dir / "RELEASE_MANIFEST.md"
    with open(manifest_file, "w", encoding="utf-8") as f:
        f.write(f"# Xu v{version} 跨平台开发环境安装包发布清单\n\n")
        f.write(f"> 编译器版本: v{version}\n\n")
        f.write("## 📦 发行包列表\n\n")
        f.write("| 文件名 | 适用平台 / 架构 | 体积 | SHA-256 校验和 |\n")
        f.write("|--------|----------------|------|----------------|\n")
        for archive, target, size_mb, sha in generated_archives:
            f.write(f"| `{archive.name}` | `{target}` | {size_mb:.2f} MB | `{sha[:16]}...` |\n")
        f.write("\n## 🚀 包含核心组件\n\n")
        f.write("- **核心编译器与工具链 (`bin/`)**: `xu`, `xu-setup`, `xu-doctor`, `xu-fmt`, `xu-doc`, `xu-map`, `xu-desktop`, `xu-phone`, `xu-update`, `xu-lsp`, `xu-native`, `xu-xacp`\n")
        f.write("- **官方标准库源码 (`src/`)**: 包含 `os`, `io`, `net`, `sync`, `crypto`, `database/sql`, `ui` 等完整源码\n")
        f.write("- **独立 packages 仓库的扩展模块（选装） (`packages/`)**: `redis`, `mysql`, `postgres`, `sqlite`, `clickhouse`, `mongodb`, `nats`, `mqtt`, `etcd`, `elasticsearch`, `influxdb`, `memcached`, `s3`\n")
        f.write("- **C/C++ 原生交互头文件 (`include/`)**: `xu_native.h`\n")
        f.write("- **官方 IDE 插件 (`editors/`)**: VS Code 语法高亮与语言服务扩展 (`xu-language-*.vsix`)\n")
        f.write("- **开箱即用上手示例 (`examples/`)**: 官方示例集合\n")
        f.write("- **单文件离线安装程序 (`setup`)**: 内嵌完整 SDK，自动持久化注册系统全局环境变量（Windows 注册表 Path/XU_ROOT，Unix 用户 Shell 配置）\n")
        f.write("- **跨平台脚本与兼容组件**: `install.sh`, `install.ps1`, `uninstall.sh`, `uninstall.ps1`, `env.sh`, `env.ps1`\n\n")
        f.write("## 💡 一键安装指南 (推荐使用 Setup 安装程序)\n\n")
        f.write(f"### Windows 快速安装 (推荐)\n")
        f.write(f"- **图形向导 / 命令行安装**:\n")
        f.write(f"  下载 `xu-v{version}-windows-x64-setup.exe`（或 `xu-setup-windows-x64.exe`）。\n")
        f.write(f"  - 双击运行：直接弹出自绘图形安装向导，一键完成安装并配置全局注册表 Path 与 XU_ROOT。\n")
        f.write(f"  - 控制台静默安装：\n")
        f.write(f"    ```cmd\n    xu-v{version}-windows-x64-setup.exe -y\n    ```\n\n")
        f.write(f"### macOS 快速安装 (推荐)\n")
        f.write(f"- **官方 PKG 安装包**: 下载 `xu-v{version}-macos-arm64.pkg`，双击启动 macOS 标准图形安装器。\n")
        f.write(f"- **独立免提权安装程序**: 下载 `xu-setup-macos-arm64`（或 `xu-v{version}-macos-arm64-setup`）：\n")
        f.write(f"  ```bash\n  chmod +x xu-setup-macos-arm64\n  ./xu-setup-macos-arm64 -y\n  ```\n\n")
        f.write(f"### Linux 快速安装 (推荐)\n")
        f.write(f"- **独立原生安装程序**: 下载对应架构的 `xu-setup-linux-x64`（或 `xu-setup-linux-arm64`）：\n")
        f.write(f"  ```bash\n  chmod +x xu-setup-linux-x64\n  ./xu-setup-linux-x64 -y\n  ```\n")
        f.write(f"  零依赖自动解压标准库与工具链，自动注册用户环境。\n\n")
        f.write(f"### 传统压缩包归档（手动解压与兼容模式）\n\n")
        f.write(f"#### macOS / Linux 离线解压安装\n```bash\ntar -xzf xu-v{version}-<target>.tar.gz\ncd xu-v{version}\n./xu-setup -y\n```\n\n")
        f.write(f"#### Windows 离线解压安装 (PowerShell)\n```powershell\nExpand-Archive xu-v{version}-windows-x64.zip\ncd xu-v{version}\n.\\xu-setup.exe -y\n```\n\n")
        f.write("### 在线一键安装\n- **macOS / Linux**:\n  ```bash\n  curl -fsSL https://xulang.org/install.sh | bash\n  ```\n- **Windows (PowerShell)**:\n  ```powershell\n  irm https://xulang.org/install.ps1 | iex\n  ```\n")

    print(f"[OK] Release manifest saved to: {manifest_file}")
    print("\nAll packaging tasks completed successfully!")


if __name__ == "__main__":
    main()
