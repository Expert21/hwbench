# System benchmark — testhost

**Started:** 2026-11-29 23:41:08  
**Mode:** full  
**Status:** complete (finished 2026-11-30T00:26:53)

> **No hard throttling detected; 4 warnings to review; 2 tool disagreements (see Cross-checks)**

## Throttling & findings

| | Component | Finding | Confidence | Details |
|---|---|---|---|---|
| ⚠ warning | Memory | RAM is running below its rated speed | confirmed | configured 4800 MT/s vs 6000 MT/s rated (from the part number '6000 Series'). Enable EXPO / XMP in the BIOS to run it at the rated speed.<br>*Evidence:* configured_mts 4800, rated_mts 6000, rated_source part number '6000 Series'<br>*Rule:* mem.below_rated_speed |
| ⚠ warning | GPU | GPU reached its hotspot temperature target | possible | amdgpu_top during GPU compute (clpeak: Vulkan + OpenCL): TEMP_HOTSPOT 13% of samples; peak junction 90 °C (critical 110 °C). Clocks did not drop while the flag was set, so no performance was lost. This is far from the critical limit. If the hotspot runs much hotter than the edge sensor in the sustained-load phase too, check case airflow / fan curve.<br>*Measured:* amdgpu_top reported TEMP_HOTSPOT<br>*Likely cause:* the firmware's soft hotspot target, not throttling<br>*Evidence:* source amdgpu_top, flag_share_pct 13.33, peak_junction_c 90, critical_c 110, near_critical False, cost_threshold_pct 5<br>*Other explanations:* clock cost not measurable, so a small loss can't be ruled out<br>*Rule:* gpu.vendor_thermal_flag |
| ⚠ warning | Storage | nvme1n1 write speed fell during sustained writes | probable | 3720 MB/s → 1583 MB/s (57% drop). Temperature was fine, so this is most likely the SLC write cache filling up (normal for TLC/QLC drives), not throttling.<br>*Measured:* 3720 MB/s → 1583 MB/s (57% drop)<br>*Likely cause:* the SLC write cache filled up<br>*Evidence:* fresh_mbs 3720.2, soaked_mbs 1583.1, drop_pct 57.45, drop_threshold_pct 30, peak_c 53.9, warning_c 81.85<br>*Other explanations:* thermal: ruled out, peak 54 °C vs 82 °C; not confirmed by an SLC cache test (--slc-test)<br>*Rule:* disk.write_drop |
| ⚠ warning | Network | Network step failed: Latency emulation (tc netem on lo), 20 ms RTT | probable | Evidence: could not add netem: sudo: a password is required. Steps that worked: Adapter enp14s0, Adapter wlp15s0 (Wi-Fi), TCP / queueing settings, Queueing discipline on enp14s0 (tc), Queueing discipline on wlp15s0 (tc), Gateway 192.0.2.3: ICMP echo, Gateway 192.0.2.3: ARP, Loopback TCP, 1 stream, Loopback TCP, 4 streams, Loopback UDP flood, Error / drop counters on enp14s0 (ip -s, ethtool -S), Error / drop counters on wlp15s0 (ip -s, ethtool -S), Kernel network counters (nstat). Likely meaning: A loopback test on this PC failed; it didn't involve the network itself.<br>*Measured:* could not add netem: sudo: a password is required<br>*Likely cause:* A loopback test on this PC failed; it didn't involve the network itself.<br>*Evidence:* step netem_20, worked Adapter enp14s0, Adapter wlp15s0 (Wi-Fi), TCP / queueing settings, Queueing discipline on enp14s0 (tc), Queueing discipline on wlp15s0 (tc), Gateway 192.0.2.3: ICMP echo, Gateway 192.0.2.3: ARP, Loopback TCP, 1 stream, Loopback TCP, 4 streams, Loopback UDP flood, Error / drop counters on enp14s0 (ip -s, ethtool -S), Error / drop counters on wlp15s0 (ip -s, ethtool -S), Kernel network counters (nstat)<br>*Rule:* net.step_netem |
| ⚠ warning | Cross-check | Tools disagree: Memory bandwidth | confirmed | Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic; reads and writes mixed). sysbench read bandwidth = 901.9 GB/s is 12x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison.<br>*Evidence:* STREAM-style Triad 38.62 GB/s, STREAM-style Copy 34.33 GB/s, sysbench write bandwidth 79.77 GB/s, sysbench read bandwidth 901.9 GB/s (impossible)<br>*Rule:* crosscheck.disagreement |
| ⚠ warning | Cross-check | Tools disagree: GPU peak edge temperature (sustained load) | confirmed | Trust sensors (amdgpu hwmon read by this script every second). Small gaps come from different polling times; a large gap means one tool read a different sensor or GPU.<br>*Evidence:* sensors edge temp max (hwmon) 59 °C, amdgpu_top edge temp max 53 °C, furmark max temperature 59 °C<br>*Rule:* crosscheck.disagreement |
| ℹ info | GPU | GPU reported power / current limiting | confirmed | amdgpu_top during GPU compute (clpeak: Vulkan + OpenCL): PPT0 60% of samples, PPT1 7% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating.<br>*Measured:* amdgpu_top reported PPT0, PPT1<br>*Likely cause:* the card is using its full power budget<br>*Evidence:* source amdgpu_top, flags PPT0, PPT1<br>*Rule:* gpu.vendor_power_flag |
| ℹ info | GPU | GPU reported power / current limiting | confirmed | amdgpu_top during GPU sustained load (300 s): PPT0 100% of samples, PPT1 3% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating.<br>*Measured:* amdgpu_top reported PPT0, PPT1<br>*Likely cause:* the card is using its full power budget<br>*Evidence:* source amdgpu_top, flags PPT0, PPT1<br>*Rule:* gpu.vendor_power_flag |
| ℹ info | GPU | GPU is running at its power limit | confirmed | median 211 W vs 212 W cap. Clocks are set by the power budget; this is normal behaviour, not a fault.<br>*Evidence:* power_w_median 211, power_cap_w 212<br>*Rule:* gpu.at_power_cap |
| ℹ info | Storage | nvme1n1 was tested through LUKS/dm-crypt encryption + btrfs (compress=zstd:3) | confirmed | These numbers include the encryption / copy-on-write / checksum / compression work, which mostly lowers write speed and random-write IOPS. They show what you really get from this mount, not the drive's raw spec. nvme0n1 was tested on plain ext4, so don't compare the drives head to head.<br>*Evidence:* fs btrfs, encrypted True, compress zstd:3<br>*Rule:* disk.storage_stack |
| ℹ info | Network | enp14s0 runs at 1000 Mbit/s; the adapter supports 2500 Mbit/s | probable | The other end (router/switch port) advertises at most 1000 Mbit/s, so 1000 Mbit/s is the best both ends support. A faster switch/router port would be needed for more.<br>*Rule:* network.runs_at_the_adapter_supports |
| ℹ info | Network | Energy-Efficient Ethernet is active on enp14s0 | probable | EEE saves power by idling the link; on some adapters it adds small latency spikes. Only worth disabling (ethtool --set-eee) if you see jitter.<br>*Rule:* network.ethernet_is_active_on |
| ℹ info | Network | Traffic uses enp14s0; 1 backup route(s) exist | probable | Default route via enp14s0 wins on metric. Also configured: wlp15s0 (metric 600). Those connections are up but only carry traffic if the main one fails.<br>*Rule:* network.traffic_uses_backup_exist |
| ℹ info | Network | Estimate: TCP buffers may cap one connection below your link beyond ~50 ms | possible | tcp_wmem max = 4.0 MiB allows at most ~671 Mbit/s at 50 ms, vs 941 Mbit/s usable on your link. Not measured this run (the latency emulation test didn't run - see Network test steps); nearby servers (<10 ms) are unaffected.<br>*Evidence:* rtt_ms 50, limit_mbps 671, link_tcp_max_mbps 941<br>*Rule:* net.tcp_window_estimate |
| ✓ ok | CPU | CPU clocks held steady under sustained load | confirmed | all-core clock 4994 MHz fresh → 5004 MHz heat-soaked (-0.2%), peak 57 °C (limit 95 °C).<br>*Evidence:* fresh_mhz 4993.5, soaked_mhz 5004, drop_pct -0.21, drop_threshold_pct 7, peak_c 57.2, limit_c 95, pkg_w_median 87.98, pkg_w_flat True, throughput_change_pct 0.08<br>*Rule:* cpu.sustained_clock_drop |
| ✓ ok | GPU | GPU clocks held steady under sustained load | confirmed | core clock 1814 MHz fresh → 1810 MHz heat-soaked (+0.2%), peak junction 79 °C.<br>*Evidence:* fresh_mhz 1814, soaked_mhz 1810, drop_pct 0.22, drop_threshold_pct 10, peak_c 79, critical_c 110, power_w_median 211, power_cap_w 212<br>*Rule:* gpu.sustained_clock_drop |
| ✓ ok | Network | LAN to router is healthy | probable | avg 0.64 ms, max 0.88 ms, jitter 0.08 ms, 0% loss.<br>*Rule:* network.lan_to_router_is_healthy |
| ✓ ok | Network | Kernel network stack is not a bottleneck | probable | loopback TCP 511.9 Gbit/s vs 941 Mbit/s usable on the link (544x headroom).<br>*Rule:* network.kernel_network_stack_is_not |

Confidence: confirmed = two independent signals agree, or read directly; probable = one strong signal; possible = one signal, cause guessed; inconclusive = the signals contradict each other. Diagnostic rules v1.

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
| Disk nvme1n1 | Samsung SSD 990 PRO 1TB — 931.5 GiB, nvme, 0% worn, 818 h powered on, SMART PASSED |
| Disk nvme0n1 | KINGSTON SNV2S2000G — 1.8 TiB, nvme, 3% worn, 16361 h powered on, SMART PASSED |
| Network enp14s0 | Realtek Semiconductor Co., Ltd. RTL8125 2.5GbE Controller (rev 05) — Ethernet, driver r8169, link 1000 Mbit/s |
| Network wlp15s0 | MEDIATEK Corp. MT7922 802.11ax PCI Express Wireless Network Adapter — Wi-Fi, driver mt7921e, up |

## Benchmark results

Units: MB, GB = 10^6, 10^9 bytes; MiB, GiB = 2^20, 2^30 bytes; Mbit/s, Gbit/s = 10^6, 10^9 bits/s. ± is the spread (coefficient of variation) of the per-second or per-repetition values; 'usual' is the range over your last comparable runs.

| Phase | Status | Tool | Metric | Result | vs last run |
|---|---|---|---|---|---|
| Idle baseline | ok | sensors | CPU temp (avg) | 37.99 °C |  |
|  |  | sensors | GPU hotspot (avg) | 36.25 °C |  |
|  |  | sensors | GPU edge (avg) | 29.97 °C |  |
|  |  | sensors | CPU clock (avg) | 2,207 MHz |  |
|  |  | sensors | CPU load (avg) | 0.31 % |  |
| CPU single-thread | ok | sysbench | events/s (1 thread) | 2,454 events/s |  |
|  |  | 7zip | total rating | 11,572 MIPS |  |
|  |  | y-cruncher | pi 25m time | 1.37 s |  |
| CPU multi-thread (16 threads) | ok | sysbench | events/s (16 threads) | 20,064 events/s |  |
|  |  | sysbench | scaling vs 1 thread | 8.18 x |  |
|  |  | sysbench | scaling efficiency per core | 102 % |  |
|  |  | sysbench | SMT uplift | 2.21 % |  |
|  |  | 7zip | total rating | 119,430 MIPS |  |
|  |  | y-cruncher | pi 1b time | 21.27 s |  |
|  |  | y-cruncher | multi-core efficiency | 92.21 % |  |
|  |  | turbostat | package power avg | 86.2 W |  |
|  |  | turbostat | package power max | 88.13 W |  |
|  |  | turbostat | busy clock avg | 5,075 MHz |  |
| CPU sustained load (300 s, stress-ng) | ok | stress-ng | bogo-ops/s (first 10 s) | 12,719 ops/s |  |
|  |  | stress-ng | bogo-ops/s (last 10 s) | 12,729 ops/s |  |
|  |  | stress-ng | bogo-ops/s (average) | 12,701 ops/s |  |
|  |  | stress-ng | throughput change | 0.08 % |  |
|  |  | turbostat | package power avg | 87.98 W |  |
|  |  | turbostat | package power max | 88.13 W |  |
|  |  | turbostat | busy clock avg | 4,997 MHz |  |
| CPU every-method stress (60 s, stress-ng) | ok | stress-ng | bogo-ops/s (all methods) | 31,506 ops/s |  |
| Memory bandwidth | ok | sysbench | read bandwidth ⚠ low confidence | 902 GB/s |  |
|  |  | sysbench | write bandwidth ⚠ low confidence | 79.77 GB/s |  |
|  |  | sysbench | random 4K read (1 thread) ⚠ low confidence | 5.96 GB/s |  |
|  |  | STREAM-style | Copy | 34.33 GB/s |  |
|  |  | STREAM-style | Scale | 34.23 GB/s |  |
|  |  | STREAM-style | Add | 38.43 GB/s |  |
|  |  | STREAM-style | Triad | 38.62 GB/s |  |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential write (1M, QD16) | ok | fio | throughput | 3,046 MB/s |  |
|  |  | fio | mean latency | 5,498 µs |  |
|  |  | fio | p99 latency | 10,551 µs |  |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16) | ok | fio | throughput | 3,699 MB/s |  |
|  |  | fio | mean latency | 4,529 µs |  |
|  |  | fio | p99 latency | 4,751 µs |  |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32) | ok | fio | IOPS | 241,890 IOPS |  |
|  |  | fio | throughput | 991 MB/s |  |
|  |  | fio | mean latency | 131 µs |  |
|  |  | fio | p99 latency | 297 µs |  |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32) | ok | fio | IOPS | 353,096 IOPS |  |
|  |  | fio | throughput | 1,446 MB/s |  |
|  |  | fio | mean latency | 89.11 µs |  |
|  |  | fio | p99 latency | 1,090 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | ok | fio | throughput | 1,774 MB/s |  |
|  |  | fio | mean latency | 9,359 µs |  |
|  |  | fio | p99 latency | 11,862 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | ok | fio | throughput | 5,927 MB/s |  |
|  |  | fio | mean latency | 2,819 µs |  |
|  |  | fio | p99 latency | 3,981 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | ok | fio | IOPS | 361,111 IOPS |  |
|  |  | fio | throughput | 1,479 MB/s |  |
|  |  | fio | mean latency | 86.04 µs |  |
|  |  | fio | p99 latency | 165 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | ok | fio | IOPS | 129,979 IOPS |  |
|  |  | fio | throughput | 532 MB/s |  |
|  |  | fio | mean latency | 233 µs |  |
|  |  | fio | p99 latency | 334 µs |  |
| GPU graphics | ok | vkmark | score | 44,837 points |  |
|  |  | glmark2 | score | 15,319 points |  |
|  |  | gravitymark | score (vulkan) | 42,034 points |  |
|  |  | gravitymark | avg FPS (vulkan) | 252 FPS |  |
|  |  | gravitymark | score (vulkan-compute) | 39,579 points |  |
|  |  | gravitymark | avg FPS (vulkan-compute) | 237 FPS |  |
|  |  | gravitymark | score (vulkan-mesh) | 37,641 points |  |
|  |  | gravitymark | avg FPS (vulkan-mesh) | 225 FPS |  |
|  |  | gravitymark | score (vulkan-rt) | 26,770 points |  |
|  |  | gravitymark | avg FPS (vulkan-rt) | 160 FPS |  |
|  |  | gravitymark | score (opengl) | 43,492 points |  |
|  |  | gravitymark | avg FPS (opengl) | 260 FPS |  |
| GPU compute (clpeak: Vulkan + OpenCL) | ok | clpeak | fp32 compute (Vulkan) | 39,000 GFLOPS |  |
|  |  | clpeak | fp16 compute (Vulkan) | 38,800 GFLOPS |  |
|  |  | clpeak | fp64 compute (Vulkan) | 636 GFLOPS |  |
|  |  | clpeak | fp16/fp32 mixed compute (Vulkan) | 39,100 GFLOPS |  |
|  |  | clpeak | fp16 matrix (WMMA/coopmat) (Vulkan) | 72,900 GFLOPS |  |
|  |  | clpeak | int8 dot product (Vulkan) | 69,700 GOPS |  |
|  |  | clpeak | global memory bandwidth (Vulkan) | 560 GB/s |  |
|  |  | clpeak | PCIe transfer (best direction) (Vulkan) | 28.1 GB/s |  |
|  |  | clpeak | fp32 compute (OpenCL) | 37,100 GFLOPS |  |
|  |  | clpeak | fp16 compute (OpenCL) | 37,100 GFLOPS |  |
|  |  | clpeak | fp16/fp32 mixed compute (OpenCL) | 36,600 GFLOPS |  |
|  |  | clpeak | int8 dot product (OpenCL) | 67,200 GOPS |  |
|  |  | clpeak | global memory bandwidth (OpenCL) | 559 GB/s |  |
|  |  | clpeak | PCIe transfer (best direction) (OpenCL) | 21 GB/s |  |
| GPU sustained load (300 s) | ok | furmark | avg FPS | 194 FPS |  |
|  |  | furmark | min FPS | 191 FPS |  |
|  |  | furmark | max FPS | 202 FPS |  |
|  |  | furmark | max GPU temperature (FurMark's sensor) | 59 °C |  |
|  |  | furmark | max core clock (FurMark's sensor) | 1,836 MHz |  |
| Local network (no server) | partial | ethtool | enp14s0 link speed | 1,000 Mb/s |  |
|  |  | ping | gateway latency avg | 0.64 ms |  |
|  |  | ping | gateway latency max | 0.88 ms |  |
|  |  | ping | gateway jitter (mdev) | 0.08 ms |  |
|  |  | ping | gateway packet loss | 0 % |  |
|  |  | iperf3 | loopback TCP (1 stream) | 145 Gbit/s |  |
|  |  | iperf3 | loopback TCP (4 streams) | 512 Gbit/s |  |
|  |  | iperf3 | loopback UDP received | 11.81 Gbit/s |  |
|  |  | iperf3 | loopback UDP loss | 0.05 % |  |
| | | | note | failed step(s): Latency emulation (tc netem on lo), 20 ms RTT - see Network test steps | |
| Cooldown | ok | sensors | CPU temp (end) | 40.15 °C |  |
|  |  | sensors | GPU hotspot (end) | 46.6 °C |  |
|  |  | sensors | GPU edge (end) | 39.25 °C |  |
|  |  | sensors | CPU clock (end) | 1,125 MHz |  |
|  |  | sensors | CPU load (end) | 0.37 % |  |
|  |  | sensors | CPU time to idle+3 °C | 26 s |  |

## Network test steps (Local network (no server))

Each part of the network test on its own, lowest layer first, with exactly what was sent and what came back.

| # | Step | Result | Evidence |
|---|---|---|---|
| 1 | Adapter enp14s0 | ✓ ok | Realtek Semiconductor Co., Ltd. RTL8125 2.5GbE Controller (rev 05): link 1000 Mb/s full, adapter supports up to 2500 Mb/s, other end advertises up to 1000 Mb/s, driver r8169, firmware rtl8125b-2_0.0.2 07/13/20 |
| 2 | Adapter wlp15s0 (Wi-Fi) | ✓ ok | signal -60 dBm, tx 576.4 Mbit/s, 5220 MHz |
| 3 | TCP / queueing settings | ✓ ok | congestion control bbr, default qdisc fq, tcp_rmem max 33554432 B, tcp_wmem max 4194304 B |
| 4 | Queueing discipline on enp14s0 (tc) | ✓ ok | fq: 0 drops, 0 overlimits, 0 requeues since it was set up |
| 5 | Queueing discipline on wlp15s0 (tc) | ✓ ok | noqueue: 0 drops, 0 overlimits, 0 requeues since it was set up |
| 6 | Gateway 192.0.2.3: ICMP echo | ✓ ok | 50 sent via enp14s0, 50 replies (0% loss), min 0.5 / avg 0.639 / max 0.876 ms, jitter 0.08 ms |
| 7 | Gateway 192.0.2.3: ARP | ✓ ok | router answered ARP: MAC 02:00:00:00:00:01 (REACHABLE) |
| 8 | Loopback TCP, 1 stream | ✓ ok | 144.7 Gbit/s over 15 s; ss mid-transfer: 2 socket(s), rtt 0.018 ms, cwnd 14, delivery rate 87.4 Gbit/s, 0 retrans |
| 9 | Loopback TCP, 4 streams | ✓ ok | 511.9 Gbit/s over 15 s; ss mid-transfer: 5 socket(s), rtt 0.016 ms, cwnd 22, delivery rate 87.4 Gbit/s, 2 retrans |
| 10 | Loopback UDP flood | ✓ ok | 11.8 Gbit/s received, 8318 of 15811319 datagrams lost (0.1%) - loss here is the receiver's socket buffer overflowing, which is what this flood is meant to show |
| 11 | Latency emulation (tc netem on lo), 20 ms RTT | ✖ FAILED | could not add netem: sudo: a password is required |
| 12 | NIC hardware self-test (ethtool -t) | – skipped | no adapter's driver supports the ethtool self-test (enp14s0: r8169, wlp15s0: mt7921e) |
| 13 | Error / drop counters on enp14s0 (ip -s, ethtool -S) | ✓ ok | errors during this test: none; errors since boot: none; kernel drops (routine - unknown protocols / unsubscribed multicast, not faults): rx_dropped +36 (102104 since boot), tx_dropped +0 (4 since boot); link changes: +0 (4 since boot) |
| 14 | Error / drop counters on wlp15s0 (ip -s, ethtool -S) | ✓ ok | errors during this test: none; errors since boot: none; kernel drops (routine - unknown protocols / unsubscribed multicast, not faults): rx_dropped +0 (82 since boot), tx_dropped +0 (11 since boot); link changes: +0 (4 since boot) |
| 15 | Kernel network counters (nstat) | ✓ ok | over 58.3 s: TcpRetransSegs +11, UdpRcvbufErrors +11563, UdpInErrors +11563 (includes the loopback tests) |

## Cross-checks (same quantity, different tools)

When several tools measure the same thing, they're compared here. ★ marks the most trustworthy source; ✖ marks a value that's physically impossible for this hardware.

### ⚠ Memory bandwidth

Hardware ceiling: **76.8 GB/s**. 4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak.

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | STREAM-style | Triad | 38.62 GB/s |  | STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic; reads and writes mixed |
|  | STREAM-style | Copy | 34.33 GB/s | -11.1% | STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic; reads and writes mixed |
|  | sysbench | write bandwidth | 79.77 GB/s | +106.6% | sysbench memory (fixed 1 MiB block, before 0.4.1); re-reads a small shared buffer, so it mostly measures CPU cache |
| ✖ | sysbench | read bandwidth | 902 GB/s | +2235.3% | sysbench memory (fixed 1 MiB block, before 0.4.1); 11.7x the 76.8 GB/s ceiling - not physically possible for this hardware; re-reads a small shared buffer, so it mostly measures CPU cache |

**Verdict:** Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic; reads and writes mixed). sysbench read bandwidth = 901.9 GB/s is 12x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison.

### ✓ CPU multi-core scaling (per physical core)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sysbench | per-core scaling | 102 % |  | prime-number loop, pure integer ALU work |
|  | 7zip | per-core scaling | 129 % | +26.2% | compression/decompression, cache and branch heavy (benefits most from SMT) |

**Verdict:** 100% = each physical core adds one full single-thread's worth of work; anything above 100% is the SMT (hyper-threading) bonus. Workloads differ in how much SMT helps - integer loops (sysbench) gain little, cache/branch-heavy code (7-Zip) gains a lot - so these are expected to differ and neither is wrong.

### ✓ CPU all-core clock (CPU sustained load (300 s, stress-ng))

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | turbostat | busy clock avg | 4,997 MHz |  | reads APERF/MPERF counters, only busy cycles |
|  | sensors | cpufreq average | 5,000 MHz | +0.1% | kernel cpufreq average across cores |

**Verdict:** Tools agree within 5% (largest gap 0.1%). Clock readings are consistent.

### ⚠ GPU peak edge temperature (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | edge temp max (hwmon) | 59 °C |  | amdgpu hwmon read by this script every second |
|  | amdgpu_top | edge temp max | 53 °C | -10.2% | SMU metrics table |
|  | furmark | max temperature | 59 °C | +0.0% | FurMark's own GPU monitor plugin; FurMark reports the edge sensor, not the hotter junction/hotspot |

**Verdict:** Trust sensors (amdgpu hwmon read by this script every second). Small gaps come from different polling times; a large gap means one tool read a different sensor or GPU.

### ✓ GPU peak core clock (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | core clock max (sysfs) | 1,848 MHz |  | amdgpu pp_dpm_sclk / hwmon |
|  | amdgpu_top | GFX_SCLK max | 1846 MHz | -0.1% | SMU metrics table |
|  | furmark | max core clock | 1,836 MHz | -0.6% | FurMark's own GPU monitor plugin |

**Verdict:** Tools agree within 6% (largest gap 0.6%). Clock readings are consistent.

### ✓ GPU peak board power (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | power max (hwmon) | 217 W |  | amdgpu hwmon power1_average/input |
|  | amdgpu_top | power max | 229 W | +5.5% | SMU metrics table |

**Verdict:** Tools agree within 10% (largest gap 5.5%). Power readings are consistent.

### ✓ nvme0n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 3,046 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 3,159 MB/s | +3.7% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 3.7%). The drive moved as much data as fio reports.

### ✓ nvme0n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 3,699 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 3,848 MB/s | +4.0% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.0%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 1,774 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 1,856 MB/s | +4.7% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.7%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 5,927 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 6,052 MB/s | +2.1% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 2.1%). The drive moved as much data as fio reports.

### ✓ GPU global memory bandwidth

Hardware ceiling: **623 GB/s**. amdgpu reports 623 GB/s peak VRAM bandwidth (bus width x memory clock).

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | global memory bandwidth (Vulkan) | 560 GB/s |  | RADV/Vulkan compute is the mature, game-tested path on Mesa; 90% of the theoretical peak (80-95% is typical) |
|  | clpeak | global memory bandwidth (OpenCL) | 559 GB/s | -0.2% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan; 90% of the theoretical peak (80-95% is typical) |

**Verdict:** Tools agree within 15% (largest gap 0.2%). Both compute APIs reach the same hardware limit.

### ✓ GPU fp32 compute

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | fp32 compute (Vulkan) | 39,000 GFLOPS |  | RADV/Vulkan compute is the mature, game-tested path on Mesa |
|  | clpeak | fp32 compute (OpenCL) | 37,100 GFLOPS | -4.9% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan |

**Verdict:** Tools agree within 15% (largest gap 4.9%). Both compute APIs reach the same hardware limit.

### ✓ GPU graphics scores

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | vkmark | score | 44,837 points |  |  |
|  | glmark2 | score | 15,319 points | -65.8% |  |
|  | gravitymark | score (vulkan) | 42,034 points | -6.3% |  |
|  | gravitymark | score (vulkan-compute) | 39,579 points | -11.7% |  |
|  | gravitymark | score (vulkan-mesh) | 37,641 points | -16.0% |  |
|  | gravitymark | score (vulkan-rt) | 26,770 points | -40.3% |  |
|  | gravitymark | score (opengl) | 43,492 points | -3.0% |  |

**Verdict:** Each suite uses its own scale, so these can't be compared with each other. Compare each one with your previous runs or other systems running the same version and settings.

## Temperatures & clocks by phase (peak / average)

GPU columns are the AMD Radeon RX 7800 XT (graphics card).

| Phase | CPU °C | CPU MHz | GPU hotspot °C | GPU edge °C | GPU MHz | GPU W | nvme0n1 °C | nvme1n1 °C |
|---|---|---|---|---|---|---|---|---|
| Idle baseline | 41.5 / 38 | 4641 / 2206.7 | 37 / 36.2 | 30 / 30 | 5 / 2.1 | 30 / 25.1 | 31.9 / 31.9 | 29.9 / 29.5 |
| CPU single-thread | 54.5 / 42.7 | 2414 / 1723.3 | 37 / 36.9 | 30 / 30 | 4 / 2 | 36 / 26.3 | 31.9 / 31.9 | 28.9 / 28.9 |
| CPU multi-thread (16 threads) | 60.4 / 54.9 | 5479 / 4967.1 | 38 / 37.1 | 31 / 31 | 5 / 2.1 | 31 / 26.4 | 32.9 / 32.1 | 28.9 / 28.9 |
| CPU sustained load (300 s, stress-ng) | 57.2 / 56.9 | 5280 / 4998.9 | 38 / 37.7 | 31 / 31 | 84 / 2.4 | 35 / 26 | 33.9 / 33 | 28.9 / 28.9 |
| CPU every-method stress (60 s, stress-ng) | 57.9 / 57.6 | 5031 / 4919.1 | 38 / 37.7 | 31 / 31 | 6 / 2 | 33 / 25.9 | 33.9 / 33.9 | 28.9 / 28.9 |
| Memory bandwidth | 64.8 / 56.7 | 5546 / 4428.9 | 38 / 37.5 | 31 / 31 | 6 / 2.1 | 35 / 26.1 | 33.9 / 33.9 | 28.9 / 28.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential write (1M, QD16) | 48.6 / 40.3 | 1741 / 1267.8 | 38 / 37.5 | 31 / 31 | 5 / 2 | 32 / 25.7 | 41.9 / 39.5 | 28.9 / 28.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16) | 38.9 / 38.9 | 1701 / 1217.9 | 38 / 37.4 | 31 / 31 | 4 / 2 | 37 / 26 | 43.9 / 42.7 | 28.9 / 28.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32) | 41.6 / 40.7 | 2125 / 1519.8 | 38 / 37.5 | 31 / 31 | 4 / 2 | 33 / 26.1 | 43.9 / 42.4 | 28.9 / 28.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32) | 42.5 / 41.8 | 2165 / 1693.6 | 38 / 37.5 | 31 / 31 | 4 / 2.1 | 35 / 26.4 | 41.9 / 41.3 | 28.9 / 28.9 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | 43.4 / 41.9 | 5564 / 4487.6 | 38 / 37.5 | 31 / 31 | 4 / 1.9 | 32 / 25.5 | 40.9 / 37.8 | 53.9 / 44.1 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | 47.6 / 45.6 | 5557 / 4742 | 38 / 37.3 | 31 / 31 | 4 / 2 | 30 / 26.1 | 35.9 / 35.9 | 58.9 / 56.5 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | 61.4 / 60.1 | 4903 / 3953.1 | 38 / 37.5 | 31 / 31 | 6 / 2.3 | 34 / 26.2 | 35.9 / 35.4 | 58.9 / 58.4 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | 65.2 / 61.3 | 5564 / 5243.6 | 38 / 37.7 | 31 / 31 | 4 / 2.1 | 30 / 26.4 | 34.9 / 34.9 | 57.9 / 55.7 |
| GPU graphics | 63.9 / 44.6 | 5112 / 2616.6 | 83 / 69.4 | 59 / 51.9 | 2736 / 2282.9 | 241 / 168.1 | 41.9 / 38.4 | 53.9 / 37.3 |
| GPU compute (clpeak: Vulkan + OpenCL) | 53 / 44.5 | 2470 / 1245.1 | 90 / 81.1 | 58 / 54.7 | 2718 / 2497.6 | 213 / 194.1 | 41.9 / 41.9 | 39.9 / 39.3 |
| GPU sustained load (300 s) | 46 / 42.5 | 4941 / 2167.8 | 79 / 76.2 | 59 / 56.5 | 1848 / 1809.8 | 217 / 210.3 | 41.9 / 41.3 | 39.9 / 38.9 |
| Local network (no server) | 65.2 / 59 | 4798 / 2342.7 | 59 / 50.6 | 52 / 43.2 | 59 / 2.9 | 32 / 26.7 | 41.9 / 41.9 | 40.9 / 38.6 |
| Cooldown | 62.1 / 43.1 | 2829 / 1271.5 | 49 / 47.3 | 41 / 40.1 | 4 / 2 | 31 / 26.7 | 41.9 / 41 | 36.9 / 35.6 |

## Coverage (did every tool run?)

| Component | Tool | Pool | Outcome | Detail |
|---|---|---|---|---|
| cpu | 7zip | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| cpu | stress-ng | required | ran | CPU every-method stress (60 s, stress-ng), CPU sustained load (300 s, stress-ng) |
| cpu | sysbench | required | ran | CPU multi-thread (16 threads), CPU single-thread, Memory bandwidth |
| cpu | turbostat | optional | ran | CPU multi-thread (16 threads), CPU sustained load (300 s, stress-ng) |
| cpu | y-cruncher | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| disk | fio | required | ran | Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32), Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32), Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16), Storage nvme0n1 (KINGSTON SNV2S2000G) sequential  |
| disk | nvme-cli | hardware-specific | inventory | drive health via SMART log - used only when smartctl is unavailable |
| gpu | amdgpu_top | hardware-specific | ran | used as helper / monitor (gpu_graphics, gpu_compute, gpu_sustained) |
| gpu | clinfo | optional | ran | used as helper / monitor |
| gpu | clpeak | optional | ran | GPU compute (clpeak: Vulkan + OpenCL) |
| gpu | furmark | optional | ran | GPU sustained load (300 s) |
| gpu | glmark2 | optional | ran | GPU graphics |
| gpu | gravitymark | optional | ran | GPU graphics |
| gpu | intel_gpu_top | hardware-specific | no-hardware | no Intel GPU detected |
| gpu | nvidia-smi | hardware-specific | no-hardware | no NVIDIA GPU detected |
| gpu | opencl-mesa | optional | ran | used as helper / monitor |
| gpu | vkmark | required | ran | GPU graphics |
| mem | gcc | optional | ran | Memory bandwidth |
| net | ethtool | optional | ran | Local network (no server) |
| net | iperf3 | optional | ran | Local network (no server) |
| net | iproute2 | required | ran | used as helper / monitor (net_local) |
| net | iw | hardware-specific | ran | used as helper / monitor (net_local) |

## Run plan (options chosen from your hardware)

| Component | Option | Value and why |
|---|---|---|
| cpu | threads | 16 - all logical CPUs |
| cpu | cores | 8 - physical cores (lscpu); used for per-core scaling efficiency |
| cpu | sysbench_secs | 30 - full run |
| cpu | ycruncher_multi | 1b - largest size whose ~4.7 B/digit fits in 45% of 21.3 GiB available RAM |
| cpu | ycruncher_single | 25m - single-thread size, a few seconds |
| cpu | stress_secs | 300 - long enough to heat-soak the cooler |
| cpu | stress_methods | matrixprod, all - matrixprod is a steady FPU/cache heat load; 'all' then cycles every CPU stressor (full run) |
| cpu | stress_all_secs | 60 - second pass with every stressor method |
| mem | stream_elements | 160000000 - 1221 MiB per array = 38x the 32 MiB L3, limited to 1/3 of available RAM |
| mem | stream_reps | 20 - best-of-N repetitions |
| mem | sysbench_secs | 20 - kept as a cross-check against STREAM |
| mem | theoretical_gbs | 76.8 - 4800 MT/s x 8 bytes x 2 channels |
| disk | drive nvme0n1 | /mnt/games - writable ext4 mount with 1706 GiB free |
| disk | drive nvme1n1 | /home/user/Work/sysbench-suite - writable btrfs mount with 750 GiB free |
| disk | file_size | 16 GiB - 2x RAM (max 16 GiB) so the OS page cache and the drive's SLC cache can't hide the real write speed; trimmed to free space per drive |
| disk | seqwrite_secs | 90 - long sequential write exposes SLC-cache exhaustion |
| disk | other_secs | 30 - read / random phases |
| gpu | resolution | 2560x1440 - native mode of the largest monitor on the benchmarked GPU |
| gpu | vkmark_size | 2560x1440 - same as the monitor |
| gpu | gravitymark_modes | vulkan, vulkan-compute, vulkan-mesh, vulkan-rt, opengl - every renderer this GPU supports (from vulkaninfo) |
| gpu | sustained_secs | 300 - heat-soak length |
| gpu | clpeak_tests | fp32, fp16, bandwidth, fp64, mixed, int8, matrix, transfer - full run adds double/mixed precision, int8 dot product, matrix cores and PCIe transfer; runs on the benchmarked GPU only, through every API clpeak supports (Vulkan, OpenCL) |
| net | interfaces | enp14s0, wlp15s0 - physical network adapters (virtual bridges / lo excluded) |
| net | default_iface | enp14s0 - lowest-metric default route (metric 100); also: wlp15s0 metric 600 |
| net | gateway | 192.0.2.3 - your router; the only machine the local test sends packets to (ping + ARP). Nothing goes past it |
| net | link_mbps | 1000 - negotiated speed of enp14s0 |
| net | tcp_max_mbps | 941 - best possible TCP throughput on that link after Ethernet/IP/TCP overhead |
| net | other_routes | wlp15s0 via 192.0.2.3 (metric 600) |
| net | gateway_pings | 50 - LAN latency / jitter / loss samples (0.2 s apart) |
| net | loopback_secs | 15 - iperf3 against a private server on 127.0.0.1: the kernel network stack's own speed limit |
| net | loopback_streams | 1, 4 - single connection, then parallel streams (full run) |
| net | loopback_udp | True - UDP flood on loopback: shows socket buffer overflows (full run) |
| net | netem_rtts | 20, 50 - emulated round-trip times for the latency test (needs consent + root): can TCP's buffers fill your link over a long-distance connection? |
| net | netem_secs | 15 - per emulated latency |
| net | consent.nic_selftest | no - not offered: no adapter's driver supports the ethtool self-test |
| net | consent.netem | yes - you agreed at the start of the run |

## Tools

| Pool | Tool | Status | Used for | Detail |
|---|---|---|---|---|
| required | lscpu | found | CPU inventory | util-linux 2.42.4-1 |
| required | lspci | found | PCI / GPU inventory | pciutils 3.15.0-1 |
| required | sysbench | found | CPU single/multi-thread score + RAM bandwidth | sysbench 1.0.20-2 |
| required | stress-ng | found | sustained CPU load for the thermal throttle test | stress-ng 0.22.01-1 |
| required | fio | found | storage throughput & IOPS | fio 3.42-1 |
| required | vkmark | found | Vulkan GPU benchmark (works on AMD / NVIDIA / Intel) | vkmark 1:2025.01-2 |
| required | iproute2 | found | ip / ss / nstat / tc: routes, sockets, kernel network counters, queueing disciplines | iproute2 7.3.0-1 |
| optional | 7zip | found | second CPU score (7-Zip MIPS) | 7zip 26.04-1 |
| optional | y-cruncher | found | pi computation benchmark (CPU + memory) | y-cruncher 0.8.7.9547-1 |
| optional | gcc | found | compiles the bundled STREAM-style memory bandwidth test | gcc 16.2.1+r23+gd564253eb6c8-1 |
| optional | glmark2 | found | OpenGL GPU score | glmark2 2023.01-2 |
| optional | clinfo | found | detects an OpenCL runtime for clpeak | clinfo 3.0.25.02.14-1 |
| optional | clpeak | found | GPU compute GFLOPS / bandwidth | clpeak 3.0.1-1 |
| optional | opencl-mesa | found | OpenCL runtime (Mesa rusticl) so clpeak can run on AMD / Intel GPUs | opencl-mesa 1:26.2.5-1 |
| optional | furmark | found | FurMark 2 GPU stress (best sustained heat load) | furmark 2.11.0.4-2 |
| optional | gravitymark | found | cross-platform GPU score | gravitymark 1.89-1 |
| optional | iperf3 | found | TCP/UDP throughput: loopback stack test always, a real server with --iperf HOST | iperf3 3.22-1 |
| optional | ethtool | found | NIC link modes, driver/firmware, error counters, offloads, ring buffers, self-test | ethtool 1:7.2-1 |
| optional | turbostat | found | CPU package power / busy MHz (needs root) | turbostat 7.2.11-1 |
| optional | smartctl | found | drive health / wear (needs root) | smartmontools 7.5-2 |
| optional | dmidecode | found | RAM stick speed / part numbers (needs root) | dmidecode 3.7-1 |
| optional | vulkaninfo | found | Vulkan driver info | vulkan-tools 1.4.363.0-1 |
| optional | eglinfo | found | OpenGL/EGL driver info (Wayland) | mesa-utils 9.0.0-7 |
| hardware-specific | nvidia-smi | no-hardware | NVIDIA clocks / power / throttle reasons | no NVIDIA GPU detected |
| hardware-specific | amdgpu_top | found | AMD GPU metrics incl. throttle status | amdgpu_top 0.11.5-1 |
| hardware-specific | intel_gpu_top | no-hardware | Intel GPU engine / frequency metrics | no Intel GPU detected |
| hardware-specific | nvme-cli | found | NVMe SMART log & temperature thresholds | nvme-cli 3.1-1 |
| hardware-specific | iw | found | Wi-Fi signal, bitrate and frequency | iw 6.17-1 |

Installed this run: ethtool

## Files

- `samples.csv` — every sensor reading, once per second
- `raw/` — raw output of every tool
- `report.json` — everything in this report, machine-readable
- `report.html` — charts (written when the run finishes)
