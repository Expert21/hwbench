"""GPU benchmarks: vkmark (required), glmark2 / GravityMark / clpeak / FurMark (optional),
plus vendor monitors (nvidia-smi / amdgpu_top / intel_gpu_top) when that hardware exists."""

from __future__ import annotations

import re
import time

from .. import tools as T
from ..util import run
from .common import num


def gpu_env(ctx) -> dict:
    """Point Mesa's Vulkan device-select layer and PRIME at the primary (discrete) GPU."""
    g = ctx.hw.primary_gpu
    if not g:
        return {}
    env = {"DRI_PRIME": g.dri_prime}
    if g.vendor != "NVIDIA":
        env["MESA_VK_DEVICE_SELECT"] = g.vk_select
    else:
        env["__NV_PRIME_RENDER_OFFLOAD"] = "1"
        env["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"
    return env


# ------------------------------------------------------------------ vendor monitors

def start_monitors(ctx, label: str) -> None:
    g = ctx.hw.primary_gpu
    nv = T.avail(ctx.tools, "nvidia-smi")
    if nv:
        field = "clocks_event_reasons.active"
        if not run([nv, f"--query-gpu={field}", "--format=csv,noheader"], timeout=10).ok:
            field = "clocks_throttle_reasons.active"
        ctx.background([nv, f"--query-gpu=timestamp,temperature.gpu,clocks.sm,power.draw,"
                            f"utilization.gpu,{field}", "--format=csv,noheader", "-l", "1"],
                       f"{label}_nvidia-smi")
    amd = T.avail(ctx.tools, "amdgpu_top")
    if amd:
        cmd = [amd, "--json", "-s", "1000"]
        if g and g.vendor == "AMD":
            cmd += ["--pci", g.pci]
        ctx.background(cmd, f"{label}_amdgpu_top")
    intel = T.avail(ctx.tools, "intel_gpu_top")
    if intel:
        ctx.background([intel, "-J", "-s", "1000"], f"{label}_intel_gpu_top")


def monitor_findings(raw_dir: str, label: str) -> dict:
    """Parse vendor monitor logs for throttle reasons. Returns {"reasons": [...], "source": ...}."""
    import os
    out = {"reasons": [], "source": None}
    p = os.path.join(raw_dir, f"{label}_nvidia-smi.txt")
    if os.path.exists(p):
        out["source"] = "nvidia-smi"
        bits = {0x1: "GPU idle", 0x2: "application clocks", 0x4: "SW power cap",
                0x8: "HW slowdown", 0x20: "SW thermal slowdown", 0x40: "HW thermal slowdown",
                0x80: "HW power brake", 0x100: "display clock"}
        seen = set()
        for line in open(p, errors="replace"):
            m = re.search(r"0x([0-9a-fA-F]+)\s*$", line.strip())
            if m:
                v = int(m.group(1), 16)
                for b, name in bits.items():
                    if v & b and b not in (0x1, 0x100):
                        seen.add(name)
        out["reasons"] = sorted(seen)
    p = os.path.join(raw_dir, f"{label}_amdgpu_top.txt")
    if os.path.exists(p):
        out["source"] = out["source"] or "amdgpu_top"
        txt = open(p, errors="replace").read()
        seen = set(out["reasons"])
        for m in re.finditer(r'"[Tt]hrottle[ _][Ss]tatus"\s*:\s*\[([^\]]*)\]', txt):
            for item in re.findall(r'"([^"]+)"', m.group(1)):
                seen.add(item)
        out["reasons"] = sorted(seen)
    return out


# ------------------------------------------------------------------ benchmarks

def _vkmark(ctx, ph, timeout: float, raw: str, quiet_fail: bool = False) -> float | None:
    vk = T.avail(ctx.tools, "vkmark")
    env = gpu_env(ctx)
    r = ctx.exec([vk], timeout=timeout, env=env, raw_name=raw)
    score = num(r"vkmark Score:\s*([\d.]+)", r.output)
    if score is None and not r.timed_out:
        r = ctx.exec([vk, "--winsys", "headless"], timeout=timeout, env=env, raw_name=raw)
        score = num(r"vkmark Score:\s*([\d.]+)", r.output)
        if score is not None:
            ph.note("vkmark ran with the headless window system")
    if score is None and not quiet_fail:
        ph.fail("vkmark", r.describe_failure() if not r.ok else "could not parse score")
    return score


def run_graphics(ctx) -> None:
    with ctx.phase("gpu_graphics", "gpu", "GPU graphics") as ph:
        start_monitors(ctx, "gpu_graphics")
        ph.post.append(lambda: ph.extra.update(vendor_monitor=monitor_findings(ctx.raw_dir, "gpu_graphics")))
        score = _vkmark(ctx, ph, timeout=900, raw="gpu_graphics_vkmark")
        if score is not None:
            ph.add("score", score, "points", "vkmark")

        gl = T.avail(ctx.tools, "glmark2")
        if gl:
            r = ctx.exec([gl, "--off-screen"], timeout=900, env=gpu_env(ctx), raw_name="gpu_graphics_glmark2")
            s = num(r"glmark2 Score:\s*([\d.]+)", r.output)
            if s is None:
                ph.fail("glmark2", r.describe_failure() if not r.ok else "could not parse score")
            else:
                ph.add("score", s, "points", "glmark2")

        gm = T.avail(ctx.tools, "gravitymark")
        if gm:
            r = ctx.exec([gm, "-vk", "-benchmark", "1", "-close", "1", "-fullscreen", "0",
                          "-width", "1920", "-height", "1080", "-status", "1"],
                         timeout=900, env=gpu_env(ctx), raw_name="gpu_graphics_gravitymark")
            s = num(r"[Ss]core\D{0,10}([\d.]+)", r.output)
            if s is None:
                ph.fail("gravitymark", r.describe_failure() if not r.ok else "could not parse score")
            else:
                ph.add("score", s, "points", "gravitymark")


def _clpeak_parse(text: str) -> dict:
    """{device: {"fp32": GFLOPS, "fp16": GFLOPS, "bw": GB/s}}"""
    out, dev, sec = {}, None, None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"Device:\s*(.+)", s)
        if m:
            dev = m.group(1).strip()
            out.setdefault(dev, {})
            continue
        if "(GFLOPS)" in s or "(GBPS)" in s or "(GIOPS)" in s:
            sec = ("fp32" if "Single" in s else "fp16" if "Half" in s else
                   "fp64" if "Double" in s else "bw" if "Global memory" in s else None)
            continue
        m = re.match(r"\w+\s*:\s*([\d.]+)", s)
        if m and dev and sec:
            v = float(m.group(1))
            out[dev][sec] = max(out[dev].get(sec, 0.0), v)
    return out


def run_compute(ctx) -> None:
    clp, cli = T.avail(ctx.tools, "clpeak"), T.avail(ctx.tools, "clinfo")
    if not clp:
        ctx.skipped_phase("gpu_compute", "gpu", "GPU compute", "clpeak not installed")
        return
    if cli:
        r = run([cli, "-l"], timeout=20)
        if r.ok and "Device" not in r.stdout:
            ctx.skipped_phase("gpu_compute", "gpu", "GPU compute",
                              "no OpenCL runtime found (install rusticl via mesa/opencl-mesa, "
                              "or rocm-opencl-runtime)")
            return
    with ctx.phase("gpu_compute", "gpu", "GPU compute (OpenCL)") as ph:
        r = ctx.exec([clp, "--global-bandwidth", "--compute-sp", "--compute-hp"], timeout=900,
                     raw_name="gpu_compute_clpeak")
        res = _clpeak_parse(r.stdout)
        if not res or not any(res.values()):
            r = ctx.exec([clp], timeout=1200, raw_name="gpu_compute_clpeak")
            res = _clpeak_parse(r.stdout)
        res = {d: v for d, v in res.items() if v}
        if not res:
            ph.fail("clpeak", r.describe_failure() if not r.ok else "no results parsed")
            return
        best_dev = max(res, key=lambda d: res[d].get("fp32", 0))
        v = res[best_dev]
        ph.extra["device"] = best_dev
        ph.extra["all_devices"] = res
        ph.add("fp32 compute", v.get("fp32"), "GFLOPS", "clpeak")
        ph.add("fp16 compute", v.get("fp16"), "GFLOPS", "clpeak")
        ph.add("global memory bandwidth", v.get("bw"), "GB/s", "clpeak")


def run_sustained(ctx) -> None:
    total = ctx.dur(60, 300)
    with ctx.phase("gpu_sustained", "gpu", f"GPU sustained load ({int(total)} s)") as ph:
        start_monitors(ctx, "gpu_sustained")
        ph.post.append(lambda: ph.extra.update(vendor_monitor=monitor_findings(ctx.raw_dir, "gpu_sustained")))
        fm = T.avail(ctx.tools, "furmark")
        if fm:
            t0 = time.monotonic()
            r = ctx.exec([fm, "--demo", "furmark-vk", "--max-time", str(int(total))],
                         timeout=total + 60, env=gpu_env(ctx), raw_name="gpu_sustained_furmark")
            ran = time.monotonic() - t0
            if ran >= total * 0.7:
                ph.extra["load_tool"] = "furmark"
                ph.extra["no_results_expected"] = True
                s = num(r"[Ss]core\D{0,10}(\d+)", r.output)
                if s:
                    ph.add("score", s, "points", "furmark")
                return
            ph.note(f"FurMark exited after {ran:.0f}s ({r.describe_failure()}); falling back to vkmark loop")
        # looped vkmark until the deadline (a run cut off by the deadline is expected)
        ph.extra["load_tool"] = "vkmark (looped)"
        ph.extra["no_results_expected"] = True
        deadline = time.monotonic() + total
        scores = []
        while time.monotonic() < deadline - 5:
            remaining = deadline - time.monotonic()
            s = _vkmark(ctx, ph, timeout=remaining, raw="gpu_sustained_vkmark", quiet_fail=True)
            if s is not None:
                scores.append(s)
            elif time.monotonic() < deadline - 5:
                ph.fail("vkmark", "run failed during sustained load")
                break
        if scores:
            ph.add("score (first full run)", scores[0], "points", "vkmark")
            ph.add("score (last full run)", scores[-1], "points", "vkmark")
