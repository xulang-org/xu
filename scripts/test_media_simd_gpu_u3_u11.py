#!/usr/bin/env python3
"""Regression gate for U3-U11: media primitives, compact RGBA8, #ffi/dl, 3-OS pool, NEON/SSE2 #simd, #bytes/span, native f32, and headless #gpu 3D LUT + video compute."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

CORE_AND_SIMD_XU = r'''@main

#bytes/aligned
#bytes/span
#compress/zlib
#ffi
#ffi/dl
#image
#image/png
#math
#math/bits
#os
#os/mmap
#simd
#sync/pool

@repr("C")
pub struct CfgCheck {
    pub width int
    pub height int
    pub gamma f64
    pub tag int
}

extern "C" {
    fn cfg_cb_call(fp c_ptr, cfg &CfgCheck) int = dynamic
}

fn cfg_cb_impl(p c_ptr) int {
    unsafe {
        << ffi.read_i64(p, 0) + ffi.read_i64(p, 8) * 10 + int(ffi.read_f64(p, 16) * 4.0) + ffi.read_i64(p, 24)
    }
}

fn sum_worker(ctx c_ptr, r0 int, r1 int) {
    $acc := 0
    for i in r0:r1 { acc += i }
    unsafe { _ := atomic_add(ctx, acc) }
}

fn expect_span_sub_oob(sp &span.ByteSpan, lo int, hi int) bool {
    sp.sub(lo, hi) >>> (err) { << true }
    << false
}

fn expect_mmap_oob(m &mmap.Mapping, off int) bool {
    m.u32_be(off) >>> (err) { << true }
    << false
}

fn abs_f64(v f64) f64 {
    if v < 0.0 { << 0.0 - v }
    << v
}

fn test_u3_prims() int {
    assert(bits.reverse_bytes32(0x12345678) == 0x78563412)
    assert(bits.bit_extract(0x0000123456789abc, 8, 12) == 0x89a)

    $buf := aligned.alloc(4096, 64) >>>
    assert(buf.is_aligned(64) && buf.len() == 4096)
    src := [u8(0x11), u8(0x22), u8(0x33), u8(0x44)]
    buf.copy_from_bytes(64, &src, 0, 4) >>>
    $dst := make_bytes(4)
    buf.copy_to_bytes(64, $&dst, 0, 4) >>>
    assert(dst[0] == u8(0x11) && dst[3] == u8(0x44))
    nv12 := aligned.nv12_layout(1920, 1080, 64) >>>
    assert(nv12.uv.offset >= nv12.y.len)
    buf.close() >>>

    dir := os.mkdir_temp("", "xu-u3-gate-*") >>>
    p_in := dir + "/in.bin"
    $payload := make_string(8)
    payload[0] = 0x01
    payload[1] = 0x02
    payload[2] = 0x03
    payload[3] = 0x04
    payload[4] = 88
    payload[5] = 85
    payload[6] = 77
    payload[7] = 33
    os.write(p_in + "", payload + "") >>>
    $m := mmap.open(p_in + "") >>>
    assert(m.u32_be(0) >>> == 0x01020304)
    assert(m.string_at(4, 4) >>> == "XUM!")
    assert(expect_mmap_oob(&m, 6))
    sp := m.span_at(4, 4) >>>
    assert(sp.u8_at(0) >>> == u8(88))
    m.close() >>>
    os.remove_all(dir + "") >>>
    << 0
}

fn test_u5_u7_runtime() int {
    $b := make_bytes(2048)
    assert(b.len == 2048 && b[0] == u8(0) && b[2047] == u8(0))
    $fs := make_f32s(256)
    assert(fs.len == 256 && fs[128] == f32(0.0))
    $ds := make_f64s(128)
    assert(ds.len == 128 && ds[64] == 0.0)

    $img := image.new_rgba8(image.rect(0, 0, 6, 4))
    for y in 0:4 {
        for x in 0:6 {
            img.set_rgba_u8(x, y, u8(x * 30 + y), u8(y * 50), u8(90), u8(255))
        }
    }
    png_bytes := png.encode_rgba8(&img) >>>
    dec := png.decode_rgba8(&png_bytes) >>>
    assert(dec.rect.dx() == 6 && dec.rect.dy() == 4)
    p0 := dec.at_rgba(3, 2)
    assert(p0.r == 92 && p0.g == 100 && p0.b == 90 && p0.a == 255)

    $plain := make_bytes(128)
    for i in 0:128 { plain[i] = u8((i * 13 + 7) & 255) }
    comp := zlib.compress_bytes(&plain)
    decomp := zlib.decompress_bytes(&comp) >>>
    assert(decomp.len == 128 && decomp[127] == plain[127])

    cfg := CfgCheck{width: 1920, height: 1080, gamma: 2.25, tag: 99}
    unsafe {
        cb := c_callback(cfg_cb_impl)
        assert(cfg_cb_call(cb, &cfg) == 1920 + 10800 + 9 + 99)
        ffi.callback_free(cb)

        slot := ffi.calloc(8)
        p1 := dl.atomic_get_or_alloc_ptr(slot, 32)
        p2 := dl.atomic_get_or_alloc_ptr(slot, 32)
        assert(!ffi.is_null(p1) && ffi.addr(p1) == ffi.addr(p2))
        ffi.free(p1)
        ffi.free(slot)
    }

    $p := pool.new_thread_pool(2)
    unsafe {
        sum_slot := ffi.calloc(8)
        wfn := c_callback(sum_worker)
        p.parallel_for_raw(1000, 100, sum_slot, wfn)
        assert(ffi.read_i64(sum_slot, 0) == 499500)
        ffi.callback_free(wfn)
        ffi.free(sum_slot)
    }
    p.close()
    << 0
}

fn test_u8_u10_simd_span_f32() int {
    // Native f32 MIR
    assert(f32(3.5) + f32(1.25) == f32(4.75))
    assert(f32(16777216.0) + f32(1.0) == f32(16777216.0))
    assert(f32(-2.5) < f32(1.5))

    // Zero-copy Span
    $dst := make_bytes(16)
    msp := span.from_bytes_mut($&dst)
    pair := msp.split_at_mut(8) >>>
    pair.left.fill(u8(0xaa))
    pair.right.fill(u8(0x55))
    assert(dst[0] == u8(0xaa) && dst[8] == u8(0x55))
    rsp := pair.right.as_span()
    assert(expect_span_sub_oob(&rsp, 0, 99))

    // SIMD kernels + YUV conversion
    n := 71
    $a := make_bytes(n)
    $b := make_bytes(n)
    $lut := make_bytes(256)
    for i in 0:n {
        a[i] = u8((i * 17) & 255)
        b[i] = u8((i * 9 + 3) & 255)
    }
    for i in 0:256 { lut[i] = u8(255 - i) }

    $ref_sad := 0
    $ref_ssd := 0
    for i in 0:n {
        d := int(a[i]) - int(b[i])
        if d < 0 { ref_sad -= d } else { ref_sad += d }
        ref_ssd += d * d
    }
    assert(simd.sad_u8(&a, &b, n) >>> == ref_sad)
    assert(simd.ssd_u8(&a, &b, n) >>> == ref_ssd)

    $fa := make_f32s(37)
    $fb := make_f32s(37)
    $ref_dot := 0.0
    $ref_ssq := 0.0
    for i in 0:37 {
        va := f32(i % 7) * f32(0.25) - f32(0.5)
        vb := f32(i % 5) * f32(0.5) + f32(0.125)
        fa[i] = va
        fb[i] = vb
        ref_dot += f64(va) * f64(vb)
        ref_ssq += f64(va) * f64(va)
    }
    assert(abs_f64(f64(simd.dot_f32(&fa, &fb, 37) >>>) - ref_dot) < 1e-4)
    assert(abs_f64(f64(simd.sum_sq_f32(&fa, 37) >>>) - ref_ssq) < 1e-4)

    $rgba := make_bytes(n * 4)
    $rgb_in := make_bytes(n * 3)
    $rgb_out := make_bytes(n * 3)
    for i in 0:n * 3 { rgb_in[i] = u8((i * 11 + 5) & 255) }
    _ := simd.rgb24_to_rgba32(&rgb_in, $&rgba, n) >>>
    assert(rgba[0] == rgb_in[0] && rgba[3] == u8(255))
    _ := simd.rgba32_to_rgb24(&rgba, $&rgb_out, n) >>>
    for i in 0:n * 3 { assert(rgb_out[i] == rgb_in[i]) }

    $lut_out := make_bytes(n)
    _ := simd.lut_u8(&a, $&lut_out, &lut, n) >>>
    for i in 0:n { assert(lut_out[i] == lut[int(a[i])]) }
    << 0
}

fn run_core() int {
    test_u3_prims() >>>
    test_u5_u7_runtime() >>>
    test_u8_u10_simd_span_f32() >>>
    println("PASS: U3-U10 media/SIMD/span/f32 gate")
    << 0
}

fn main() int {
    run_core() >>> (err) {
        eprintln(err.msg())
        assert(false)
        << 1
    }
    << 0
}
'''

U11_GPU_XU = r'''@main

#encoding/binary
#ffi
#ffi/dl
#gpu
#gpu/layout
#gpu/video

fn code(text string) []u8 {
    $out := []u8{}
    for i in 0:text.len { out.push(u8(text[i])) }
    << out
}

fn try_validate_plane(plane &video.PlaneDesc, ext &video.ExternalPlaneHandle) bool {
    _ := video.validate_external_plane(plane, ext) >>> (err) { << false }
    << true
}

fn try_export_fence(dev &gpu.Device, fence $&gpu.Fence, kind int, val u64) bool {
    _ := dev.export_external_fence(fence, kind, val) >>> (err) { << false }
    << true
}

fn test_descriptors() int {
    assert(layout.mip_count_3d(33, 33, 33) == 6)
    l1 := layout.texture_3d(layout.RGBA16_FLOAT, 33, 33, 33, 1, 1, 1) >>>
    assert(l1.level_count() == 1 && l1.total_bytes() == 33 * 33 * 33 * 8)

    nv12 := video.describe(video.PIXEL_NV12, 16, 16) >>>
    p010 := video.describe(video.PIXEL_P010, 16, 16) >>>
    assert(nv12.planes.len == 2 && nv12.planes[0].gpu_format == layout.R8_UNORM && nv12.planes[1].gpu_format == layout.RG8_UNORM)
    assert(p010.planes.len == 2 && p010.planes[0].gpu_format == layout.R16_UNORM && p010.planes[1].gpu_format == layout.RG16_UNORM)

    assert(!try_validate_plane(&nv12.planes[0], &video.ExternalPlaneHandle{
        kind: video.EXT_IOSURFACE, plane_index: 0, native_handle: ffi.null(), fd: -1,
        stride_bytes: 16, offset_bytes: 0, modifier: u64(0)
    }))
    << 0
}

fn test_metal_headless() int {
    if !gpu.is_headless_available(gpu.headless_options(gpu.AUTO, gpu.SHADER_MSL)) {
        println("SKIP: headless Metal GPU unavailable")
        << 0
    }
    $dev := gpu.open_headless(gpu.headless_options(gpu.AUTO, gpu.SHADER_MSL)) >>>
    assert(dev.is_headless() && dev.backend() == gpu.METAL)
    caps := dev.external_surface_caps() >>>
    assert(caps.supports_iosurface && caps.native_kind == video.EXT_IOSURFACE)

    $lut3d := dev.texture_3d(gpu.Texture3DDesc{
        format: layout.RGBA8_UNORM, width: 33, height: 33, depth: 33, levels: 1, usage: gpu.TEXTURE_SAMPLED
    }) >>>
    $lut_bytes := make_bytes(33 * 33 * 33 * 4)
    for i in 0:33 * 33 * 33 {
        lut_bytes[i * 4 + 0] = u8(204)
        lut_bytes[i * 4 + 1] = u8(102)
        lut_bytes[i * 4 + 2] = u8(51)
        lut_bytes[i * 4 + 3] = u8(255)
    }
    $up3d := dev.upload_texture_3d(&lut3d, 0, &lut_bytes) >>>
    up3d.wait() >>>
    up3d.close() >>>

    $src_y := dev.texture_2d(gpu.Texture2DDesc{format: layout.R8_UNORM, width: 16, height: 16, levels: 1, usage: gpu.TEXTURE_SAMPLED}) >>>
    $src_uv := dev.texture_2d(gpu.Texture2DDesc{format: layout.RG8_UNORM, width: 8, height: 8, levels: 1, usage: gpu.TEXTURE_SAMPLED}) >>>
    $dst_y := dev.texture_2d(gpu.Texture2DDesc{format: layout.R8_UNORM, width: 16, height: 16, levels: 1, usage: gpu.TEXTURE_COMPUTE_STORAGE_WRITE}) >>>
    $dst_uv := dev.texture_2d(gpu.Texture2DDesc{format: layout.RG8_UNORM, width: 8, height: 8, levels: 1, usage: gpu.TEXTURE_COMPUTE_STORAGE_WRITE}) >>>
    $y_in := make_bytes(16 * 16)
    $uv_in := make_bytes(8 * 8 * 2)
    for i in 0:y_in.len { y_in[i] = u8(128) }
    for i in 0:uv_in.len { uv_in[i] = u8(128) }
    $uy := dev.upload_texture(&src_y, 0, &y_in) >>>
    $uuv := dev.upload_texture(&src_uv, 0, &uv_in) >>>
    uy.wait() >>>
    uuv.wait() >>>
    uy.close() >>>
    uuv.close() >>>

    $samp := dev.sampler(gpu.sampler_defaults()) >>>
    msl_src := "#include <metal_stdlib>\nusing namespace metal;\nstruct Params { uint w; uint h; float g; float p; };\nkernel void main0(\n    constant Params& u [[buffer(0)]],\n    texture2d<float> sy [[texture(0)]],\n    texture2d<float> suv [[texture(1)]],\n    texture3d<float> lut [[texture(2)]],\n    texture2d<float, access::write> dy [[texture(3)]],\n    texture2d<float, access::write> duv [[texture(4)]],\n    sampler s0 [[sampler(0)]],\n    sampler s1 [[sampler(1)]],\n    sampler s2 [[sampler(2)]],\n    uint2 gid [[thread_position_in_grid]]) {\n    if (gid.x >= u.w || gid.y >= u.h) { return; }\n    float2 c = (float2(gid) + 0.5) / float2(u.w, u.h);\n    float4 o = lut.sample(s2, float3(sy.sample(s0, c).r, suv.sample(s1, c).rg));\n    dy.write(float4(o.r * u.g, 0.0, 0.0, 1.0), gid);\n    if ((gid.x & 1u) == 0u && (gid.y & 1u) == 0u) {\n        duv.write(float4(o.g * u.g, o.b * u.g, 0.0, 1.0), gid / 2u);\n    }\n}\n"
    msl_bytes := code(msl_src)
    cs_desc := gpu.ComputeResourcesDesc{
        format: gpu.SHADER_MSL, entrypoint: "main0",
        samplers: 3, read_textures: 0, read_buffers: 0, write_textures: 2, write_buffers: 0,
        uniform_sizes: [16], threads_x: 8, threads_y: 8, threads_z: 1
    }
    $pipe := dev.compute_pipeline_with_resources(&cs_desc, &msl_bytes) >>>

    order := binary.little_endian()
    $unif := make_bytes(16)
    order.put_u32_bytes($&unif, 0, 16) >>>
    order.put_u32_bytes($&unif, 4, 16) >>>
    order.put_u32_bytes($&unif, 8, 0x3f800000) >>>

    $enc := dev.command_encoder() >>>
    tw := [gpu.write_texture(&dst_y, 0, 0, true), gpu.write_texture(&dst_uv, 0, 0, true)]
    bw := []gpu.StorageBufferWrite{}
    $cp := enc.begin_compute_with_resources(&tw, &bw) >>>
    cp.pipeline(&pipe) >>>
    cp.sampler(0, &src_y, &samp) >>>
    cp.sampler(1, &src_uv, &samp) >>>
    cp.sampler_3d(2, &lut3d, &samp) >>>
    cp.uniform(0, &unif) >>>
    cp.dispatch(2, 2, 1) >>>
    cp.end() >>>

    $fence := enc.submit() >>>
    $ext_f := dev.export_external_fence($&fence, video.EXT_IOSURFACE, u64(1)) >>>
    assert(!try_export_fence(&dev, $&fence, video.EXT_IOSURFACE, u64(2)))
    ext_f.wait() >>>
    assert(ext_f.ready())
    ext_f.close() >>>

    $dly := dev.download_texture(&dst_y, 0) >>>
    dly.wait() >>>
    $out_y := make_bytes(256)
    dly.read($&out_y) >>>
    dly.close() >>>
    assert(out_y[0] == u8(204) && out_y[255] == u8(204))

    $dluv := dev.download_texture(&dst_uv, 0) >>>
    dluv.wait() >>>
    $out_uv := make_bytes(128)
    dluv.read($&out_uv) >>>
    dluv.close() >>>
    assert(out_uv[0] == u8(102) && out_uv[1] == u8(51))

    pipe.close() >>>
    samp.close() >>>
    dst_y.close() >>>
    dst_uv.close() >>>
    src_uv.close() >>>
    src_y.close() >>>
    lut3d.close() >>>
    dev.close() >>>
    println("PASS: U11 headless Metal 3D LUT + compute pipeline")
    << 0
}

fn run_u11() int {
    test_descriptors() >>>
    test_metal_headless() >>>
    println("PASS: U11 GPU layout/video/headless gate")
    << 0
}

fn main() int {
    run_u11() >>> (err) {
        eprintln(err.msg())
        assert(false)
        << 1
    }
    << 0
}
'''


def main() -> int:
    xu = os.environ.get("XU", str(ROOT / "bin" / "xu"))
    env = dict(os.environ, XU_ROOT=str(ROOT), XU_STDLIB_ROOT=str(ROOT / "src"))
    with tempfile.TemporaryDirectory(prefix="xu_u3_u11_gate_") as tmp:
        d = Path(tmp)
        for name, src in [("core_simd.xu", CORE_AND_SIMD_XU), ("gpu_u11.xu", U11_GPU_XU)]:
            p = d / name
            p.write_text(src)
            for tgt in ("macos-arm64", "linux-arm64", "windows-x64"):
                subprocess.run([xu, "check", "--target", tgt, str(p)], cwd=ROOT, env=env, check=True)
            for flag in ("--release", "--no-opt"):
                out = d / f"{name}.{flag.strip('-')}"
                subprocess.run([xu, "build", flag, str(p), "-o", str(out)], cwd=ROOT, env=env, check=True)
                subprocess.run([str(out)], cwd=d, env=env, check=True)
    print(f"ALL U3-U11 GATES PASSED on {platform.system()}/{platform.machine()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
