# sysbench-suite (`hwbench.py`)

One command that logs your hardware, benchmarks the CPU, RAM, storage and GPU, records
temperatures, clocks and power every second, and tells you if anything throttled.

```bash
python3 hwbench.py            # full run, ~45-60 min: every tool, every drive, every GPU renderer
python3 hwbench.py --quick    # quick run, ~10 min: one drive, small sizes, Vulkan only
python3 hwbench.py --only cpu,mem
python3 hwbench.py --skip gpu
python3 hwbench.py --iperf 192.168.1.10          # add a network test against an iperf3 server
python3 hwbench.py --disk-path /mnt/games        # benchmark only this drive
python3 hwbench.py --reanalyse results/<run>      # rebuild findings / cross-checks / reports of an old run
python3 hwbench.py --tool-path furmark=/opt/FurMark2/furmark
```

Python 3 standard library only. Version history and the road to 1.0 are in [CHANGELOG.md](CHANGELOG.md). Arch Linux is assumed for installs (`pacman`, plus `yay`/`paru` for AUR).

## Tool pools

| Pool | Tools | If missing |
|---|---|---|
| **Required** (one per major component) | `lscpu`, `lspci`, `sysbench` (CPU + RAM), `stress-ng` (CPU heat), `fio` (storage), `vkmark` (GPU) | You're asked to install. Say no, and the script exits with code 1. **Nothing is written to disk.** |
| **Optional** | `7zip`, `y-cruncher`, `gcc` (STREAM-style RAM test), `glmark2`, `clpeak` + `clinfo` + `opencl-mesa` (rusticl), FurMark 2, GravityMark, `iperf3`, `turbostat`, `smartctl`, `dmidecode`, `vulkaninfo`, `eglinfo` | You're asked once (all / none / choose each). Declined tools are skipped. |
| **Hardware-specific** | `nvidia-smi`, `amdgpu_top`, `intel_gpu_top`, `nvme-cli` | Skipped silently when you don't have that hardware. If you do, they're offered like optional tools. |

- If you skip a component (for example `--skip gpu`), its required tool isn't demanded.
- `--yes` installs everything without asking. `--no-install` never installs.
- Without a terminal, `--no-install` is the default.
- Tools that need root (`dmidecode`, `smartctl`, `turbostat`) use sudo if you allow it. Otherwise the extra detail they give is just left out.

## Unattended, hardware-driven runs

After the install / sudo questions at the start, nothing needs input: there are no dashboards, score boxes or windows to click.
- **GravityMark:** the AUR `gravitymark` command opens a web dashboard (`Browser.x64` on localhost). The script runs the real `GravityMark.x64` directly, with `-close 1`, and never starts the dashboard.
- **FurMark:** runs with `--no-score-box`. Its `--furmark-vram-test-gb` and `--disable-traces` options crash FurMark 2.11 on Linux, so they're not used.
- **Root monitors:** turbostat runs through `sudo -n` in the script's own terminal session, because sudo's cached password is tied to the terminal.

Before benchmarking, `suite/plan.py` picks each tool's options from the detected hardware. Every choice and its reason are listed in the report's **Run plan** section.

| | Full run | `--quick` |
|---|---|---|
| CPU | sysbench, 7-Zip, y-cruncher (largest size that fits in RAM), stress-ng 300 s + a 60 s every-method pass | small sizes, 60 s |
| RAM | STREAM-style arrays sized well past the L3 cache, sysbench kept only as a cross-check | smaller arrays |
| Storage | **every drive** with a writable mount; file 2x RAM (max 16 GiB, trimmed to free space); 90 s sequential write | one drive, 1 GiB |
| GPU | vkmark + glmark2 at the monitor's native size; GravityMark in every renderer the GPU supports (Vulkan, compute, mesh shader, ray tracing, OpenGL); clpeak on the graphics card only, through Vulkan and OpenCL (fp32/fp16/fp64/mixed/int8/matrix, VRAM + PCIe bandwidth; clpeak 1.x and 3.x both supported, rusticl auto-enabled); FurMark at native size for 300 s | 720p, Vulkan only, 60 s |

## Cross-checks: which number to trust

When two tools measure the same thing, the report compares them in a **Cross-checks** section. For each comparison it shows:
- every tool's value;
- the most trustworthy source (★) and why;
- each value's gap from the ★ value;
- any value that's physically impossible (✖, for example above the RAM's theoretical bandwidth of MT/s × 8 bytes × channels).

Current checks:
- memory bandwidth: STREAM vs sysbench;
- CPU scaling per physical core: sysbench vs 7-Zip;
- CPU clock and power: turbostat vs sensors;
- GPU temperature, clock and power: sensors vs amdgpu_top vs FurMark;
- disk throughput: fio vs the kernel's own disk counters;
- GPU scores: listed only, because they aren't comparable with each other.

Disagreements also appear in the findings list.

## Coverage: nothing silently skipped

Every tool's outcome is recorded: ran, partial, failed (with the reason), skipped (with the reason), not installed, or no hardware. The report's **Coverage** table shows them all. An installed tool that no phase used shows as `NOT RUN`, which would be a bug.

Results can't overwrite each other:
- each drive gets its own phases (`disk_<dev>_<job>`);
- a duplicate tool+metric within a phase is kept as `#2` rather than replaced.

## Output: `results/<timestamp>/`

| File | When |
|---|---|
| `report.md`, `report.json` | rewritten in the background after every phase, so you can `watch cat` them during a run |
| `samples.csv` | one row per second: every temperature, clock, power, load and disk counter |
| `raw/` | the raw output of every tool |
| `report.html` | built at the end and opened automatically: charts, findings, results, and comparison with your last run |

## Throttle detection

For each sustained-load phase, the script compares the first ~15 s against the heat-soaked second half. Each finding is rated **OK / Info / Warning / Throttling**.

- **CPU:**
  - clock drop more than 7% near Tjmax: thermal throttling;
  - clock drop with package power held flat: power-limit throttling;
  - time spent at Tjmax;
  - stress-ng throughput decay;
  - configured caps (scaling_max_freq, boost off, power-saving EPP).
- **GPU:**
  - throttle reasons are split into thermal/hardware (throttling) and power/current (PPT/TDC/EDC: info, meaning the card is using its full power budget). `*_CPU` reasons from an APU's iGPU are ignored. amdgpu_top reports every AMD device, so reasons are filtered by the benchmarked card's PCI address;
  - hotspot temperature near its critical limit;
  - core clock drop more than 10% while busy;
  - running at the power cap (reported as normal behaviour);
  - PCIe link below max speed/width under load;
- **Storage:**
  - drive temperature reaching its throttle threshold;
  - write speed collapsing. This is told apart from SLC cache exhaustion by temperature.
- **System:** swapping during a phase, and a busy system during the idle baseline.

## Cleanup

All scratch files go in temporary directories that are removed on exit, including on Ctrl-C and SIGTERM:
- the fio test file (in a hidden `.hwbench-fio-*` folder on each tested drive);
- tool working files, including y-cruncher's `Pi - *.txt` validation file.

Kept: `results/`, any packages installed, and the compiled STREAM-style binary in `~/.cache/sysbench-suite/`.

## Notes

- `vendor/stream_lite.c` is an independent STREAM-style implementation (Copy/Scale/Add/Triad). Report its numbers as "STREAM-style", not as official STREAM results.
- **Integrated vs dedicated graphics:** each GPU is classified from sysfs. On AMD, a dedicated card has its own VRAM chips (`mem_info_vram_vendor`) and a board type; an integrated GPU has neither, because its "VRAM" is borrowed from system RAM. NVIDIA is always dedicated. Intel's built-in graphics always sits at PCI `00:02.0`. Exact AMD model names come from libdrm's `amdgpu.ids` table, so you see "RX 7800 XT" rather than "7700 XT / 7800 XT". The terminal, reports and charts label which GPU is which and explain why two show up.
- Mesa is pointed at the discrete GPU (`MESA_VK_DEVICE_SELECT`, `DRI_PRIME`), so on a CPU with an iGPU the benchmark doesn't run on the iGPU.

## Comparing with earlier runs

Each report compares results with the previous completed run (same mode, quick or full). Phases record the settings
that change their numbers (resolution, test length, STREAM size, fio file size, filesystem). When those differ, or
the older run didn't record them, the result shows `≠ settings` with the reason instead of a misleading percentage.

