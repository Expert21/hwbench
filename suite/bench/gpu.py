"""GPU benchmarks: vkmark (required), glmark2 / GravityMark / clpeak / FurMark (optional),
plus vendor monitors (nvidia-smi / amdgpu_top / intel_gpu_top) when that hardware exists."""

from __future__ import annotations

import json
import os
import re
import time
from statistics import median

from .. import tools as T
from ..util import run
from .common import mark_repeat, num, repeats, strip_ansi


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
            cmd += ["--pci", g.pci]   # amdgpu_top --json may still list every device; parsed per PCI
        ctx.background(cmd, f"{label}_amdgpu_top")
    intel = T.avail(ctx.tools, "intel_gpu_top")
    if intel:
        ctx.background([intel, "-J", "-s", "1000"], f"{label}_intel_gpu_top")


AMDGPU_PEAKS = {"Edge Temperature": "edge_c", "Junction Temperature": "junction_c",
                "GFX_SCLK": "sclk_mhz", "Average Power": "power_w", "GFX Power": "power_w"}


def _amdgpu_reasons(path: str, pci: str | None, peaks: dict | None = None,
                    impact: dict | None = None) -> tuple[dict, dict, int]:
    """Throttle-status counts from amdgpu_top --json, split into the benchmarked GPU and others.

    amdgpu_top reports every AMD device; on a Ryzen with a graphics card that includes the CPU's
    iGPU, whose SMU reports CPU limits (EDC_CPU, PPT_CPU ...). Those are not the graphics card's."""
    mine, other, samples = {}, {}, 0
    try:
        fh = open(path, errors="replace")
    except OSError:
        return mine, other, 0
    with fh:
        for line in fh:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            for dev in d.get("devices", []):
                info = dev.get("Info", {})
                dev_pci = info.get("PCI") or (info.get("DevicePath") or {}).get("pci")
                reasons = (dev.get("gpu_metrics") or {}).get("Throttle Status") or []
                target = mine if (pci is None or dev_pci == pci) else other
                if target is mine:
                    samples += 1
                    bw = (info.get("Peak Memory Bandwidth") or {})
                    if peaks is not None and isinstance(bw, dict) and isinstance(bw.get("value"), (int, float)):
                        peaks["vram_peak_gbs"] = bw["value"]
                    if peaks is not None:
                        for k, col in AMDGPU_PEAKS.items():
                            v = ((dev.get("Sensors") or {}).get(k) or {})
                            v = v.get("value") if isinstance(v, dict) else None
                            if isinstance(v, (int, float)):
                                peaks[col] = max(peaks.get(col, v), v)
                    if impact is not None:
                        # clock cost of thermal flags: loaded samples with vs without a hard reason
                        sens = dev.get("Sensors") or {}
                        clk = (sens.get("GFX_SCLK") or {}).get("value")
                        pw = ((sens.get("Average Power") or sens.get("Input Power") or {}).get("value"))
                        if isinstance(clk, (int, float)) and isinstance(pw, (int, float)) and pw >= 100:
                            hot = any(any(k in r.lower() for k in ("thm", "hot", "thermal", "prochot"))
                                      for r in reasons)
                            impact.setdefault("flagged" if hot else "clear", []).append(clk)
                for r in reasons:
                    target[r] = target.get(r, 0) + 1
    return mine, other, samples


def monitor_findings(raw_dir: str, label: str, pci: str | None = None) -> dict:
    """Parse vendor monitor logs for throttle reasons.

    Returns {"reasons": [...], "counts": {reason: samples}, "samples": n, "other_devices": {...},
    "source": ...}; only reasons reported for the benchmarked GPU are in "reasons"."""
    out = {"reasons": [], "counts": {}, "samples": 0, "other_devices": {}, "source": None}
    p = os.path.join(raw_dir, f"{label}_nvidia-smi.txt")
    if os.path.exists(p):
        out["source"] = "nvidia-smi"
        bits = {0x1: "GPU idle", 0x2: "application clocks", 0x4: "SW power cap",
                0x8: "HW slowdown", 0x20: "SW thermal slowdown", 0x40: "HW thermal slowdown",
                0x80: "HW power brake", 0x100: "display clock"}
        seen = set()
        with open(p, errors="replace") as fh:
            lines = fh.read().splitlines()
        for line in lines:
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
        peaks: dict = {}
        impact: dict = {}
        mine, other, n = _amdgpu_reasons(p, pci, peaks, impact)
        out["counts"], out["other_devices"], out["samples"], out["peaks"] = mine, other, n, peaks
        f, c = impact.get("flagged"), impact.get("clear")
        if f and c:
            out["thermal_clock"] = {"flagged_mhz": sum(f) / len(f), "clear_mhz": sum(c) / len(c),
                                    "flagged_n": len(f), "clear_n": len(c)}
        out["reasons"] = sorted(set(out["reasons"]) | set(mine))
    return out


# ------------------------------------------------------------------ parsers (pure: text in, values out)

def parse_vkmark(text: str) -> float | None:
    return num(r"vkmark Score:\s*([\d.]+)", text or "")


def parse_glmark2(text: str) -> dict:
    return {"score": num(r"glmark2 Score:\s*([\d.]+)", text or ""), "size": render_size(text, GLMARK2_SIZE)}


def parse_gravitymark(text: str) -> dict:
    out = strip_ansi(text or "")
    return {"score": num(r"\bScore:\s*([\d.]+)", out), "fps": num(r"\bFPS:\s*([\d.]+)", out),
            "size": render_size(out, GRAVITYMARK_SIZE)}


# ------------------------------------------------------------------ benchmarks

def _vkmark(ctx, ph, timeout: float, raw: str, quiet_fail: bool = False) -> float | None:
    vk = T.avail(ctx.tools, "vkmark")
    env = gpu_env(ctx)
    size = ctx.plan.get("gpu", {}).get("vkmark_size")
    sz = ["-s", f"{size[0]}x{size[1]}"] if size else []
    r = ctx.exec([vk, *sz], timeout=timeout, env=env, raw_name=raw)
    score = parse_vkmark(r.output)
    if score is None and not r.timed_out:
        r = ctx.exec([vk, "--winsys", "headless", *sz], timeout=timeout, env=env, raw_name=raw)
        score = parse_vkmark(r.output)
        if score is not None:
            ph.note("vkmark ran with the headless window system")
    if score is None and not quiet_fail:
        ph.fail("vkmark", r.describe_failure() if not r.ok else "could not parse score")
    return score


def _vendor_post(ctx, ph, label: str) -> None:
    g = ctx.hw.primary_gpu
    pci = g.pci if g else None
    ph.post.append(lambda: ph.extra.update(vendor_monitor=monitor_findings(ctx.raw_dir, label, pci)))


def _pids(name: str) -> set[int]:
    r = run(["pgrep", "-x", name], timeout=5)
    return {int(x) for x in r.stdout.split()} if r.ok else set()


def _gravitymark(ctx, ph) -> None:
    gm = T.avail(ctx.tools, "gravitymark")
    if not gm:
        return
    if os.path.basename(gm) != "GravityMark.x64":
        ctx.skip_tool("gravitymark", f"{gm} is a launcher (opens a web dashboard); GravityMark.x64 not found")
        ph.fail("gravitymark", "only the dashboard launcher was found, not GravityMark.x64")
        return
    plan = ctx.plan.get("gpu", {})
    w, h = plan.get("resolution") or (1920, 1080)
    modes = plan.get("gravitymark_modes") or [{"name": "vulkan", "args": ["-vk"]}]
    bindir = os.path.dirname(gm)
    env = {**gpu_env(ctx), "LD_LIBRARY_PATH": bindir + (":" + os.environ["LD_LIBRARY_PATH"]
                                                        if os.environ.get("LD_LIBRARY_PATH") else "")}
    before = _pids("Browser.x64")
    for m in modes:
        # windowed at the monitor's native size; -close 1 exits when done; no overlays
        cmd = [gm, *m["args"], "-benchmark", "1", "-close", "1", "-count", "1", "-fullscreen", "0",
               "-width", str(w), "-height", str(h), "-temporal", "1", "-fps", "0", "-info", "0",
               "-sensors", "0"]
        r = ctx.exec(cmd, timeout=600, cwd=bindir, env=env, raw_name=f"gpu_graphics_gravitymark_{m['name']}")
        g_ = parse_gravitymark(r.output)
        s_, fps, size_ = g_["score"], g_["fps"], g_["size"]
        if s_ is None:
            ph.fail("gravitymark", f"{m['name']}: " + (r.describe_failure() if not r.ok else "could not parse score"))
            continue
        ph.add(f"score ({m['name']})", s_, "points", "gravitymark")
        if size_:
            ph.extra.setdefault("settings", {})["gravitymark_render_size"] = size_
        if fps is not None:
            ph.add(f"avg FPS ({m['name']})", fps, "FPS", "gravitymark")
        if r.timed_out:
            ph.note(f"gravitymark {m['name']}: printed its score but didn't exit by itself (stopped after timeout)")
    for pid in _pids("Browser.x64") - before:   # never leave a dashboard behind
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def run_graphics(ctx) -> None:
    with ctx.phase("gpu_graphics", "gpu", "GPU graphics") as ph:
        gp = ctx.plan.get("gpu", {})
        ph.extra["settings"] = {"resolution": "x".join(map(str, gp.get("resolution") or [])) or "default",
                                "vkmark_size": "x".join(map(str, gp.get("vkmark_size") or [])) or "default"}
        start_monitors(ctx, "gpu_graphics")
        _vendor_post(ctx, ph, "gpu_graphics")
        score = _vkmark(ctx, ph, timeout=900, raw="gpu_graphics_vkmark")
        if score is not None:
            ph.add("score", score, "points", "vkmark")

        gl = T.avail(ctx.tools, "glmark2")
        if gl:
            size = ctx.plan.get("gpu", {}).get("vkmark_size")
            sz = ["-s", f"{size[0]}x{size[1]}"] if size else []
            r = ctx.exec([gl, "--off-screen", *sz], timeout=900, env=gpu_env(ctx), raw_name="gpu_graphics_glmark2")
            gl_ = parse_glmark2(r.output)
            if gl_["score"] is None:
                ph.fail("glmark2", r.describe_failure() if not r.ok else "could not parse score")
            else:
                ph.add("score", gl_["score"], "points", "glmark2")
                if gl_["size"]:
                    ph.extra["settings"]["glmark2_render_size"] = gl_["size"]

        _gravitymark(ctx, ph)


def _clpeak_parse(text: str) -> dict:
    """clpeak 1.x output -> {device: {"fp32": GFLOPS, "fp16": GFLOPS, "bw": GB/s}}"""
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


# clpeak 3.x changed both its flags and its output. Section title -> result key; values are
# normalised to G-units (GFLOPS / GOPS / GB/s).
CLPEAK3_SECTIONS = [("single-precision compute", "fp32"), ("half-precision compute", "fp16"),
                    ("double-precision compute", "fp64"), ("mixed-precision compute", "mixed"),
                    ("int8 dot-product compute", "int8"), ("cooperative matrix", "matrix"),
                    ("matrix", "matrix"), ("global memory bandwidth", "bw"),
                    ("transfer bandwidth", "transfer")]
UNIT_SCALE = {"T": 1000.0, "G": 1.0, "M": 0.001, "K": 1e-6}
CLPEAK3_FLAGS = {"fp32": "--single-precision-compute", "fp16": "--half-precision-compute",
                 "fp64": "--double-precision-compute", "mixed": "--mixed-precision-compute",
                 "int8": "--int8-dot-product-compute", "matrix": "--matrix-compute",
                 "bandwidth": "--global-memory-bandwidth", "transfer": "--transfer-bandwidth"}
CLPEAK1_FLAGS = {"fp32": "--compute-sp", "fp16": "--compute-hp", "fp64": "--compute-dp",
                 "bandwidth": "--global-bandwidth", "transfer": "--transfer-bandwidth"}
CLPEAK3_METRICS = [("fp32", "fp32 compute", "GFLOPS"), ("fp16", "fp16 compute", "GFLOPS"),
                   ("fp64", "fp64 compute", "GFLOPS"), ("mixed", "fp16/fp32 mixed compute", "GFLOPS"),
                   ("matrix", "fp16 matrix (WMMA/coopmat)", "GFLOPS"), ("int8", "int8 dot product", "GOPS"),
                   ("bw", "global memory bandwidth", "GB/s"),
                   ("transfer", "PCIe transfer (best direction)", "GB/s")]


def clpeak3_parse(text: str) -> dict:
    """clpeak 3.x output -> {"Vulkan: <device>": {"fp32": GFLOPS, "bw": GB/s, ...}}.

    Each value is the best vector width in its section; matrix keeps only the fp16 figure."""
    out: dict = {}
    backend = dev = sec = None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"Backend:\s*(.+)", s)
        if m:
            backend, dev, sec = m.group(1).strip(), None, None
            continue
        m = re.match(r"Device\s+\d+:\s*(.+)", s)
        if m and backend:
            dev = f"{backend}: {m.group(1).strip()}"
            out.setdefault(dev, {})
            sec = None
            continue
        if not dev or not s:
            continue
        if ":" not in s:
            low = s.lower()
            sec = next((k for title, k in CLPEAK3_SECTIONS if low.startswith(title)), None)
            continue
        m = re.match(r"([\w ]+?)\s*:\s*([\d.]+)\s*([TGMK])(FLOPS|OPS|B/s)\b", s)
        if m and sec:
            name, v = m.group(1).strip(), float(m.group(2)) * UNIT_SCALE[m.group(3)]
            if sec == "matrix" and name != "fp16":
                continue
            out[dev][sec] = max(out[dev].get(sec, 0.0), v)
    return {d: v for d, v in out.items() if v}


def _clpeak_v3(clp: str) -> bool:
    return "--single-precision-compute" in run([clp, "--help"], timeout=20).output


def _clpeak_devices(clp: str, env: dict | None, g) -> dict:
    """{backend: index} of the benchmarked GPU for each clpeak GPU backend."""
    r = run([clp, "--list-devices"], timeout=60, env=env or None)
    key = (g.name or "").lower().replace("amd radeon ", "").replace("nvidia geforce ", "") if g else ""
    found: dict = {}
    for line in r.output.splitlines():
        m = re.match(r"\s*(vulkan|opencl|cuda|rocm|oneapi):(\d+)\s+(.+)", line)
        if not m:
            continue
        be, idx, desc = m.group(1), m.group(2), m.group(3).lower()
        if be not in found and ((key and key in desc) or "discrete gpu" in desc):
            found[be] = idx
    return found


def run_compute(ctx) -> None:
    clp, cli = T.avail(ctx.tools, "clpeak"), T.avail(ctx.tools, "clinfo")
    if not clp:
        ctx.skipped_phase("gpu_compute", "gpu", "GPU compute", "clpeak not installed", kind="unsupported")
        return
    g = ctx.hw.primary_gpu
    env = {}
    if g and g.vendor in ("AMD", "Intel") and T.avail(ctx.tools, "opencl-mesa"):
        # rusticl is off by default; enable it for this GPU's Mesa driver
        env["RUSTICL_ENABLE"] = "radeonsi" if g.vendor == "AMD" else "iris"
    v3 = _clpeak_v3(clp)
    has_cl = True
    if cli:
        r = run([cli, "-l"], timeout=20, env=env or None)
        ctx.record_tool("clinfo", r.ok)
        has_cl = not (r.ok and "Device" not in r.stdout)
    if not has_cl and not v3:   # clpeak 1.x is OpenCL-only; 3.x can still use Vulkan
        hint = ("install opencl-mesa (Mesa rusticl) or rocm-opencl-runtime" if not env
                else "rusticl is installed but exposed no device")
        ctx.skip_tool("clpeak", "no OpenCL device")
        ctx.skipped_phase("gpu_compute", "gpu", "GPU compute", f"no OpenCL runtime found ({hint})",
                          kind="unsupported")
        return
    if env and has_cl:
        ctx.record_tool("opencl-mesa", True)
    tests = ctx.plan.get("gpu", {}).get("clpeak_tests") or ["fp32", "fp16", "bandwidth"]
    if v3:
        devs = _clpeak_devices(clp, env, g)
        if not devs:
            ctx.skip_tool("clpeak", "clpeak lists no device for the benchmarked GPU")
            ctx.skipped_phase("gpu_compute", "gpu", "GPU compute", "clpeak lists no device for this GPU",
                              kind="unsupported")
            return
        # only the benchmarked GPU (not the iGPU or the CPU backend), only the planned tests
        args = ["--devices", ",".join(f"{b}:{i}" for b, i in devs.items())]
        args += [CLPEAK3_FLAGS[t] for t in tests if t in CLPEAK3_FLAGS]
        apis = " + ".join({"opencl": "OpenCL", "cuda": "CUDA", "rocm": "ROCm"}.get(b, b.capitalize())
                          for b in devs)
        title = f"GPU compute (clpeak: {apis})"
    else:
        args = [CLPEAK1_FLAGS[t] for t in tests if t in CLPEAK1_FLAGS]
        title = "GPU compute (OpenCL)"
    with ctx.phase("gpu_compute", "gpu", title) as ph:
        start_monitors(ctx, "gpu_compute")
        _vendor_post(ctx, ph, "gpu_compute")
        ph.extra["settings"] = {"clpeak": "3" if v3 else "1", "tests": ",".join(tests)}
        n = repeats(ctx)
        outs = []
        for _ in range(n):
            r = ctx.exec([clp, *args], timeout=1200, env=env, raw_name="gpu_compute_clpeak")
            outs.append(r.stdout)
        mark_repeat(ph, n)
        if v3:
            _clpeak3_results(ph, median_merge([clpeak3_parse(o) for o in outs]), r)
            return
        res = {d: v for d, v in median_merge([_clpeak_parse(o) for o in outs]).items() if v}
        if g and len(res) > 1:   # prefer the benchmarked GPU's OpenCL device over the iGPU
            key = (g.name or "").lower().replace("amd radeon ", "")
            match = {d: v for d, v in res.items() if key and key in d.lower()}
            res = match or res
        if not res:
            ph.fail("clpeak", r.describe_failure() if not r.ok else "no results parsed")
            return
        best_dev = max(res, key=lambda d: res[d].get("fp32", 0))
        v = res[best_dev]
        ph.extra["device"] = best_dev
        ph.extra["all_devices"] = res
        ph.add("fp32 compute", v.get("fp32"), "GFLOPS", "clpeak")
        ph.add("fp16 compute", v.get("fp16"), "GFLOPS", "clpeak")
        ph.add("fp64 compute", v.get("fp64"), "GFLOPS", "clpeak")
        ph.add("global memory bandwidth", v.get("bw"), "GB/s", "clpeak")


def median_merge(results: list[dict]) -> dict:
    """{device: {metric: value}} from several runs -> the median of each value (--repeat)."""
    if len(results) == 1:
        return results[0]
    out: dict = {}
    for res in results:
        for dev, vals in res.items():
            for k, v in (vals or {}).items():
                if isinstance(v, (int, float)):
                    out.setdefault(dev, {}).setdefault(k, []).append(v)
    return {d: {k: median(v) for k, v in m.items()} for d, m in out.items()}


def render_size(text: str, pattern: str) -> str | None:
    """The size a tool says it actually rendered at, e.g. '2560x1440' (a tiled window may differ
    from the size asked for, and FPS scales with pixel count)."""
    m = re.search(pattern, strip_ansi(text or ""))
    return f"{m.group(1)}x{m.group(2)}" if m else None


FURMARK_SIZE = r"resolution\s*:\s*(\d+)\s*x\s*(\d+)"
GLMARK2_SIZE = r"Surface Size:\s*(\d+)x(\d+)"
GRAVITYMARK_SIZE = r"Resolution:\s*(\d+)x(\d+)"


def _clpeak3_results(ph, res: dict, r) -> None:
    if not res:
        ph.fail("clpeak", r.describe_failure() if not r.ok else "no results parsed")
        return
    ph.extra["all_devices"] = res
    for dev, v in res.items():
        api = dev.split(":", 1)[0]
        for key, label, unit in CLPEAK3_METRICS:
            if v.get(key):
                ph.add(f"{label} ({api})", v[key], unit, "clpeak")
    if not r.ok:
        ph.note(f"clpeak exited non-zero ({r.describe_failure()}); kept the results it printed")


def run_sustained(ctx) -> None:
    plan = ctx.plan.get("gpu", {})
    total = plan.get("sustained_secs") or ctx.dur(60, 300)
    with ctx.phase("gpu_sustained", "gpu", f"GPU sustained load ({int(total)} s)") as ph:
        ph.extra["settings"] = {"resolution": "x".join(map(str, plan.get("resolution") or [])) or "default",
                                "secs": int(total)}
        start_monitors(ctx, "gpu_sustained")
        _vendor_post(ctx, ph, "gpu_sustained")
        fm = T.avail(ctx.tools, "furmark")
        if fm:
            # fullscreen: a window gets whatever size the window manager tiles it to (1261x688 in one
            # run, 1261x1390 in the next), and FurMark's FPS scales with the pixel count
            w, h = plan.get("resolution") or (1920, 1080)
            cmd = [fm, "--demo", "furmark-vk", "--max-time", str(int(total)), "--fullscreen",
                   "--width", str(w), "--height", str(h), "--no-score-box", "--no-osi", "--title-bar", "0"]
            # not used: --disable-traces and --furmark-vram-test-gb segfault FurMark 2.11 on Linux
            t0 = time.monotonic()
            r = ctx.exec(cmd, timeout=total + 90, env=gpu_env(ctx), raw_name="gpu_sustained_furmark")
            ran = time.monotonic() - t0
            size_ = render_size(r.output, FURMARK_SIZE)
            if size_:
                ph.extra["settings"]["render_size"] = size_
            ph.extra["settings"]["window"] = "fullscreen"
            if ran >= total * 0.7:
                ph.extra["load_tool"] = "furmark"
                ph.extra["no_results_expected"] = True
                _furmark_results(ctx, ph, r.output)
                return
            ph.note(f"FurMark exited after {ran:.0f}s ({r.describe_failure()}); falling back to vkmark loop")
            ph.fail("furmark", f"exited after {ran:.0f}s ({r.describe_failure()})")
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


def parse_furmark(text: str, gpu_name: str | None = None) -> dict:
    """FurMark 2's quick-stats block: FPS min/avg/max, plus max temp / clock of the GPU it used."""
    t = strip_ansi(text)
    out = {}
    m = re.search(r"FPS \(min/avg/max\)\s*:\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", t)
    if m:
        out.update(fps_min=float(m.group(1)), fps_avg=float(m.group(2)), fps_max=float(m.group(3)))
    m = re.search(r"frames\s*:\s*(\d+)", t)
    if m:
        out["frames"] = float(m.group(1))
    # pick the GPU block that was actually loaded (max usage), or the one matching our name
    blocks = re.split(r"^- GPU \d+:", t, flags=re.M)[1:]
    best = None
    for b in blocks:
        usage = num(r"max usage:\s*([\d.]+)", b) or 0
        named = bool(gpu_name and gpu_name.lower().split()[-2:] and
                     all(w in b.lower() for w in gpu_name.lower().split()[-2:]))
        score = (usage, named)
        if best is None or score > best[0]:
            best = (score, b)
    if best:
        b = best[1]
        out["max_temp"] = num(r"max temperature:\s*([\d.]+)", b)
        out["max_clock"] = num(r"max core clock:\s*([\d.]+)", b)
        out["max_usage"] = num(r"max usage:\s*([\d.]+)", b)
    return out


def _furmark_results(ctx, ph, text: str) -> None:
    g = ctx.hw.primary_gpu
    f = parse_furmark(text, g.name if g else None)
    if "fps_avg" not in f:
        ph.note("FurMark ran for the full time but printed no stats block")
        return
    ph.add("avg FPS", f["fps_avg"], "FPS", "furmark")
    ph.add("min FPS", f.get("fps_min"), "FPS", "furmark")
    ph.add("max FPS", f.get("fps_max"), "FPS", "furmark")
    ph.add("max GPU temperature (FurMark's sensor)", f.get("max_temp"), "°C", "furmark", better="info")
    ph.add("max core clock (FurMark's sensor)", f.get("max_clock"), "MHz", "furmark", better="info")


# ------------------------------------------------------------------ reanalysis of stored runs

def _read(path: str) -> str:
    with open(path, errors="replace") as f:
        return f.read()


def _primary(specs: dict, key: str):
    return next((g.get(key) for g in (specs.get("gpu") or {}).get("gpus", []) if g.get("primary")), None)


def reparse(ph: dict, raw_dir: str, specs: dict, add) -> None:
    """Re-read a stored gpu phase's raw output with the current parsers (runs made by older versions)."""
    gname, gpci = _primary(specs, "name"), _primary(specs, "pci")

    def raw(n: str) -> str:
        return os.path.join(raw_dir, f"{n}.txt")
    if ph["name"] == "gpu_sustained" and os.path.exists(raw("gpu_sustained_furmark")):
        f = parse_furmark(_read(raw("gpu_sustained_furmark")), gname)
        add(ph, "avg FPS", f.get("fps_avg"), "FPS", "furmark")
        add(ph, "min FPS", f.get("fps_min"), "FPS", "furmark")
        add(ph, "max FPS", f.get("fps_max"), "FPS", "furmark")
        add(ph, "max GPU temperature (FurMark's sensor)", f.get("max_temp"), "°C", "furmark", "info")
        add(ph, "max core clock (FurMark's sensor)", f.get("max_clock"), "MHz", "furmark", "info")
    if ph["name"] in ("gpu_graphics", "gpu_sustained", "gpu_compute"):
        ph.setdefault("extra", {})["vendor_monitor"] = monitor_findings(raw_dir, ph["name"], gpci)
    if ph["name"] == "gpu_compute" and os.path.exists(raw("gpu_compute_clpeak")) and not ph["results"]:
        # clpeak 3.x output (older versions of this script couldn't parse it); keep only the
        # benchmarked GPU - an unrestricted fallback run also covered the iGPU and the CPU
        res = clpeak3_parse(_read(raw("gpu_compute_clpeak")))
        key = (gname or "").lower().replace("amd radeon ", "").replace("nvidia geforce ", "")
        res = {d: v for d, v in res.items() if key and key in d.lower()}
        if res:
            for dev, v in res.items():
                api = dev.split(":", 1)[0]
                for k, label, unit in CLPEAK3_METRICS:
                    add(ph, f"{label} ({api})", v.get(k), unit, "clpeak")
            ph.setdefault("extra", {})["all_devices"] = res
            ph["failed_tools"] = [t for t in ph.get("failed_tools", []) if t.get("tool") != "clpeak"]
            ph["notes"] = [n for n in ph["notes"] if not n.startswith("clpeak failed")] + [
                "re-parsed clpeak 3.x output; this run's clpeak also benchmarked the iGPU and CPU "
                "(fixed: now only the graphics card runs)"]
            ph["status"] = "ok"


def reparse_render_sizes(ph: dict, raw_dir: str) -> None:
    """The size each GPU tool says it rendered at, read from its raw output (real data, so it may be
    added to the settings of runs made before 0.6.0: they then compare correctly with newer runs).
    Runs after the settings fallback, so it only fills in settings that exist."""
    import glob
    ex = ph.setdefault("extra", {})
    found = {}
    p = os.path.join(raw_dir, "gpu_sustained_furmark.txt")
    if ph["name"] == "gpu_sustained" and os.path.exists(p):
        found["render_size"] = render_size(_read(p), FURMARK_SIZE)
    if ph["name"] == "gpu_graphics":
        p = os.path.join(raw_dir, "gpu_graphics_glmark2.txt")
        if os.path.exists(p):
            found["glmark2_render_size"] = parse_glmark2(_read(p))["size"]
        for p in sorted(glob.glob(os.path.join(raw_dir, "gpu_graphics_gravitymark_*.txt"))):
            size = parse_gravitymark(_read(p))["size"]
            if size:
                found["gravitymark_render_size"] = size
    found = {k: v for k, v in found.items() if v}
    if found and ex.get("settings") is not None:
        for k, v in found.items():
            ex["settings"].setdefault(k, v)
