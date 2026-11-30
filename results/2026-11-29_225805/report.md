# System benchmark — isaiahPC

**Started:** 2026-11-29 22:58:05  
**Mode:** full  
**Status:** complete (finished 2026-11-29T23:02:35)

> **No hard throttling detected; 2 warnings to review**

## Throttling & findings

| | Component | Finding | Details |
|---|---|---|---|
| ⚠ warning | Memory | RAM is running below its rated speed | configured 4800 MT/s vs 6000 MT/s rated (from the part number '6000 Series'). Enable EXPO / XMP in the BIOS to run it at the rated speed. |
| ⚠ warning | Network | Network step failed: ICMP echo (ping) | Evidence: 30 echo requests sent, 0 replies, no ICMP errors came back either: the requests were silently dropped. Steps that worked: Route to server, TCP connection to port 5201 (iperf3), iperf3 upload, 1 stream, iperf3 download, 1 stream, iperf3 upload, 4 streams, iperf3 download, 4 streams. Likely meaning: The server is up (accepted the TCP connection) but silently drops ICMP echo requests. That is what a host firewall rule does. Only ping is affected; TCP traffic and the throughput results are not. |
| ✓ ok | Network | Network upload reaches link speed | best upload 938 Mbit/s = 100% of the 941 Mbit/s TCP maximum of a 1000 Mb/s link. |
| ✓ ok | Network | Network download reaches link speed | best download 934 Mbit/s = 99% of the 941 Mbit/s TCP maximum of a 1000 Mb/s link. |

## Hardware

| Part | Details |
|---|---|
| System | Omarchy, kernel 7.2.15-4-omarchy, wayland |
| Motherboard | Micro-Star International Co., Ltd. B650 GAMING PLUS WIFI (MS-7E26) (BIOS American Megatrends International, LLC. 1.O2 07/06/2026) |
| CPU | AMD Ryzen 7 9700X 8-Core Processor — 8 cores / 16 threads, up to 5582 MHz |
| CPU cache & policy | L2 8 MiB (8 instances), L3 32 MiB (1 instance); amd-pstate-epp / performance / EPP performance / boost on |
| Memory | 30.3 GiB total, 60.5 GiB swap; 2× 16 GiB DDR5 @ 4800 MT/s (Patriot 6000 Series) |
| Graphics card | AMD Radeon RX 7800 XT — 16.0 GiB VRAM, core up to 2124 MHz, power cap 212 W, PCIe 16 GT/s x16 — benchmarked |
| Integrated graphics | AMD Radeon Graphics — built into the CPU; uses 512.0 MiB reserved from system RAM (no VRAM of its own), core up to 2200 MHz |
| Why two GPUs? | Your CPU has graphics built in (AMD Radeon Graphics), separate from your graphics card (AMD Radeon RX 7800 XT). You have one graphics card; the GPU benchmarks run on it, and charts and results labelled 'GPU' refer to it. |
| Vulkan device | AMD Radeon RX 7800 XT (RADV NAVI32) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Vulkan device | AMD Ryzen 7 9700X 8-Core Processor (RADV RAPHAEL_MENDOCINO) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Disk nvme1n1 | Samsung SSD 990 PRO 1TB — 931.5 GiB, nvme, 0% worn, 817 h powered on, SMART PASSED |
| Disk nvme0n1 | KINGSTON SNV2S2000G — 1.8 TiB, nvme, 3% worn, 16360 h powered on, SMART PASSED |

## Benchmark results

Compared with the previous run from 2026-11-29 21:37:35.

| Phase | Status | Tool | Metric | Result | vs last run |
|---|---|---|---|---|---|
| Idle baseline | ok | sensors | CPU temp (avg) | 38.15 °C | +0.1% |
|  |  | sensors | GPU hotspot (avg) | 33.12 °C | -4.3% |
|  |  | sensors | GPU edge (avg) | 27.57 °C | -1.5% |
|  |  | sensors | CPU clock (avg) | 2,016 MHz | -1.0% |
|  |  | sensors | CPU load (avg) | 0.78 % | +0.3 pts |
| Network throughput to 192.168.4.26 | partial | iperf3 | upload (1 stream) | 927 Mbit/s |  |
|  |  | iperf3 | upload retransmits (1 stream) | 0 packets |  |
|  |  | iperf3 | download (1 stream) | 934 Mbit/s |  |
|  |  | iperf3 | upload (4 streams) | 938 Mbit/s |  |
|  |  | iperf3 | upload retransmits (4 streams) | 0 packets |  |
|  |  | iperf3 | download (4 streams) | 934 Mbit/s |  |
|  |  | iperf3 | latency idle (TCP RTT min) | 1.12 ms |  |
|  |  | iperf3 | latency under load (TCP RTT avg, 1 stream) | 1.14 ms |  |
|  |  | iperf3 | latency under load (TCP RTT avg, 4 streams) | 2.71 ms |  |
| | | | note | failed step(s): ICMP echo (ping) - see Network test steps | |
| Cooldown | ok | sensors | CPU temp (end) | 38.1 °C | ≠ settings |
|  |  | sensors | GPU hotspot (end) | 36 °C | ≠ settings |
|  |  | sensors | GPU edge (end) | 29.05 °C | ≠ settings |
|  |  | sensors | CPU clock (end) | 1,688 MHz | ≠ settings |
|  |  | sensors | CPU load (end) | 0.61 % | ≠ settings |
|  |  | sensors | CPU time to idle+3 °C | 0 s |  |
| | | | vs last run | not compared: settings changed (after cpu,disk,gpu,mem -> net) | |

## Network test steps (Network throughput to 192.168.4.26)

Each part of the network test on its own, lowest layer first, with exactly what was sent and what came back.

| # | Step | Result | Evidence |
|---|---|---|---|
| 1 | Route to server | ✓ ok | via enp14s0 (from the run plan; gateway not recorded by this run) |
| 2 | ICMP echo (ping) | ✖ FAILED | 30 echo requests sent, 0 replies, no ICMP errors came back either: the requests were silently dropped |
| 3 | Link-layer neighbour (ARP) | – skipped | not recorded by this run (added in 0.3.1-2) |
| 4 | TCP connection to port 5201 (iperf3) | ✓ ok | 192.168.4.31:45700 → 192.168.4.26:5201 connected |
| 5 | Server identity | – skipped | not requested by this run (added in 0.3.1-2), so the server's OS is unknown |
| 6 | iperf3 upload, 1 stream | ✓ ok | 927 Mbit/s, 0 retransmits |
| 7 | iperf3 download, 1 stream | ✓ ok | 934 Mbit/s |
| 8 | iperf3 upload, 4 streams | ✓ ok | 938 Mbit/s, 0 retransmits |
| 9 | iperf3 download, 4 streams | ✓ ok | 934 Mbit/s |

## Cross-checks (same quantity, different tools)

When several tools measure the same thing, they're compared here. ★ marks the most trustworthy source; ✖ marks a value that's physically impossible for this hardware.

### ✓ Network throughput vs link

Hardware ceiling: **941 Mbit/s**. 1000 Mb/s link on enp14s0 minus Ethernet/IP/TCP overhead.

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | iperf3 | upload (1 stream) | 927 Mbit/s |  | TCP payload actually delivered; 98% of the TCP maximum |
|  | iperf3 | download (1 stream) | 934 Mbit/s | +0.8% | TCP payload actually delivered; 99% of the TCP maximum |
|  | iperf3 | upload (4 streams) | 938 Mbit/s | +1.2% | TCP payload actually delivered; 100% of the TCP maximum |
|  | iperf3 | download (4 streams) | 934 Mbit/s | +0.8% | TCP payload actually delivered; 99% of the TCP maximum |

**Verdict:** Upload, download and stream counts measure different things, so they aren't compared with each other; each is shown against the link's TCP maximum.

## Temperatures & clocks by phase (peak / average)

GPU columns are the AMD Radeon RX 7800 XT (graphics card).

| Phase | CPU °C | CPU MHz | GPU hotspot °C | GPU edge °C | GPU MHz | GPU W | nvme0n1 °C | nvme1n1 °C |
|---|---|---|---|---|---|---|---|---|
| Idle baseline | 39.2 / 38.1 | 4195 / 2016.2 | 34 / 33.1 | 28 / 27.6 | 8 / 3.7 | 24 / 10.1 | 31.9 / 31.9 | 29.9 / 29.9 |
| Network throughput to 192.168.4.26 | 39.9 / 38.9 | 4946 / 1899 | 36 / 34.9 | 29 / 28.5 | 16 / 3.5 | 28 / 21.3 | 32.9 / 32 | 29.9 / 29.9 |
| Cooldown | 41.8 / 38.7 | 5253 / 1668 | 36 / 36 | 30 / 29 | 8 / 3.4 | 27 / 21.4 | 32.9 / 32 | 29.9 / 29.7 |

## Coverage (did every tool run?)

| Component | Tool | Pool | Outcome | Detail |
|---|---|---|---|---|
| cpu | 7zip | optional | not-needed | cpu benchmarks not selected |
| cpu | stress-ng | required | not-needed | cpu benchmarks not selected |
| cpu | sysbench | required | not-needed | cpu benchmarks not selected |
| cpu | turbostat | optional | not-needed | cpu benchmarks not selected |
| cpu | y-cruncher | optional | not-needed | cpu benchmarks not selected |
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
| net | iperf3 | optional | ran | Network throughput to 192.168.4.26 |

## Run plan (options chosen from your hardware)

| Component | Option | Value and why |
|---|---|---|
| cpu | cores | 8 |
| cpu | threads | 16 |
| net | host | 192.168.4.26 |
| net | iface | enp14s0 - interface the kernel routes to the server through |
| net | link_mbps | 1000 - negotiated link speed of enp14s0 (sysfs) |
| net | tcp_max_mbps | 941 - best possible TCP throughput on a 1000 Mb/s link with MTU 1500 after Ethernet/IP/TCP overhead |
| net | secs | 30 - per direction and stream count; first 2 s (TCP ramp-up) omitted |
| net | streams | 1, 4 - 1 stream = one connection's speed; 4 parallel streams = what the link can carry (full run) |
| net | ping_count | 30 - latency / jitter / packet loss samples |

## Tools

| Pool | Tool | Status | Used for | Detail |
|---|---|---|---|---|
| required | lscpu | found | CPU inventory | util-linux 2.42.4-1 |
| required | lspci | found | PCI / GPU inventory | pciutils 3.15.0-1 |
| required | sysbench | not-needed | CPU single/multi-thread score + RAM bandwidth | cpu benchmarks not selected |
| required | stress-ng | not-needed | sustained CPU load for the thermal throttle test | cpu benchmarks not selected |
| required | fio | not-needed | storage throughput & IOPS | disk benchmarks not selected |
| required | vkmark | not-needed | Vulkan GPU benchmark (works on AMD / NVIDIA / Intel) | gpu benchmarks not selected |
| optional | 7zip | not-needed | second CPU score (7-Zip MIPS) | cpu benchmarks not selected |
| optional | y-cruncher | not-needed | pi computation benchmark (CPU + memory) | cpu benchmarks not selected |
| optional | gcc | not-needed | compiles the bundled STREAM-style memory bandwidth test | mem benchmarks not selected |
| optional | glmark2 | not-needed | OpenGL GPU score | gpu benchmarks not selected |
| optional | clinfo | not-needed | detects an OpenCL runtime for clpeak | gpu benchmarks not selected |
| optional | clpeak | not-needed | GPU compute GFLOPS / bandwidth | gpu benchmarks not selected |
| optional | opencl-mesa | not-needed | OpenCL runtime (Mesa rusticl) so clpeak can run on AMD / Intel GPUs | gpu benchmarks not selected |
| optional | furmark | not-needed | FurMark 2 GPU stress (best sustained heat load) | gpu benchmarks not selected |
| optional | gravitymark | not-needed | cross-platform GPU score | gpu benchmarks not selected |
| optional | iperf3 | found | network throughput (needs --iperf HOST) | iperf3 3.22-1 |
| optional | turbostat | not-needed | CPU package power / busy MHz (needs root) | cpu benchmarks not selected |
| optional | smartctl | found | drive health / wear (needs root) | smartmontools 7.5-2 |
| optional | dmidecode | found | RAM stick speed / part numbers (needs root) | dmidecode 3.7-1 |
| optional | vulkaninfo | found | Vulkan driver info | vulkan-tools 1.4.363.0-1 |
| optional | eglinfo | found | OpenGL/EGL driver info (Wayland) | mesa-utils 9.0.0-7 |
| hardware-specific | nvidia-smi | no-hardware | NVIDIA clocks / power / throttle reasons | no NVIDIA GPU detected |
| hardware-specific | amdgpu_top | not-needed | AMD GPU metrics incl. throttle status | gpu benchmarks not selected |
| hardware-specific | intel_gpu_top | no-hardware | Intel GPU engine / frequency metrics | no Intel GPU detected |
| hardware-specific | nvme-cli | not-needed | NVMe SMART log & temperature thresholds | disk benchmarks not selected |

## Files

- `samples.csv` — every sensor reading, once per second
- `raw/` — raw output of every tool
- `report.json` — everything in this report, machine-readable
- `report.html` — charts (written when the run finishes)
