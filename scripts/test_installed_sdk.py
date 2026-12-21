#!/usr/bin/env python3
"""Exercise an actual SDK archive from an unrelated, space-containing directory."""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import xml.etree.ElementTree as ET


def check_windows_invoker_manifest(binary: Path):
    """Check the SDK tool's execution level using the Windows loader."""
    if os.name != "nt":
        return
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_ulong]
    kernel.LoadLibraryExW.restype = ctypes.c_void_p
    kernel.FindResourceW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    kernel.FindResourceW.restype = ctypes.c_void_p
    kernel.SizeofResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel.SizeofResource.restype = ctypes.c_ulong
    kernel.LoadResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel.LoadResource.restype = ctypes.c_void_p
    kernel.LockResource.argtypes = [ctypes.c_void_p]
    kernel.LockResource.restype = ctypes.c_void_p
    kernel.FreeLibrary.argtypes = [ctypes.c_void_p]
    module = kernel.LoadLibraryExW(str(binary), None, 0x22)
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        resource = kernel.FindResourceW(module, 1, 24)
        if not resource:
            raise RuntimeError(f"executable has no embedded application manifest: {binary}")
        pointer = kernel.LockResource(kernel.LoadResource(module, resource))
        size = kernel.SizeofResource(module, resource)
        if not pointer or not size:
            raise ctypes.WinError(ctypes.get_last_error())
        root = ET.fromstring(ctypes.string_at(pointer, size))
        level = root.find('.//{urn:schemas-microsoft-com:asm.v3}requestedExecutionLevel')
        if level is None or level.get("level") != "asInvoker" or level.get("uiAccess") != "false":
            raise RuntimeError(f"executable does not declare current-user execution: {binary}")
    finally:
        kernel.FreeLibrary(module)


def run(args, *, cwd, env, timeout: int = 600):
    try:
        result = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        def text(value):
            return value.decode(errors="replace") if isinstance(value, bytes) else value or ""
        raise RuntimeError(f"{args}: timed out after {error.timeout}s\n"
                           f"{text(error.stdout)}\n{text(error.stderr)}") from error
    if result.returncode:
        raise RuntimeError(f"{args}: exit {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def activate(prefix, cwd, env):
    if os.name == "nt":
        # Use native PowerShell, including for installations containing spaces.
        script = cwd / "activate.ps1"
        script.write_text('param($Root)\n. "$Root\\env.ps1"\n. "$Root\\env.ps1"\n'
                          'Write-Output ("XU_ENV_JSON=" + (@{XU_ROOT=$env:XU_ROOT; '
                          'XU_STDLIB_ROOT=$env:XU_STDLIB_ROOT; XUPATH=$env:XUPATH; '
                          'PATH=$env:Path} | ConvertTo-Json -Compress))\n', encoding="utf-8")
        output = run(["pwsh", "-NoProfile", "-File", str(script), str(prefix)], cwd=cwd, env=env)
    else:
        script = 'source "$1/env.sh"; source "$1/env.sh"; "$2" -c \'import json,os; print("XU_ENV_JSON=" + json.dumps({k: os.environ[k] for k in ("XU_ROOT", "XU_STDLIB_ROOT", "XUPATH", "PATH")}))\''
        output = run(["bash", "-c", script, "sdk-activation", str(prefix), sys.executable], cwd=cwd, env=env)
    values = json.loads(next(line[len("XU_ENV_JSON="):] for line in output.splitlines() if line.startswith("XU_ENV_JSON=")))
    return env | values



def macos_input_clock(prefix: Path, project: Path, env):
    """Compare the SDK's actual mouse callback with Xu's Darwin clock domain."""
    if sys.platform != "darwin":
        return
    host = prefix / "src/ui/host"
    sdk = env.get("XU_TEST_SYSROOT") or run(["xcrun", "--show-sdk-path"], cwd=project, env=env).strip()
    runtime_source = project / "runtime_clock.xu"
    runtime_source.write_text('@main\n#time\nfn main() int {\n    println(time.instant().nanoseconds())\n    << 0\n}\n', encoding="utf-8")
    runtime_clock = project / "runtime-clock"
    run([str(prefix / "bin/xu"), "build", str(runtime_source), "-o", str(runtime_clock)], cwd=project, env=env)
    objects = []
    for name in ("xu_ui_mem.cc", "xu_pack_assets.c", "xu_pack_assets_weak.c"):
        obj = project / (name + ".o")
        compiler = "clang++" if name.endswith(".cc") else "clang"
        flags = ["-std=c++17"] if name.endswith(".cc") else []
        run(["xcrun", compiler, *flags, "-isysroot", sdk, "-I" + str(host),
             "-c", str(host / name), "-o", str(obj)], cwd=project, env=env)
        objects.append(str(obj))
    source = project / "native_input_clock.swift"
    source.write_text(r'''import AppKit
import Darwin
@main struct InputClockProbe {
    static func runtimeClock() -> Int64 {
        let process = Process(), pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: CommandLine.arguments[1])
        process.standardOutput = pipe
        try! process.run()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        precondition(process.terminationStatus == 0)
        return Int64(String(data: data, encoding: .utf8)!.trimmingCharacters(in: .whitespacesAndNewlines))!
    }
    static func monotonic() -> Int64 {
        var value = timespec()
        precondition(clock_gettime(CLOCK_MONOTONIC, &value) == 0)
        return Int64(value.tv_sec) * 1_000_000_000 + Int64(value.tv_nsec)
    }
    static func main() {
        let view = DrawCanvasView(frame: NSRect(x: 0, y: 0, width: 100, height: 100))
        view.inputEnabled = true
        var line = ""
        view.onInput = { line = $0 }
        let event = NSEvent.mouseEvent(with: .mouseMoved, location: NSPoint(x: 10, y: 20),
            modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: 0,
            context: nil, eventNumber: 0, clickCount: 0, pressure: 0)!
        let runtimeBefore = runtimeClock()
        let before = monotonic()
        view.mouseMoved(with: event)
        let after = monotonic()
        let runtimeAfter = runtimeClock()
        let stamp = Int64(line.split(separator: "\t").last!)!
        precondition(stamp >= before && stamp <= after, "native input and Xu use different clocks")
        precondition(stamp >= runtimeBefore && stamp <= runtimeAfter, "native input and installed compiler use different clocks")
        print("native-input-clock: PASS")
    }
}
''', encoding="utf-8")
    executable = project / "native-input-clock"
    run(["xcrun", "swiftc", "-D", "XU_UI_STATIC", "-sdk", sdk, "-module-cache-path", str(project / "swift-cache"),
         str(host / "macos_host.swift"), str(host / "macos_draw.swift"), str(source), *objects,
         "-lc++", "-framework", "AppKit", "-framework", "UserNotifications", "-framework", "QuartzCore",
         "-o", str(executable)], cwd=project, env=env)
    assert run([str(executable), str(runtime_clock)], cwd=project, env=env).strip() == "native-input-clock: PASS"
    print("installed-sdk: native-input-clock PASS")


def linux_application_object(xu, target, work, env):
    machine = {"linux-arm64": 183, "linux-x64": 62}.get(target)
    if machine is None:
        return
    env = env.copy()
    env.pop("XU_UI_PACK", None)
    project = work / "Linux application object"
    project.mkdir()
    (project / "main.xu").write_text('''@main
#os
fn main() {
    args := os.argv()
    println(args[1])
    println(os.getenv("XU_APP_ENTRY_PROBE"))
}
''', encoding="utf-8")
    run([xu, "build", "main.xu", "--emit-obj", "-o", "app.xuobj"], cwd=project, env=env)
    run([xu, "_elf_o", "app.xuobj", "app.o"], cwd=project, env=env)
    header = (project / "app.o").read_bytes()[:20]
    assert header[:6] == b"\x7fELF\x02\x01" and header[16:18] == b"\x01\x00", header
    assert int.from_bytes(header[18:20], "little") == machine, header
    cc = shutil.which("cc", path=env["PATH"])
    if cc:
        (project / "host.c").write_text('''#include <stdlib.h>
extern char **environ;
void xu_app_start(int argc, char **argv, char **envp, long page_size, unsigned long hwcap);
int main(int argc, char **argv) {
    if (setenv("XU_APP_ENTRY_PROBE", "C host environment", 1) != 0) return 1;
    xu_app_start(argc, argv, environ, 4096, 0);
    return 1;
}
''', encoding="utf-8")
        run([cc, "-fPIE", "-pie", "host.c", "app.o", "-o", "app"], cwd=project, env=env)
        actual = run([str(project / "app"), "argument with spaces"], cwd=project, env=env).splitlines()
        assert actual == ["argument with spaces", "C host environment"], actual
    print("installed-sdk: linux-application-object PASS")


def deflate_output(xu: str, project: Path, env):
    """Literal-heavy output must grow linearly; Python zlib is the wire oracle."""
    import random
    import zlib
    project.mkdir()
    (project / "main.xu").write_text('''@main
#compress/flate
#os
fn run() int {
    args := os.args()
    for i in 1:args.len {
        raw := os.read(args[i]+"") >>>
        encoded := flate.deflate(&raw)
        write_file(args[i]+".deflate",encoded) >>>
    }
    << 0
}
fn main() int { << run() >>> (err){ eprintln(err.msg())
    << 1 } }
''', encoding="utf-8")
    samples = [b"", b"hello hello hello", bytes(range(256))*1024,
               random.Random(1951).randbytes(262144), b"ABCD"*100000]
    paths=[]
    for i,data in enumerate(samples):
        path=project / ("payload "+str(i)+".bin")
        path.write_bytes(data)
        paths.append(path)
    program=project / ("deflate.exe" if os.name=="nt" else "deflate")
    for flags in ((), ("--no-opt",)):
        run([xu,"build","main.xu",*flags,"-o",str(program)],cwd=project,env=env)
        command=[str(program),*[str(path) for path in paths]]
        if sys.platform.startswith("linux"):
            # Bound address space for the consumer only, not the compiler.
            # The former per-byte immutable copies exceed this budget well
            # before the literal-heavy payload completes.
            import resource
            def memory_budget():
                resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
            subprocess.run(command,cwd=project,env=env,stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE,check=True,timeout=60,preexec_fn=memory_budget)
        else:
            run(command,cwd=project,env=env)
        for path,plain in zip(paths,samples):
            encoded=Path(str(path)+".deflate").read_bytes()
            assert zlib.decompress(encoded,wbits=-15)==plain,(level,path)
            assert len(encoded)<=len(plain)+((len(plain)+65534)//65535)*5+5,(level,path,len(encoded))
        assert Path(str(paths[0])+".deflate").read_bytes()==bytes([1,0,0,255,255])
        assert len(Path(str(paths[4])+".deflate").read_bytes())<5000
    print("installed-sdk: deflate-output PASS (default and --no-opt; literal-heavy, stored fallback, ring history, Python zlib oracle)")


def gpu_layout(xu: str, project: Path, env):
    """Exercise the installed layout API without a window or GPU device."""
    project.mkdir()
    (project / "gpu_layout.xu").write_text('''@main
#gpu/layout
fn rejects(format int, width int, height int, levels int, row int, offset int) bool {
    layout.texture_2d(format, width, height, levels, row, offset) >>> (err) { << true }
    << false
}
fn check() int {
    tight := layout.texture_2d(layout.RGBA8_SRGB, 3, 5, 0, 1, 1) >>>
    assert(tight.level_count() == 3 && tight.total_bytes() == 72)
    base := tight.level(0) >>>
    assert(base.width == 3 && base.height == 5 && base.row_bytes == 12)
    $copy := base
    copy.row_bytes = 99
    assert((tight.level(0) >>>).row_bytes == 12)
    transfer := layout.texture_2d(layout.RGBA8_UNORM, 3, 5, 0, 256, 512) >>>
    assert(transfer.total_bytes() == 2304)
    assert((transfer.level(1) >>>).offset == 1536)
    assert((transfer.level(2) >>>).row_pitch == 256)
    blocks := layout.texture_2d(layout.BC1_RGBA_UNORM, 3, 5, 0, 1, 1) >>>
    assert(blocks.total_bytes() == 32 && (blocks.level(0) >>>).block_rows == 2)
    largest := layout.texture_2d(layout.R8_UNORM, 9223372036854775807, 1, 1, 1, 1) >>>
    assert(largest.total_bytes() == 9223372036854775807)
    assert((layout.mip_count_2d(9223372036854775807, 1) >>>) == 63)
    assert(rejects(layout.R8_UNORM, 9223372036854775807, 1, 1, 2, 1))
    assert(rejects(layout.RGBA32_FLOAT, 9223372036854775807, 1, 1, 1, 1))
    assert(rejects(999, 1, 1, 1, 1, 1) && rejects(layout.R8_UNORM, 0, 1, 1, 1, 1))
    assert(rejects(layout.R8_UNORM, 1, 1, 2, 1, 1) && rejects(layout.R8_UNORM, 1, 1, 1, 3, 1))
    for format in 1:21 {
        info := layout.format_info(format) >>>
        assert(info.block_bytes > 0 && info.depth == (format == layout.DEPTH32_FLOAT))
    }
    println("GPU layout: 72/2304/32 bytes; checked int64; no device")
    << 0
}
fn main() int {
    << check() >>> (err) { eprintln(err.msg())
        << 1 }
}
''', encoding="utf-8")
    isolated = env | {"XU_WINDOW_BACKEND": "nonexistent", "XU_GPU_BACKEND": "nonexistent"}
    program = project / ("gpu layout.exe" if os.name == "nt" else "gpu layout")
    for flags in ((), ("--no-opt",)):
        run([xu, "build", "gpu_layout.xu", *flags, "-o", str(program)], cwd=project, env=isolated)
        assert run([str(program)], cwd=project, env=isolated).strip() == "GPU layout: 72/2304/32 bytes; checked int64; no device"
    print("installed-sdk: gpu-layout PASS (default and --no-opt; no device)")


def gpu_device_import(xu: str, project: Path, env):
    """Compile the source-backed GPU package without a GPU runtime."""
    project.mkdir()
    (project / "main.xu").write_text('''@main
#gpu
#strings
// Compile the public compute surface on every SDK target. This path is not
// executed without a real device; the runtime test below rejects unavailable backend.
fn invalid_texture_reference() bool {
    reference := gpu.TextureRef{}
    reference.validate() >>> (err){ << true }
    << false
}
fn invalid_device_reference() bool {
    reference := gpu.DeviceRef{}
    reference.validate() >>> (err){ << true }
    << false
}
fn reference_api(device &gpu.Device, pass &gpu.RenderPass, texture &gpu.Texture, sampler &gpu.Sampler, buffer &gpu.Buffer) int {
    owner := device.reference()
    owner.validate() >>>
    owner.validate_buffer(buffer.reference()) >>>
    owner.validate_texture(texture.reference()) >>>
    owner.validate_sampler(sampler.reference()) >>>
    assert(owner.same(device.reference()))
    assert(buffer.reference().size_bytes() == buffer.size_bytes())
    pass.vertex_buffer_ref(0,buffer.reference(),0) >>>
    pass.index_buffer_ref(buffer.reference(),0,gpu.INDEX32) >>>
    pass.sampler_ref(gpu.FRAGMENT,0,texture.reference(),sampler.reference()) >>>
    << 0
}
fn compute_api(device &gpu.Device) int {
    desc := gpu.ComputePipelineDesc{format: gpu.SHADER_MSL, entrypoint: "main", read_buffers: 1,
        write_buffers: 1, uniform_sizes: [16], threads_x: 64, threads_y: 1, threads_z: 1}
    code := [u8(1)]
    $pipeline := device.compute_pipeline(&desc, &code) >>>
    $buffer := device.buffer(16, gpu.BUFFER_COMPUTE_STORAGE_READ) >>>
    $output := device.buffer(16, gpu.BUFFER_COMPUTE_STORAGE_WRITE) >>>
    writes := [gpu.write_buffer(&output, false)]
    $encoder := device.command_encoder() >>>
    $pass := encoder.begin_compute(&writes) >>>
    pass.pipeline(&pipeline) >>>
    pass.read_buffer(0, &buffer) >>>
    values := [u8(0),u8(0),u8(0),u8(0),u8(0),u8(0),u8(0),u8(0),
        u8(0),u8(0),u8(0),u8(0),u8(0),u8(0),u8(0),u8(0)]
    pass.uniform(0, &values) >>>
    pass.dispatch(1, 1, 1) >>>
    pass.end() >>>
    $fence := encoder.submit() >>>
    fence.wait() >>>
    stats := device.stats() >>>
    assert(stats.compute_pass_count == 0 && stats.compute_pipeline_count == 1)
    << 0
}
fn check() int {
    assert(invalid_texture_reference() && invalid_device_reference())
    $device := gpu.open(gpu.DeviceOptions{backend: gpu.AUTO, debug: false, shader_formats: 0}) >>> (err) {
        message := err.msg()
        assert(strings.contains(&message, "GPU backend unavailable"))
        println("GPU device: source backend, explicit missing-runtime error")
        << 0
    }
    compute_api(&device) >>>
    << 1
}
fn main() int { << check() >>> (err) { eprintln(err.msg())
    << 1 } }
''', encoding="utf-8")
    isolated = env | {"XU_GPU_BACKEND": "nonexistent"}
    program = project / ("GPU device.exe" if os.name == "nt" else "GPU device")
    run([xu, "build", "main.xu", "-o", str(program)], cwd=project, env=isolated)
    assert run([str(program)], cwd=project, env=isolated).strip() == "GPU device: source backend, explicit missing-runtime error"
    print("installed-sdk: gpu-device-import PASS (compute API compile, pure-Xu #internal/platform backend)")


def window_event_data(xu: str, project: Path, env):
    """Pure portable event data must not pull in the window source backend."""
    project.mkdir()
    (project / "main.xu").write_text('@main\n#window/events\nfn main() int {\n    $event := events.empty()\n    assert(event.kind==events.EVENT_NONE && event.text=="")\n    event.kind=events.EVENT_KEY_DOWN\n    event.physical_key=events.KEY_A\n    event.logical_key=228\n    event.modifiers=events.MOD_LEFT_SHIFT | events.MOD_RIGHT_CTRL\n    event.x=12.5\n    event.text="你好🎮"\n    assert(event.physical_key==4 && event.logical_key==228 && event.modifiers==9)\n    assert(event.x==12.5 && event.text=="你好🎮")\n    event.kind=events.EVENT_INPUT_RESET\n    event.reset_reason=events.RESET_QUEUE_FULL\n    assert(event.reset_reason==1 && events.QUEUE_CAPACITY==256)\n    println("Window events: pure owned portable data")\n    << 0\n}\n', encoding="utf-8")
    isolated = env | {"XU_NATIVE_CC": str(project / "missing compiler"),
                      "XU_WINDOW_BACKEND": "nonexistent"}
    program = project / ("Window events.exe" if os.name == "nt" else "Window events")
    for flags in ((), ("--no-opt",)):
        run([xu, "build", "main.xu", *flags, "-o", str(program)], cwd=project, env=isolated)
        assert run([str(program)], cwd=project, env=isolated).strip() == "Window events: pure owned portable data"
    print("installed-sdk: window-event-data PASS (default and --no-opt; no native compiler or platform backend)")


def window_surface_import(xu: str, project: Path, env):
    """Compile window/surface APIs and verify explicit unavailable-backend handling."""
    project.mkdir()
    (project / "main.xu").write_text('''@main
#window
#window/events
#gpu
#strings
fn surface_api(target &window.Window) int {
    $device := gpu.open(gpu.DeviceOptions{backend: gpu.AUTO,debug: false,shader_formats: 0}) >>>
    $surface := device.surface(target,gpu.SurfaceOptions{present_mode: gpu.PRESENT_VSYNC}) >>>
    surface.supports_present_mode(gpu.PRESENT_VSYNC) >>>
    surface.set_present_mode(gpu.PRESENT_VSYNC) >>>
    $frame := surface.acquire() >>>
    if frame.has_image() {
        assert(frame.width()>0 && frame.height()>0)
        frame.format()
        writes := []gpu.StorageBufferWrite{}
        $compute := frame.begin_compute(&writes) >>>
        compute.end() >>>
        $pass := frame.begin_render(gpu.CLEAR,gpu.Color{r: 0.0,g: 0.0,b: 0.0,a: 1.0},gpu.no_depth()) >>>
        pass.end() >>>
        $fence := frame.present() >>>
        fence.close() >>>
    }
    frame.close() >>>
    surface.close() >>>
    << 0
}
fn check() int {
    options := window.Options{title: "SDK window",width: 64,height: 64,resizable: false,high_pixel_density: true,hidden: true}
    $target := window.open(&options) >>> (err) {
        message := err.msg()
        assert(strings.contains(&message,"window platform backend unavailable"))
        println("Window: shared source backend, explicit missing-runtime error")
        << 0
    }
    surface_api(&target) >>>
    state := target.state() >>>
    assert(state.width==64)
    target.resize(32,32) >>>
    target.show() >>>
    target.hide() >>>
    target.minimize() >>>
    target.restore() >>>
    window.pump() >>>
    event := target.poll() >>>
    if event.kind==events.EVENT_INPUT_RESET { assert(event.reset_reason>0) }
    target.pending_events() >>>
    target.key_down(events.KEY_A) >>>
    target.pointer_state() >>>
    target.start_text_input() >>>
    target.text_input_active() >>>
    target.text_input_area(0,0,32,24,4) >>>
    target.clear_text_input_area() >>>
    target.stop_text_input() >>>
    target.set_relative_pointer(false) >>>
    target.relative_pointer() >>>
    target.set_pointer_grab(false) >>>
    target.pointer_grab() >>>
    target.close() >>>
    window.live_count() >>>
    << 1
}
fn main() int { << check() >>> (err) { eprintln(err.msg())
    << 1 } }
''', encoding="utf-8")
    isolated = env | {"XU_WINDOW_BACKEND": "nonexistent"}
    program = project / ("Window surface.exe" if os.name == "nt" else "Window surface")
    run([xu, "build", "main.xu", "-o", str(program)], cwd=project, env=isolated)
    assert run([str(program)], cwd=project, env=isolated).strip() == "Window: shared source backend, explicit missing-runtime error"
    print("installed-sdk: window-surface-import PASS (input/surface API compile/shared backend/missing runtime; no GPU execution)")


def binary_floats(xu: str, project: Path, env):
    # Exercise tight byte storage and IEEE conversions without native tools.
    import random
    import struct
    project.mkdir()
    rng = random.Random(0xB17F10A7)
    patterns = [0, 1, 0x8000000000000000, 0x8000000000000001,
                0x7ff0000000000000, 0xfff0000000000000, 0x7ff0000000000001,
                0xfff0000000000001, 0x7fffffffffffffff, 0x7fefffffffffffff]
    patterns += [rng.getrandbits(64) for _ in range(128)]
    # Midpoint and its adjacent binary64 values around every binary32 exponent.
    for exponent in range(1, 255):
        a = struct.unpack('<f', struct.pack('<I', exponent << 23))[0]
        b = struct.unpack('<f', struct.pack('<I', (exponent << 23) + 1))[0]
        midpoint = struct.unpack('<Q', struct.pack('<d', (a + b) * 0.5))[0]
        patterns += [midpoint - 1, midpoint, midpoint + 1]
    for value in (2.0 ** -150, 2.0 ** -149, 2.0 ** -126, 2.0 ** 128 - 2.0 ** 103):
        word = struct.unpack('<Q', struct.pack('<d', value))[0]
        patterns += [word - 1, word, word + 1]
    expected = []
    for word in patterns:
        fraction = word & ((1 << 52) - 1)
        if (word >> 52) & 2047 == 2047 and fraction:
            result = ((word >> 32) & 0x80000000) | 0x7fc00000 | (fraction >> 29)
        else:
            try:
                value = struct.unpack('<d', struct.pack('<Q', word))[0]
                result = struct.unpack('<I', struct.pack('<f', value))[0]
            except OverflowError:
                result = ((word >> 32) & 0x80000000) | 0x7f800000
        expected.append(result)

    def literal(word):
        if word == 1 << 63:
            return '(1 << 63)'
        return str(word if word < 1 << 63 else word - (1 << 64))

    (project / 'runtime_probe.xu').write_text('''@runtime/core
pub fn failure_flag_for_acceptance() int { << gword(G_TEST_SOFT) }
''', encoding="utf-8")
    source = '''@main
#encoding/binary
#math
#testing
core #runtime/core
fn zeros(n int) []u8 { $out:=[]u8{}
    for i in 0:n { out.push(u8(73)) }
    << out }
fn rejects_write(data $&[]u8, kind int, off int) bool {
    for once in 0:1 {
        if kind==0 { binary.little_endian().put_f32(data,off,0.5) >>> (err) { << true }
        } else if kind==1 { binary.big_endian().put_f64(data,off,0.5) >>> (err) { << true }
        } else { binary.big_endian().put_u32_bytes(data,off,255) >>> (err) { << true } }
    }
    << false
}
fn rejects_read(data &[]u8, kind int, off int) bool {
    if kind==0 { binary.little_endian().get_f32(data,off) >>> (err) { << true }
    } else { binary.big_endian().get_f64(data,off) >>> (err) { << true } }
    << false
}
fn check() int {
    le:=binary.little_endian()
    be:=binary.big_endian()
    patterns:=PATTERNS
    expected:=EXPECTED
    $little:=zeros(10)
    $big:=zeros(10)
    retained:=~little
    assert(math.float64_bits(0.5)==4602678819172646912 && math.float32_bits(0.5)==1056964608)
    assert(math.float64_from_bits(4602678819172646912)+0.5==1.0)
    assert(math.float32_from_bits(1065353216)==1.0)
    assert(math.signbit(math.float64_from_bits((1<<63)|9221120237041090561)))
    assert(math.float64_bits(math.abs(-0.0))==0 && math.float64_bits(math.copysign(-0.0,1.0))==0)
    assert(math.float64_bits(math.copysign(1.0,math.float64_from_bits((1<<63)|9221120237041090561)))==((1<<63)|4607182418800017408))
    for i in 0:patterns.len {
        raw:=patterns[i]
        value:=math.float64_from_bits(raw)
        assert(math.float64_bits(value)==raw && math.float32_bits(value)==expected[i])
        assert(math.signbit(value)==(raw<0))
        assert(math.float64_bits(math.abs(value))==(raw&9223372036854775807))
        assert(math.float64_bits(math.copysign(value,-0.0))==(raw|(1<<63)))
        le.put_f64($&little,1,value) >>>
        be.put_f64($&big,1,value) >>>
        for lane in 0:8 { want:=(raw>>(lane*8))&255
            assert(int(little[1+lane])==want && int(big[8-lane])==want) }
        assert(little[0]==u8(73) && little[9]==u8(73) && big[0]==u8(73) && big[9]==u8(73))
        lv:=le.get_f64(&little,1) >>>
        bv:=be.get_f64(&big,1) >>>
        assert(math.float64_bits(lv)==raw && math.float64_bits(bv)==raw)
        le.put_f32($&little,1,value) >>>
        be.put_f32($&big,1,value) >>>
        for lane in 0:4 { want:=(expected[i]>>(lane*8))&255
            assert(int(little[1+lane])==want && int(big[4-lane])==want) }
    }
    for i in 0:retained.len { assert(retained[i]==u8(73)) }
    words:=[0,1,2147483648,2147483649,8388607,8388608,2139095040,4286578688,2139095041,4290847557]
    for raw in words {
        value:=math.float32_from_bits(raw)
        $quiet:=raw
        if (raw&2139095040)==2139095040 && (raw&8388607)!=0 { quiet=raw|4194304 }
        assert(math.float32_bits(value)==quiet)
        le.put_u32_bytes($&little,1,raw) >>>
        decoded:=le.get_f32(&little,1) >>>
        assert(math.float64_bits(decoded)==math.float64_bits(value))
    }
    le.put_u16_bytes($&little,1,65535) >>>
    signed16:=le.get_i16_bytes(&little,1) >>>
    assert(signed16==(0-1))
    be.put_i32_bytes($&big,1,0-2147483648) >>>
    signed32:=be.get_i32_bytes(&big,1) >>>
    assert(signed32==(0-2147483648))
    snapshot:=~big
    for kind in 0:3 { for off in [0-1,7,9,10,9223372036854775807] {
        assert(rejects_write($&big,kind,off))
        for i in 0:big.len { assert(big[i]==snapshot[i]) }
    } }
    for kind in 0:2 { for off in [0-1,7,9,10,9223372036854775807] { assert(rejects_read(&big,kind,off)) } }
    $empty:=[]u8{}
    assert(rejects_write($&empty,0,0) && rejects_read(&empty,1,0))
    assert(core.failure_flag_for_acceptance()==0)
    $test_state:=testing.t()
    test_state.fail()
    assert(test_state.failed() && core.failure_flag_for_acceptance()==1)
    println("Binary floats: IEEE reference, tight bytes, endian, COW and failure atomicity")
    << 0
}
fn main() int { << check() >>> (err) { eprintln(err.msg())
    << 1 } }
'''
    source = source.replace('PATTERNS', '[' + ','.join(literal(v) for v in patterns) + ']')
    source = source.replace('EXPECTED', '[' + ','.join(str(v) for v in expected) + ']')
    (project / 'main.xu').write_text(source, encoding="utf-8")
    program = project / ('binary floats.exe' if os.name == 'nt' else 'binary floats')
    isolated = env | {'XU_NATIVE_CC': str(project / 'missing C compiler'),
                      'XU_WINDOW_BACKEND': 'nonexistent'}
    for flags in ((), ('--no-opt',)):
        run([xu, 'build', 'main.xu', 'runtime_probe.xu', *flags, '-o', str(program)], cwd=project, env=isolated)
        assert run([str(program)], cwd=project, env=isolated).strip() == 'Binary floats: IEEE reference, tight bytes, endian, COW and failure atomicity'
    print(f'installed-sdk: binary-floats PASS ({len(patterns)} references; default and --no-opt; no native tools)')


def native_byte_spans(xu: str, target: str, project: Path, env):
    """Check byte-span descriptors and COW on each native installed SDK."""
    project.mkdir()
    (project / "native.json").write_text(json.dumps({"module": "sdk_bytes", "abi": "xu-c-2", "exports": [
        {"name": "copy", "params": ["u8_span", "u8_span_mut", "int"], "ret": "int"},
        {"name": "mixed", "params": ["u8_span"] + ["f64"] * 9 + ["i64_span", "bool", "i32", "u32", "u8", "u8_span_mut"], "ret": "f64"}]}), encoding="utf-8")
    (project / "native.c").write_text('''#include "xu_native.h"
xu_int XU_NATIVE_SYMBOL(xu_sdk_bytes_copy)(const xu_u8_span *src, const xu_u8_span_mut *dst, xu_int bias) {
    if (!src || !dst || src->len != dst->len || src->len < 0) return -1;
    for (xu_int i = 0; i < src->len; ++i) dst->data[i] = (unsigned char)(src->data[i] + bias);
    return src->len;
}
double XU_NATIVE_SYMBOL(xu_sdk_bytes_mixed)(const xu_u8_span *src, double a, double b, double c, double d, double e,
    double f, double g, double h, double i, const xu_i64_span *ints, _Bool flag, int narrow, unsigned int positive,
    unsigned char byte, const xu_u8_span_mut *dst) {
    if (src->len != 4 || ints->len != 1 || dst->len != 1 || !flag || narrow != -7 || positive != 4000000000u || byte != 255) return -1;
    dst->data[0] = src->data[2];
    return a + b + c + d + e + f + g + h + i + ints->data[0];
}
''', encoding="utf-8")
    (project / "xu.xun").write_text('module: main\nversion: !ver 0.1.0\nnative:\n  sdk_bytes: file:./bytes.a\n', encoding="utf-8")
    run([xu, "native", "compile", "--manifest", "native.json", "--target", target,
         "-o", "bytes.a", "native.c"], cwd=project, env=env)
    (project / "main.xu").write_text('''@main
#sdk_bytes
struct Bytes { guard int
 data []u8
 tail u8 }
fn main() int {
    source := Bytes{guard: 91,data: [u8(0),u8(127),u8(128),u8(255)],tail: u8(17)}
    $output := [u8(73),u8(73),u8(73),u8(73)]
    snapshot := ~output
    assert(sdk_bytes.copy(&source.data,$&output,129)==4)
    assert(output[0]==u8(129) && output[1]==u8(0) && output[2]==u8(1) && output[3]==u8(128))
    assert(snapshot[0]==u8(73) && snapshot[3]==u8(73) && source.data[3]==u8(255))
    $holder := Bytes{guard: 123,data: [u8(73),u8(73),u8(73),u8(73)],tail: u8(19)}
    retained := ~holder
    assert(sdk_bytes.copy(&source.data,$&holder.data,129)==4)
    assert(holder.data[0]==u8(129) && holder.data[3]==u8(128) && retained.data[0]==u8(73))
    assert(holder.guard==123 && holder.tail==u8(19) && source.guard==91 && source.tail==u8(17))
    empty := []u8{}
    $destination := []u8{}
    assert(sdk_bytes.copy(&empty,$&destination,0)==0)
    ints := [10]
    $mixed_output := [u8(73)]
    mixed_snapshot := ~mixed_output
    result := sdk_bytes.mixed(&source.data,1.0,2.0,3.0,4.0,5.0,6.0,7.0,8.0,9.0,&ints,true,i32(-7),u32(4000000000),u8(255),$&mixed_output)
    assert(result==55.0 && mixed_output[0]==u8(128) && mixed_snapshot[0]==u8(73))
    println("Native byte spans: packed bytes, borrowed fields, COW and empty views; mixed scalar ABI")
    << 0
}
''', encoding="utf-8")
    program = project / ("native bytes.exe" if os.name == "nt" else "native bytes")
    for flags in ((), ("--no-opt",)):
        run([xu, "build", "main.xu", *flags, "-o", str(program)], cwd=project, env=env)
        assert run([str(program)], cwd=project, env=env).strip() == "Native byte spans: packed bytes, borrowed fields, COW and empty views; mixed scalar ABI"
    print("installed-sdk: native-byte-spans PASS (default and --no-opt)")


def smoke(archive: Path | None, work: Path, native_setup: bool = False, installer: Path | None = None):
    prefix = work / "installed Xu SDK"
    project = work / "user project with spaces"
    project.mkdir()
    extra = work / "custom package search root"
    (extra / "sdk_probe").mkdir(parents=True)
    (extra / "sdk_probe/mod.xu").write_text('@sdk_probe\npub fn answer() int { << 42 }\n', encoding="utf-8")
    env = dict(os.environ)
    for key in ("XU_ROOT", "XU_STDLIB_ROOT", "XUOS", "XUARCH", "XU_PACKAGES_ROOT", "XU_VSCODE_ROOT", "XU_BOOT_EXTRA"):
        env.pop(key, None)
    env.update(XU_SKIP_EDITOR_INSTALL="1", XUPATH=str(extra), XU_CACHE=str(work / "package cache"))

    if installer:
        check_windows_invoker_manifest(installer)
        run([str(installer), "--prefix", str(prefix), "--yes", "--no-modify-path"], cwd=project, env=env)
        manifest_file = prefix / "bundle.json"
        manifest = json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.is_file() else {"version": "", "target": "host", "lane": "product"}
    else:
        assert archive is not None, "archive must be provided when installer is None"
        extract = work / "unpacked SDK"
        extract.mkdir()
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as source:
                source.extractall(extract)
        else:
            with tarfile.open(archive) as source:
                source.extractall(extract, filter="data")
        bundle, = (p for p in extract.iterdir() if p.is_dir())
        manifest = json.loads((bundle / "bundle.json").read_text(encoding="utf-8"))
        for script_name in ("install.ps1", "install.sh", "uninstall.ps1", "uninstall.sh"):
            script_path = bundle / script_name
            if script_path.is_file():
                script_path.read_bytes().decode("ascii")
        if os.name == "nt":
            for setup in (bundle / "xu-setup.exe", bundle / "bin/xu-setup.exe"):
                check_windows_invoker_manifest(setup)
        if native_setup:
            setup = bundle / ("xu-setup.exe" if os.name == "nt" else "xu-setup")
            run([str(setup), "--prefix", str(prefix), "--yes", "--no-modify-path"], cwd=project, env=env)
        elif os.name == "nt":
            run(["pwsh", "-NoProfile", "-File", str(bundle / "install.ps1"), "-Prefix", str(prefix), "-NoModifyPath"], cwd=project, env=env)
        else:
            run(["bash", str(bundle / "install.sh"), "--prefix", str(prefix), "--no-modify-path", "--yes"], cwd=project, env=env)
    if os.name == "nt":
        check_windows_invoker_manifest(prefix / "bin/xu-update.exe")
    active = activate(prefix, project, env)
    entries = active["XUPATH"].split(os.pathsep)
    assert entries.count(str(extra)) == 1, entries
    assert entries.count(str(prefix / "src")) == 1, entries
    assert active["PATH"].split(os.pathsep).count(str(prefix / "bin")) == 1
    xu = shutil.which("xu", path=active["PATH"])
    assert xu and Path(xu).parent == prefix / "bin", xu
    assert manifest["version"] in run([xu, "--version"], cwd=project, env=active)
    if manifest["target"] == "linux-x64":
        compiler_wasm = work / "xu.wasm"
        run([xu, "build", str(prefix / "src/cmd/compile"), "--target", "wasm32-wasi",
             "-o", str(compiler_wasm)], cwd=project, env=active)
        with compiler_wasm.open("rb") as module:
            assert module.read(8) == b"\x00asm\x01\x00\x00\x00"
    (project / "main.xu").write_text('''@main
#strings
#sdk_probe
fn main() int {
    word := "installed"
    println(strings.to_upper(&word))
    println(sdk_probe.answer())
    << 0
}
''', encoding="utf-8")
    (project / "xu.xun").write_text('module: main\nversion: !ver 0.1.0\nrequire:\n  sdk_probe: file:../custom package search root\n', encoding="utf-8")
    assert run([xu, "run", "main.xu"], cwd=project, env=active).splitlines() == ["INSTALLED", "42"]
    program = project / ("user program.exe" if os.name == "nt" else "user program")
    run([xu, "build", "main.xu", "-o", str(program)], cwd=project, env=active)
    assert run([str(program)], cwd=project, env=active).splitlines() == ["INSTALLED", "42"]
    # Values of CLI options must not become dependency policy flags. This
    # project has a real dependency but deliberately no existing lock entry.
    policy_project = work / "output named like a policy flag"
    policy_project.mkdir()
    (policy_project / "main.xu").write_text('@main\n#sdk_probe\nfn main() int { println(sdk_probe.answer())\n    << 0 }\n', encoding="utf-8")
    (policy_project / "xu.xun").write_text('module: main\nversion: !ver 0.1.0\nrequire:\n  sdk_probe: file:../custom package search root\n', encoding="utf-8")
    run([xu, "build", "main.xu", "-o", "--frozen"], cwd=policy_project, env=active)
    policy_program = policy_project / ("--frozen.exe" if os.name == "nt" else "--frozen")
    assert run([str(policy_program)], cwd=policy_project, env=active).strip() == "42"
    # Executable-relative stdlib discovery must work without activation.
    clean = active.copy()
    clean.pop("XU_STDLIB_ROOT", None)
    clean.pop("XU_ROOT", None)
    assert run([xu, "run", "main.xu"], cwd=project, env=clean).splitlines() == ["INSTALLED", "42"]
    binary_floats(xu, work / "binary floats project", clean)
    deflate_output(xu, work / "DEFLATE output project", clean)
    gpu_layout(xu, work / "GPU layout project", clean)
    window_event_data(xu, work / "Window event data project", clean)
    gpu_device_import(xu, work / "GPU device project", clean)
    window_surface_import(xu, work / "Window surface project", clean)
    native_byte_spans(xu, manifest["target"], work / "native byte spans", clean)
    # SDK root discovery is independent of external GUI toolchain availability.
    # Doctor may report missing GTK/Swift/MinGW here, but must locate this SDK
    # before probing those host dependencies. Exercise direct PATH and CLI use.
    # Windows CreateProcess does not use the supplied child environment for
    # bare-command lookup. Resolve the activated PATH explicitly on every OS.
    path_doctor = shutil.which("xu-doctor", path=clean["PATH"])
    assert path_doctor and Path(path_doctor).resolve().parent == (prefix / "bin").resolve(), path_doctor
    for command in ([xu, "doctor"], [path_doctor]):
        doctor = subprocess.run([*command, "--target", manifest["target"]], cwd=project,
                                env=clean, text=True, capture_output=True, timeout=90)
        match = re.search(r"(?m)^  \[ok\]\s+Xu SDK root\s+(.+)$", doctor.stdout)
        assert match, (doctor.returncode, doctor.stdout, doctor.stderr)
        assert Path(match.group(1).strip()).resolve() == prefix.resolve(), doctor.stdout
    macos_input_clock(prefix, project, clean)
    linux_application_object(xu, manifest["target"], work, clean)
    # Exercise the actual desktop entry and sibling Doctor invocation. The small
    # project deliberately has no icon, so it stops before external GUI builds.
    desktop = subprocess.run([xu, "build", str(project), "--desktop", "--no-webview",
                              "--target", manifest["target"]], cwd=project,
                             env=clean, text=True, capture_output=True, timeout=90)
    match = re.search(r"(?m)^  \[ok\]\s+Xu SDK root\s+(.+)$", desktop.stdout)
    assert match, (desktop.returncode, desktop.stdout, desktop.stderr)
    assert Path(match.group(1).strip()).resolve() == prefix.resolve(), desktop.stdout
    stale = work / "stale checkout"
    (stale / "src/ui/host").mkdir(parents=True)
    for marker in ("macos_host.swift", "xu_content_abi.h"):
        (stale / "src/ui/host" / marker).write_text("", encoding="utf-8")
    doctor = subprocess.run([xu, "doctor", "--target", manifest["target"]], cwd=project,
                            env=clean | {"XU_ROOT": str(stale)}, text=True, capture_output=True, timeout=90)
    match = re.search(r"(?m)^  \[ok\]\s+Xu SDK root\s+(.+)$", doctor.stdout)
    assert match and Path(match.group(1).strip()).resolve() == prefix.resolve(), doctor.stdout
    # PATH lookup finds the compiler and its sibling tools from outside the SDK.
    run([xu, "fmt", "main.xu"], cwd=project, env=active)
    (project / "exit.xu").write_text('@main\nfn main() int { << 7 }\n', encoding="utf-8")
    child = subprocess.run([xu, "run", "exit.xu"], cwd=project, env=active, capture_output=True, text=True, timeout=90)
    assert child.returncode == 7, (child.returncode, child.stderr)
    (project / "args.xu").write_text('@main\n#os\nfn main() int {\n    args := os.argv()\n    println(args[1])\n    println(args[2])\n    << 0\n}\n', encoding="utf-8")
    for arguments in (["argument with spaces", 'quote"value\\'], ["", ""], ['space and \\', 'two\\\\"quotes']):
        actual = run([xu, "run", "args.xu", "--", *arguments], cwd=project, env=active).splitlines()
        assert actual == arguments, (arguments, actual)
    arguments = ["--no-opt", "--release"]
    actual = run([xu, "run", "args.xu", "--no-opt", "--", *arguments], cwd=project, env=active).splitlines()
    assert actual == arguments, (arguments, actual)
    for command in ("build", "run", "test"):
        for level in range(4):
            obsolete = subprocess.run([xu, command, "args.xu", f"-O{level}"], cwd=project,
                                      env=active, capture_output=True, text=True, timeout=15)
            assert obsolete.returncode == 1 and "unsupported" in obsolete.stderr, obsolete
    # Exercise optimized compilation and child execution in the installed CLI.
    # All input is created in the user's temporary project, independent of tests/.
    (project / "loop.xu").write_text('@main\nfn main() int {\n    $total := 0\n    $i := 0\n    while i < 32768 {\n        total = total + i\n        i = i + 1\n    }\n    println(total)\n    << 0\n}\n', encoding="utf-8")
    (project / "test.loop.xu").write_text('@main\nfn test_loop() {\n    $total := 0\n    $i := 0\n    while i < 32768 {\n        total = total + i\n        i = i + 1\n    }\n    println(total)\n}\n', encoding="utf-8")
    for flags in ((), ("--no-opt",)):
        run([xu, "build", "loop.xu", *flags, "-o", str(program)], cwd=project, env=active)
        assert run([str(program)], cwd=project, env=active).strip() == "536854528"
        assert run([xu, "run", "loop.xu", *flags], cwd=project, env=active).strip() == "536854528"
        tested = run([xu, "test", "test.loop.xu", *flags], cwd=project, env=active)
        assert "536854528" in tested and "ok (all tests passed)" in tested, tested
    # Native map adapters must preserve the coroutine context when calling
    # ordinary Xu hashing and growth policy functions with entry stack guards.
    (project / "map_worker.xu").write_text('''@main
fn worker(done chan int) {
    $integers := map[int]int{}
    $names := map[string]int{}
    for i in 0:128 {
        integers[i] = i * 3
        names[str(i)] = i * 5
    }
    $total := 0
    for i in 0:128 {
        total += integers[i]
        total += names[str(i)]
    }
    done <- total
}
fn main() {
    done := chan int{cap: 1}
    xu worker(done)
    println(<-done)
}
''', encoding="utf-8")
    for flags in ((), ("--no-opt",)):
        run([xu, "build", "map_worker.xu", *flags, "-o", str(program)], cwd=project, env=active)
        assert run([str(program)], cwd=project, env=active).strip() == "65024"
    # Verify shared calls, mutable methods, function values and mutation on
    # error paths without corrupting adjacent packed records.
    (project / "borrow_record.xu").write_text('''@main
#errors
struct Record { value int
 guard int
 label string }
fn read(r &Record) int { << r.value + r.guard + r.label.len }
fn change(r $&Record) int { r.value += 11
 r.label = "new" + "-field"
 << 0 }
fn (r $&Record) bump() int { r.value += 7
 << r.value }
fn fail_after_change(r $&Record) int { r.value += 3
 >> errors.new("expected") }
struct Packed { a i32
 b i32
 c u8 }
fn (p $&Packed) bump() int { p.a += i32(2)
 p.c += u8(1)
 << int(p.a) + int(p.b) + int(p.c) }
struct@ Mutator { fn change($&Record) int }
struct Worker { n int }
fn (w Worker) change(r $&Record) int { << change(r) }
struct Tiny { a u8
 b u8 }
fn main() int {
 $records := [Record{value: 1,guard: 100,label: "old"},Record{value: 2,guard: 200,label: "old"}]
 i := 1
 r := $&records[i]
 println(read(&*r))
 println(r.bump())
 f := change
 _ := f(r)
 for once in 0:1 { _ := fail_after_change(r) >>> (err) { println(err.msg())
 -> } }
 println(read(&*r))
 println(records[0].value)
 println(records[0].guard)
 println(records[0].label)
 $packed := [Packed{a: 1,b: 2,c: 3},Packed{a: 10,b: 20,c: 30}]
 p := $&packed[i]
 println(p.bump())
 println(int(packed[0].a))
 println(int(packed[0].c))
 println(int(packed[1].a))
 println(int(packed[1].c))
 $values := map[int]Record{}
 values[3] = Record{value: 4,guard: 50,label: "map"}
 m := $&values[3]
 println(m.bump())
 println(read(&*m))
 dynamic := Mutator(Worker{n: 1})
 println(dynamic.change(m))
 read_fn := read
 println(read_fn(&*m))
 packed[1] = Packed{a: 20,b: 30,c: 40}
 copy := packed[1]
 println(int(copy.c))
 packed[1] = copy
 packed.push(Packed{a: 50,b: 60,c: 70})
 println(packed.len)
 $last := $&packed[2]
 println(last.bump())
 println(int(last.c))
 println(int(packed[1].c))
 $tiny := [Tiny{a: 1,b: 2},Tiny{a: 3,b: 4},Tiny{a: 5,b: 6}]
 tiny[1] = Tiny{a: 7,b: 8}
 copied := tiny[1]
 println(int(copied.b))
 println(int(tiny[0].a))
 println(int(tiny[0].b))
 println(int(tiny[2].a))
 println(int(tiny[2].b))
 << 0
}
''', encoding="utf-8")
    for flags in ((), ("--no-opt",)):
        run([xu, "build", "borrow_record.xu", *flags, "-o", str(program)], cwd=project, env=active)
        actual = run([str(program)], cwd=project, env=active).splitlines()
        assert actual == ["205", "9", "expected", "232", "1", "100", "old", "63", "1", "3", "12", "31", "11", "64", "0", "81", "40", "3", "183", "71", "40", "8", "1", "2", "5", "6"], actual
    # Returned element borrows alias their original storage while the owner
    # is live. Keep these entry points separate from the desktop smoke app.
    borrow_project = work / "borrow lifetime project"
    borrow_project.mkdir()
    (borrow_project / "borrow_element.xu").write_text('''@main
struct Record { value int
 guard int }
fn identity(r $&Record) $&Record { << r }
fn main() {
    $records := [Record{value: 1, guard: 101}, Record{value: 2, guard: 202}]
    i := 1
    r := identity($&records[i])
    r.value = 3
    println(r.guard)
    println(records[i].value)
    println(records[0].value)
}
''', encoding="utf-8")
    actual = run([xu, "run", "borrow_element.xu"], cwd=borrow_project, env=active).splitlines()
    assert actual == ["202", "3", "1"], actual
    (borrow_project / "borrow_escape.xu").write_text('''@main
fn identity(s &string) &string { << s }
fn escape(source &string) &string {
    words := ["one", "two"]
    << identity(&words[1])
}
fn main() {
    source := "source"
    println(escape(&source).len)
}
''', encoding="utf-8")
    rejected = subprocess.run([xu, "build", "borrow_escape.xu", "-o", str(program)], cwd=borrow_project,
                              env=active, text=True, capture_output=True, timeout=90)
    assert rejected.returncode != 0 and "cannot return a reference to local data" in rejected.stderr, (rejected.stdout, rejected.stderr)
    # Passive help has deterministic hover delay, dismissal and edge placement.
    # An ordinary build must remain a plain executable even with UI imports;
    # no native GUI host, brand icon, or external GUI toolchain is needed.
    tooltip_project = work / "tooltip project"
    tooltip_project.mkdir()
    (tooltip_project / "tooltip_state.xu").write_text('''@main
#ui
#ui/widgets
#ui/layout
#time
#errors
fn expect(value bool,message string) int {
    if !value { >> errors.new(message) }
    << 0
}
fn input(kind int,x f64,y f64,now time.Instant) ui.InputEvent {
    << ui.InputEvent{kind: kind,window_id: 1,canvas_id: 1,generation: 1,x: x,y: y,dx: 0.0,dy: 0.0,
        button: ui.BUTTON_LEFT,buttons: 0,modifiers: 0,key: 0,scan: 0,repeat: 0,click_count: 0,time_ns: now.nanoseconds()}
}
fn verify() int {
    identity := ui.CanvasEvent{window_id: 1,canvas_id: 1,generation: 1}
    anchor := layout.Rect{x: 140.0,y: 180.0,width: 80.0,height: 40.0}
    size := layout.Size{width: 120.0,height: 60.0}
    viewport := layout.Rect{x: 0.0,y: 0.0,width: 400.0,height: 400.0}
    $tip := widgets.tooltip(&identity,10,&anchor,&size,&viewport) >>>
    start := time.instant()
    move := input(ui.EV_POINTER_MOVE,160.0,200.0,start)
    _ := tip.input(&move) >>>
    expect(!tip.is_open(),"hover opened before delay") >>>
    _ := tip.tick(start.add(time.milliseconds(499) >>>) >>>,true) >>>
    expect(!tip.is_open(),"hover opened at 499ms") >>>
    shown := start.add(time.milliseconds(500) >>>) >>>
    _ := tip.tick(shown,true) >>>
    expect(tip.is_open(),"hover did not open at 500ms") >>>
    bounds := tip.bounds()
    expect(bounds.y + bounds.height <= anchor.y && bounds.x == 120.0,"default top/center placement") >>>
    click := input(ui.EV_POINTER_DOWN,160.0,200.0,shown)
    _ := tip.input(&click) >>>
    expect(!tip.is_open(),"click did not dismiss") >>>
    after_click := shown.add(time.seconds(1) >>>) >>>
    _ := tip.input(&move) >>>
    _ := tip.tick(after_click,true) >>>
    expect(!tip.is_open(),"click suppression lost before leaving") >>>
    leave := input(ui.EV_POINTER_MOVE,380.0,380.0,after_click)
    reenter := input(ui.EV_POINTER_MOVE,160.0,200.0,after_click)
    reopen := after_click.add(time.seconds(1) >>>) >>>
    _ := tip.input(&leave) >>>
    _ := tip.input(&reenter) >>>
    _ := tip.tick(reopen,true) >>>
    expect(tip.is_open(),"hover did not reset after leaving") >>>
    leave2 := input(ui.EV_POINTER_MOVE,380.0,380.0,reopen)
    _ := tip.input(&leave2) >>>
    expect(!tip.is_open(),"hover leave did not close") >>>
    tip.set_focus(true,reopen) >>>
    expect(tip.is_open(),"keyboard focus did not open") >>>
    $escape := input(ui.EV_KEY_DOWN,0.0,0.0,reopen)
    escape.key = ui.KEY_ESCAPE
    _ := tip.input(&escape) >>>
    expect(!tip.is_open(),"Escape did not dismiss") >>>
    tip.set_focus(true,reopen) >>>
    expect(!tip.is_open(),"Escape suppression lost") >>>
    tip.set_focus(false,reopen) >>>
    tip.set_focus(true,reopen) >>>
    expect(tip.is_open(),"refocus did not reset suppression") >>>
    for side in 0:4 {
        $placement := widgets.overlay_placement()
        placement.side = side
        placement.align = widgets.OVERLAY_CENTER
        tip.set_placement(&placement) >>>
        b := tip.bounds()
        if side == widgets.OVERLAY_BOTTOM { expect(b.y >= anchor.y + anchor.height,"bottom placement") >>> }
        if side == widgets.OVERLAY_TOP { expect(b.y + b.height <= anchor.y,"top placement") >>> }
        if side == widgets.OVERLAY_LEFT { expect(b.x + b.width <= anchor.x,"left placement") >>> }
        if side == widgets.OVERLAY_RIGHT { expect(b.x >= anchor.x + anchor.width,"right placement") >>> }
    }
    $placement := widgets.overlay_placement()
    placement.side = widgets.OVERLAY_TOP
    tip.set_placement(&placement) >>>
    edge := layout.Rect{x: 4.0,y: 4.0,width: 80.0,height: 40.0}
    tip.set_geometry(&edge,&size,&viewport) >>>
    flipped := tip.bounds()
    expect(flipped.y >= edge.y + edge.height,"edge did not flip") >>>
    tip.set_enabled(false) >>>
    expect(!tip.is_open() && !tip.is_visible(),"disabled tooltip stayed visible") >>>
    println("tooltip state and placement PASS")
    << 0
}
fn main() int { << verify() >>> (err) { eprintln(err.msg())
    << 1 } }
''', encoding="utf-8")
    run([xu, "build", "tooltip_state.xu", "-o", str(program)], cwd=tooltip_project, env=active)
    tooltip_output = run([str(program)], cwd=project, env=active).strip()
    assert tooltip_output == "tooltip state and placement PASS", tooltip_output
    # Canonical bundled modules resolve from their installed manifest root.
    if (prefix / "packages/xu.xun").is_file():
        (project / "xu.xun").write_text('module: main\nversion: !ver 0.1.0\nrequire:\n  "github.com/xulang-org/packages": file:' + (prefix / "packages").as_posix() + '\n', encoding="utf-8")
        (project / "main.xu").write_text('@main\nredis #"github.com/xulang-org/packages/redis"\nfn main() int {\n    value := redis.int_value(42)\n    answer := value.as_int() >>> (err) { << 1 }\n    println(answer)\n    << 0\n}\n', encoding="utf-8")
        assert run([xu, "run", "main.xu"], cwd=project, env=active).strip() == "42"
        example = prefix / "examples/21_standalone_redis/main.xu"
        if example.is_file():
            run([xu, "check", str(example)], cwd=project, env=active)
    # Imported constant names are checked through real installed examples.
    # Declaration-only migration can leave the compiler and hello-world smoke
    # green while the bundled UI and service examples no longer type-check.
    if (prefix / "examples").is_dir():
        examples = [
            "16_ui_webview/draw/main.xu",
            "16_ui_webview/widgets/main.xu",
            "16_ui_webview/style_gallery/main.xu",
            "16_ui_webview/component_workshop/main.xu",
        ]
        if (prefix / "packages/xu.xun").is_file():
            examples += ["47_standalone_websocket/main.xu", "49_standalone_dns/main.xu"]
        for relative in examples:
            example = prefix / "examples" / relative
            if not example.is_file():
                raise RuntimeError(f"SDK example is missing: {relative}")
            check_target = str(example.parent if (example.parent / "xu.xun").is_file() else example)
            run([xu, "check", check_target], cwd=project, env=active)
            print(f"installed-sdk: example-check PASS {relative}")
    print(f"installed-sdk: PASS target={manifest['target']} lane={manifest['lane']} version={manifest['version']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="path to SDK archive (.tar.gz or .zip)")
    parser.add_argument("--installer", type=Path, help="path to standalone setup installer executable")
    parser.add_argument("--native-setup", action="store_true", help="verify the native installer instead of the shell script")
    args = parser.parse_args()
    if not args.archive and not args.installer:
        parser.error("either --archive or --installer is required")
    with tempfile.TemporaryDirectory(prefix="xu-sdk-smoke-") as directory:
        smoke(
            args.archive.resolve() if args.archive else None,
            Path(directory).resolve(),
            args.native_setup,
            installer=args.installer.resolve() if args.installer else None,
        )


if __name__ == "__main__":
    main()
