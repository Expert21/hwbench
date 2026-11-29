# sysbench-suite (`hwbench.py`)

One command that logs your hardware, benchmarks the CPU, RAM, storage and GPU, records
temperatures, clocks and power every second, and tells you if anything throttled.

```bash
python3 hwbench.py            # full run, ~20-30 min (longer sustained loads catch heat-soak throttling)
python3 hwbench.py --quick    # quick run, ~8-10 min
python3 hwbench.py --only cpu,mem
python3 hwbench.py --skip gpu
python3 hwbench.py --iperf 192.168.1.10          # add a network test against an iperf3 server
python3 hwbench.py --disk-path /mnt/games        # benchmark a different drive
python3 hwbench.py --tool-path furmark=/opt/FurMark2/furmark
```

Python 3 standard library only. Arch Linux is assumed for installs (`pacman`, plus `yay`/`paru` for AUR).

## Tool pools

| Pool | Tools | If missing |
|---|---|---|
| **Required** (one per major component) | `lscpu`, `lspci`, `sysbench` (CPU + RAM), `stress-ng` (CPU heat), `fio` (storage), `vkmark` (GPU) | You're asked to install. Say no, and the script exits with code 1. **Nothing is written to disk.** |
| **Optional** | `7zip`, `y-cruncher`, `gcc` (STREAM-style RAM test), `glmark2`, `clpeak` + `clinfo`, FurMark 2, GravityMark, `iperf3`, `turbostat`, `smartctl`, `dmidecode`, `vulkaninfo`, `eglinfo` | You're asked once (all / none / choose each). Declined tools are skipped. |
| **Hardware-specific** | `nvidia-smi`, `amdgpu_top`, `intel_gpu_top`, `nvme-cli` | Skipped silently when you don't have that hardware. If you do, they're offered like optional tools. |

- If you skip a component (for example `--skip gpu`), its required tool isn't demanded.
- `--yes` installs everything without asking. `--no-install` never installs.
- Without a terminal, `--no-install` is the default.
- Tools that need root (`dmidecode`, `smartctl`, `turbostat`) use sudo if you allow it. Otherwise the extra detail they give is just left out.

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
  - hotspot temperature near its critical limit;
  - core clock drop more than 10% while busy;
  - running at the power cap (reported as normal behaviour);
  - PCIe link below max speed/width under load;
  - throttle reasons from `nvidia-smi` / `amdgpu_top`.
- **Storage:**
  - drive temperature reaching its throttle threshold;
  - write speed collapsing. This is told apart from SLC cache exhaustion by temperature.
- **System:** swapping during a phase, and a busy system during the idle baseline.

## Cleanup

All scratch files go in temporary directories that are removed on exit, including on Ctrl-C and SIGTERM:
- the fio test file (inside `--disk-path`);
- tool working files.

Kept: `results/`, any packages installed, and the compiled STREAM-style binary in `~/.cache/sysbench-suite/`.

## Notes

- `vendor/stream_lite.c` is an independent STREAM-style implementation (Copy/Scale/Add/Triad). Report its numbers as "STREAM-style", not as official STREAM results.
- **Integrated vs dedicated graphics:** each GPU is classified from sysfs. On AMD, a dedicated card has its own VRAM chips (`mem_info_vram_vendor`) and a board type; an integrated GPU has neither, because its "VRAM" is borrowed from system RAM. NVIDIA is always dedicated. Intel's built-in graphics always sits at PCI `00:02.0`. Exact AMD model names come from libdrm's `amdgpu.ids` table, so you see "RX 7800 XT" rather than "7700 XT / 7800 XT". The terminal, reports and charts label which GPU is which and explain why two show up.
- Mesa is pointed at the discrete GPU (`MESA_VK_DEVICE_SELECT`, `DRI_PRIME`), so on a CPU with an iGPU the benchmark doesn't run on the iGPU.
