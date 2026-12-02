# System benchmark — testhost

**Started:** 2026-12-01 14:14:32  
**Mode:** quick  
**Status:** complete (finished 2026-12-01T14:17:25)

*Telemetry: 173 sensor samples every 1.0 s, none late; sampler 0.22% of one core; 8 live report writes, avg 1.9 ms.*

> **No throttling detected**

## Throttling & findings

| | Component | Finding | Confidence | Details |
|---|---|---|---|---|
| ✓ ok | CPU | CPU clocks held steady under sustained load | confirmed | all-core clock 4977 MHz fresh → 4976 MHz heat-soaked (+0.0%), peak 60 °C (limit 95 °C).<br>*Evidence:* fresh_mhz 4977, soaked_mhz 4976, drop_pct 0.02, drop_threshold_pct 7, peak_c 60.5, limit_c 95, throughput_change_pct -0.05<br>*Rule:* cpu.sustained_clock_drop |

Confidence: confirmed = two independent signals agree, or read directly; probable = one strong signal; possible = one signal, cause guessed; inconclusive = the signals contradict each other. Diagnostic rules v1.

## Hardware

| Part | Details |
|---|---|
| System | Omarchy, kernel 7.2.15-4-omarchy, wayland |
| Motherboard | Micro-Star International Co., Ltd. B650 GAMING PLUS WIFI (MS-7E26) (BIOS American Megatrends International, LLC. 1.O2 07/06/2026) |
| CPU | AMD Ryzen 7 9700X 8-Core Processor — 8 cores / 16 threads, up to 5582 MHz |
| CPU cache & policy | L2 8 MiB (8 instances), L3 32 MiB (1 instance); amd-pstate-epp / performance / EPP performance / boost on |
| Memory | 30.3 GiB total, 60.5 GiB swap (DIMM details: needs root (dmidecode) - sudo not available) |
| Graphics card | AMD Radeon RX 7800 XT — 16.0 GiB VRAM, core up to 2124 MHz, power cap 212 W, PCIe 16 GT/s x16 — benchmarked |
| Integrated graphics | AMD Radeon Graphics — built into the CPU; uses 512.0 MiB reserved from system RAM (no VRAM of its own), core up to 2200 MHz |
| Why two GPUs? | Your CPU has graphics built in (AMD Radeon Graphics), separate from your graphics card (AMD Radeon RX 7800 XT). You have one graphics card; the GPU benchmarks run on it, and charts and results labelled 'GPU' refer to it. |
| Vulkan device | AMD Radeon RX 7800 XT (RADV NAVI32) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Vulkan device | AMD Ryzen 7 9700X 8-Core Processor (RADV RAPHAEL_MENDOCINO) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Disk nvme0n1 | Samsung SSD 990 PRO 1TB — 931.5 GiB, nvme |
| Disk nvme1n1 | KINGSTON SNV2S2000G — 1.8 TiB, nvme |
| Network enp14s0 | Realtek Semiconductor Co., Ltd. RTL8125 2.5GbE Controller (rev 05) — Ethernet, driver r8169, link 1000 Mbit/s |
| Network wlp15s0 | MEDIATEK Corp. MT7922 802.11ax PCI Express Wireless Network Adapter — Wi-Fi, driver mt7921e, up |

## Before the run

- Background load over 5 s: CPU 1%, GPU 2%
- Power: driver amd-pstate-epp, governor performance, EPP performance, profile performance, boost on
- CPU vulnerabilities: 5 mitigated, 0 vulnerable, 14 not affected
- Memory: 13.8 GiB available

## Benchmark results

Units: MB, GB = 10^6, 10^9 bytes; MiB, GiB = 2^20, 2^30 bytes; Mbit/s, Gbit/s = 10^6, 10^9 bits/s. ± is the spread (coefficient of variation) of the per-second or per-repetition values; 'usual' is the range over your last comparable runs.

| Phase | Status | Tool | Metric | Result | vs last run |
|---|---|---|---|---|---|
| Idle baseline | ok | sensors | CPU temp (avg) | 43.18 °C |  |
|  |  | sensors | GPU hotspot (avg) | 43 °C |  |
|  |  | sensors | GPU edge (avg) | 36 °C |  |
|  |  | sensors | CPU clock (avg) | 1,906 MHz |  |
|  |  | sensors | CPU load (avg) | 1.07 % |  |
| CPU single-thread | ok | sysbench | events/s (1 thread) | 2,447 events/s ±0.5% |  |
|  |  | 7zip | total rating | 10,973 MIPS |  |
|  |  | y-cruncher | pi 25m time | 1.38 s |  |
| CPU multi-thread (16 threads) | ok | sysbench | events/s (16 threads) | 19,849 events/s ±0.2% |  |
|  |  | sysbench | scaling vs 1 thread | 8.11 x |  |
|  |  | sysbench | scaling efficiency per core | 101 % |  |
|  |  | sysbench | SMT uplift | 1.39 % |  |
|  |  | 7zip | total rating | 115,168 MIPS |  |
|  |  | y-cruncher | pi 100m time | 1.47 s |  |
|  |  | y-cruncher | multi-core efficiency | 83.76 % |  |
| Cooling down before CPU sustained load | ok | sensors | wait time | 17 s |  |
| CPU sustained load (60 s, stress-ng) | ok | stress-ng | bogo-ops/s (first 10 s) | 12,592 ops/s |  |
|  |  | stress-ng | bogo-ops/s (last 10 s) | 12,585 ops/s |  |
|  |  | stress-ng | bogo-ops/s (average) | 12,594 ops/s ±0.1% |  |
|  |  | stress-ng | throughput change | -0.05 % |  |
| Cooldown | ok | sensors | CPU temp (end) | 46.03 °C |  |
|  |  | sensors | GPU hotspot (end) | 43.33 °C |  |
|  |  | sensors | GPU edge (end) | 37 °C |  |
|  |  | sensors | CPU clock (end) | 1,549 MHz |  |
|  |  | sensors | CPU load (end) | 0.77 % |  |
|  |  | sensors | CPU time to idle+3 °C | 16.01 s |  |

## Cross-checks (same quantity, different tools)

When several tools measure the same thing, they're compared here. ★ marks the most trustworthy source; ✖ marks a value that's physically impossible for this hardware.

### ✓ CPU multi-core scaling (per physical core)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sysbench | per-core scaling | 101 % |  | prime-number loop, pure integer ALU work |
|  | 7zip | per-core scaling | 131 % | +29.4% | compression/decompression, cache and branch heavy (benefits most from SMT) |

**Verdict:** 100% = each physical core adds one full single-thread's worth of work; anything above 100% is the SMT (hyper-threading) bonus. Workloads differ in how much SMT helps - integer loops (sysbench) gain little, cache/branch-heavy code (7-Zip) gains a lot - so these are expected to differ and neither is wrong.

## Temperatures & clocks by phase (peak / average)

GPU columns are the AMD Radeon RX 7800 XT (graphics card).

| Phase | CPU °C | CPU MHz | GPU hotspot °C | GPU edge °C | GPU MHz | GPU W | nvme0n1 °C | nvme1n1 °C |
|---|---|---|---|---|---|---|---|---|
| Idle baseline | 45.8 / 43.2 | 3212 / 1905.8 | 43 / 43 | 36 / 36 | 32 / 25.9 | 29 / 27.6 | 32.9 / 32.9 | 35.9 / 35.9 |
| CPU single-thread | 64.6 / 53.4 | 5558 / 1961 | 43 / 43 | 36 / 36 | 40 / 28.6 | 29 / 26 | 33.9 / 33.1 | 35.9 / 35.9 |
| CPU multi-thread (16 threads) | 68.4 / 61.8 | 5494 / 4995.3 | 43 / 43 | 36 / 36 | 37 / 30.1 | 29 / 27.3 | 33.9 / 33.6 | 35.9 / 35.9 |
| Cooling down before CPU sustained load | 71.5 / 55.2 | 3095 / 1853.5 | 43 / 43 | 36 / 36 | 34 / 28.2 | 29 / 28 | 33.9 / 33.9 | 35.9 / 35.9 |
| CPU sustained load (60 s, stress-ng) | 60.5 / 59.5 | 4992 / 4974.8 | 44 / 43.2 | 37 / 36.3 | 46 / 27.6 | 30 / 27.7 | 33.9 / 33.9 | 35.9 / 35.9 |
| Cooldown | 57.9 / 50.1 | 2036 / 1688.3 | 44 / 43.5 | 37 / 37 | 28 / 24.5 | 29 / 27.1 | 33.9 / 33.9 | 36.9 / 36.4 |

## Coverage (did every tool run?)

| Component | Tool | Pool | Outcome | Detail |
|---|---|---|---|---|
| cpu | 7zip | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| cpu | stress-ng | required | ran | CPU sustained load (60 s, stress-ng) |
| cpu | sysbench | required | ran | CPU multi-thread (16 threads), CPU single-thread |
| cpu | turbostat | optional | skipped | cpu_multi: needs root - sudo not available; cpu_sustained: needs root - sudo not available |
| cpu | y-cruncher | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| disk | filefrag | optional | not-needed | disk benchmarks not selected |
| disk | fio | required | not-needed | disk benchmarks not selected |
| disk | nvme-cli | hardware-specific | not-needed | disk benchmarks not selected |
| gpu | amdgpu_top | hardware-specific | not-needed | gpu benchmarks not selected |
| gpu | clinfo | optional | not-needed | gpu benchmarks not selected |
| gpu | clpeak | optional | not-needed | gpu benchmarks not selected |
| gpu | furmark | optional | not-needed | gpu benchmarks not selected |
| gpu | glmark2 | optional | not-needed | gpu benchmarks not selected |
| gpu | gravitymark | optional | not-needed | gpu benchmarks not selected |
| gpu | intel_gpu_top | hardware-specific | no-hardware | no Intel GPU detected |
| gpu | nvidia-smi | hardware-specific | no-hardware | no NVIDIA GPU detected |
| gpu | opencl-mesa | optional | not-needed | gpu benchmarks not selected |
| gpu | vkmark | required | not-needed | gpu benchmarks not selected |
| mem | gcc | optional | not-needed | mem benchmarks not selected |
| net | ethtool | optional | not-needed | net benchmarks not selected |
| net | iperf3 | optional | not-needed | net benchmarks not selected |
| net | iproute2 | required | not-needed | net benchmarks not selected |
| net | iw | hardware-specific | not-needed | net benchmarks not selected |

## Run plan (options chosen from your hardware)

| Component | Option | Value and why |
|---|---|---|
| method | order | short tests first, sustained tests last - CPU / memory / disk / GPU / network tests run while everything is cool; the CPU and GPU heat-soak tests come last so no short test inherits their heat |
| method | settle | until within 3 °C of idle, max 60 s - before each sustained test, wait for the CPU (and GPU) to cool back to the idle baseline |
| method | repeat | 1 - short tests run once; their spread comes from per-second data within the run |
| method | unstable_cv | 5% - results whose spread (coefficient of variation) is above this are marked low confidence |
| cpu | threads | 16 - all logical CPUs |
| cpu | cores | 8 - physical cores (lscpu); used for per-core scaling efficiency |
| cpu | sysbench_secs | 10 - quick |
| cpu | ycruncher_multi | 100m - quick run |
| cpu | ycruncher_single | 25m - single-thread size, a few seconds |
| cpu | stress_secs | 60 - quick |
| cpu | stress_methods | matrixprod - matrixprod is a steady FPU/cache heat load; 'all' then cycles every CPU stressor (full run) |
| cpu | stress_all_secs | 60 - second pass with every stressor method |

## Tools

| Pool | Tool | Status | Used for | Detail |
|---|---|---|---|---|
| required | lscpu | found | CPU inventory | util-linux 2.42.4-1 |
| required | lspci | found | PCI / GPU inventory | pciutils 3.15.0-1 |
| required | sysbench | found | CPU single/multi-thread score + RAM bandwidth | sysbench 1.0.20-2 |
| required | stress-ng | found | sustained CPU load for the thermal throttle test | stress-ng 0.22.01-1 |
| required | fio | not-needed | storage throughput & IOPS | disk benchmarks not selected |
| required | vkmark | not-needed | Vulkan GPU benchmark (works on AMD / NVIDIA / Intel) | gpu benchmarks not selected |
| required | iproute2 | not-needed | ip / ss / nstat / tc: routes, sockets, kernel network counters, queueing disciplines | net benchmarks not selected |
| optional | 7zip | found | second CPU score (7-Zip MIPS) | 7zip 26.04-1 |
| optional | y-cruncher | found | pi computation benchmark (CPU + memory) | y-cruncher 0.8.7.9547-1 |
| optional | gcc | not-needed | compiles the bundled STREAM-style memory bandwidth test | mem benchmarks not selected |
| optional | glmark2 | not-needed | OpenGL GPU score | gpu benchmarks not selected |
| optional | clinfo | not-needed | detects an OpenCL runtime for clpeak | gpu benchmarks not selected |
| optional | clpeak | not-needed | GPU compute GFLOPS / bandwidth | gpu benchmarks not selected |
| optional | opencl-mesa | not-needed | OpenCL runtime (Mesa rusticl) so clpeak can run on AMD / Intel GPUs | gpu benchmarks not selected |
| optional | furmark | not-needed | FurMark 2 GPU stress (best sustained heat load) | gpu benchmarks not selected |
| optional | gravitymark | not-needed | cross-platform GPU score | gpu benchmarks not selected |
| optional | filefrag | not-needed | checks how the fio test file landed on disk (e.g. compressed extents on btrfs) | disk benchmarks not selected |
| optional | iperf3 | not-needed | TCP/UDP throughput: loopback stack test always, a real server with --iperf HOST | net benchmarks not selected |
| optional | ethtool | not-needed | NIC link modes, driver/firmware, error counters, offloads, ring buffers, self-test | net benchmarks not selected |
| optional | turbostat | found | CPU package power / busy MHz (needs root) | turbostat 7.2.11-1 |
| optional | smartctl | found | drive health / wear (needs root) | smartmontools 7.5-2 |
| optional | dmidecode | found | RAM stick speed / part numbers (needs root) | dmidecode 3.7-1 |
| optional | vulkaninfo | found | Vulkan driver info | vulkan-tools 1.4.363.0-1 |
| optional | eglinfo | found | OpenGL/EGL driver info (Wayland) | mesa-utils 9.0.0-7 |
| hardware-specific | nvidia-smi | no-hardware | NVIDIA clocks / power / throttle reasons | no NVIDIA GPU detected |
| hardware-specific | amdgpu_top | not-needed | AMD GPU metrics incl. throttle status | gpu benchmarks not selected |
| hardware-specific | intel_gpu_top | no-hardware | Intel GPU engine / frequency metrics | no Intel GPU detected |
| hardware-specific | nvme-cli | not-needed | NVMe SMART log & temperature thresholds | disk benchmarks not selected |
| hardware-specific | iw | not-needed | Wi-Fi signal, bitrate and frequency | net benchmarks not selected |

## Files

- `samples.csv` — every sensor reading, once per second
- `raw/` — raw output of every tool
- `report.json` — everything in this report, machine-readable
- `report.html` — charts (written when the run finishes)
