# Changelog

All notable changes to `hwbench.py` (sysbench-suite). Versions follow `MAJOR.REFINEMENT.MINOR-PATCH`;
the current version is in `suite/__init__.py` and is printed by `python3 hwbench.py --version`.

## The vision

One command gives a complete, trustworthy health and performance snapshot of a Linux PC:

1. **One command, then hands-off.** Every question (installs, sudo) is asked at the start. After that, nothing
   needs input: no dashboards, score boxes or windows to click.
2. **Maximum coverage on a full run.** Every installed tool runs for every component, with options picked from
   the detected hardware (drives, monitor resolution, GPU features, RAM size). `--quick` is the short version.
3. **Nothing silently skipped or overwritten.** Every tool's outcome is recorded with a reason.
4. **Numbers you can trust.** When tools disagree, the report says which one to believe and why, and flags
   physically impossible values.
5. **Honest verdicts.** Throttling means real throttling. Power limits, cache effects and changed settings are
   explained, not alarmed about.
6. **Clean and safe.** Three tool pools (required / optional / hardware-specific). Declining a required tool exits
   without writing anything. Temporary files are removed and logs kept. Python standard library only.
7. **Self-contained and in your control.** Nothing is sent past your own router unless you name a server
   (`--iperf HOST`). Tests that can disrupt connectivity only run with your consent, and every system change
   they make is reverted. Having no server doesn't mean having no information.

**1.0** is the first release that meets all seven on real hardware (see [Road to 1.0](#road-to-10)).

---

## [Unreleased]

Nothing yet.

## [0.5.0] - 2026-11-30

Review batch 1, safety and correctness: fixes from your review list (`Fixes to include.md`; status of every
item in `.documentation/review-triage.md`).

### Changed
- **Disk writes are bounded by size, not time.** A full run used to write about 490 GB: 90 s of looping
  sequential writes plus 30 s of random writes per drive.
  - Sequential write: one pass over the test file (quick runs loop the 1 GiB file to 8 GiB).
  - Random write: stops after 4 GiB (1 GiB on quick runs).
  - `--runtime` stays only as a 300 s safety cap. Reads stay time-based.
  - About 21 GB per drive on a full run.
  - Writes that finish in under 3 s get a "short measurement" note.
- **Asking before writing to other drives.** Only the `--disk-path` drive is written to without asking. Every
  other drive is listed at the start with its model, mount, removable/USB flag and the GB to be written, and
  needs a yes (default no). Flags: `--allow-drive DEV|MOUNT` (repeatable), `--no-extra-drives`. A declined
  drive becomes a skipped phase with the reason.
- **Consent registry** (`suite/consent.py`): one place for every test that reaches beyond the run's own scratch
  space, with risk classes `disruptive`, `extra_drive` and `high_wear`. The sudo question names tests by label
  ("latency emulation on lo"), not internal keys. Every decision is listed under `consent` in the Run plan.
- **AUR installs need review.** `--yes` covers pacman packages only. AUR packages need an interactive install
  (yay/paru shows the PKGBUILD, no `--noconfirm`) or `--yes-aur`.
- **Memory channels come from the DIMM slot names** (`DIMMA2`, `P0 CHANNEL A`, `ChannelA-DIMM0`,
  `CPU1_DIMM_A1` …). Two sticks on one channel count once. If the names can't be read, dual-channel is assumed
  and the report says so; a value above an assumed ceiling is never marked ✖ impossible.
- **Disk comparison settings include the drive model and the write mode,** so "vs last run" never compares two
  different drives. Kernel names swapped between boots on this PC: nvme0n1 is now the 990 PRO.
- **STREAM binary cache** key = hash of source + flags + compiler version + what `-march=native` resolves to.
  The binary only runs if you own it and nobody else can write to it; old builds are removed.

### Added
- **Opt-in SLC cache test** (`--slc-test` / asked at the start on full runs): writes until the drive's fast
  cache runs out and stops ~10 s after the drop.
  - Detection: `/proc/diskstats` write rate once a second; best 5 s median; a drop is 10 s below half of it.
    Tested on synthetic traces, including noise and a short dip.
  - Results: cache size, speed in and after the cache, GB written; plus a finding.
  - Cap: min(200 GB, 25% of free space).
  - `Context.watch()` runs a tool while polling it and stops it with SIGINT, so fio still prints its results.
- `LICENSE` (MIT). `.gitignore` (`results/`, `.documentation/`, `__pycache__/`).

### Fixed
- `--iperf HOST` was dropped whenever `--skip` was given, even `--skip mem`.
- The terminal verdict colour came from the verdict's wording; it now follows the worst finding.
- `--reanalyse` invented the cooldown length for runs that didn't record it; it's now left unknown.
- The HTML report built chart titles and tooltips with `innerHTML` from report data (GPU names, phase titles).
  It now uses text nodes; tested with HTML in the GPU name, and it renders as text.
- A failed `tc qdisc del` after the latency test was reported as "reverted". Undo steps now report failure, and
  the phase notes it.
- The sudo keepalive thread looped forever; it stops when the run ends.
- Files opened without being closed in `--reanalyse`; a duplicate import; lambdas replaced by named functions.
- Help text and docstring said 20–30 min (full) / 8–10 min (quick); it's ~45–60 / ~10.

## [0.4.1] - 2026-11-30

sysbench memory goes from a cache-bound number with a "low confidence" flag to a block-size sweep. The sweep
measures where the CPU caches end and RAM begins.

### Why
sysbench's memory test makes one pass over a buffer of `--memory-block-size` bytes per event, and repeats until
the time is up. The old phase used a 1 MiB block with `global` scope, so all 16 threads re-read one shared
buffer from cache. That gave 902 GB/s "read", 12x the RAM's ceiling. Shared writes also fought over the same
cache lines: 21 GB/s, against 300 GB/s with `local` scope. Sweeps on the 9700X showed:
- **What it can't show:** under ~32 KiB the per-pass overhead dominates. While data is on-chip, sysbench's
  8-byte loop is the limit (about 120 GB/s read per thread), so L1, L2 and L3 give the same number. Telling the
  cache levels apart needs a vector kernel.
- **What it can show:** read-only and write-only RAM bandwidth, which STREAM can't separate, and the working-set
  size where data falls out of the caches.

### Changed
- **Block-size sweep** (`suite/memsweep.py`, `suite/bench/mem.py`): `--memory-scope=local`, sequential read and
  write, from 4 KiB up to a total working set of 16x L3, doubling each step (x4 on `--quick`). Runs with
  1 thread, then all threads. The sizes come from `lscpu` cache sizes (`suite/plan.py`: `caches`,
  `sysbench_grid`, `sysbench_point_secs`). The working set has to reach 16x L3: at 4x it was still partly
  cached. A full run takes about 2.5 min, a quick run under a minute.
- **New results:** `RAM read/write (N threads)` (high confidence); `in-cache read/write (N threads)` (low
  confidence, info only; labelled as a limit of sysbench's loop, not of the cache); and
  `cache-to-RAM drop point (N threads)` in MiB. The drop point is where the read speed has fallen halfway from
  in-cache to RAM, and it's compared with the cache sizes.
- **Cross-checks:** *Memory bandwidth* no longer reports "tools disagree" on every run. STREAM measures mixed
  read/write and sysbench measures reads only and writes only. The check now confirms STREAM Copy lies between
  sysbench's write-only and read-only rates. A new check, *On-chip cache capacity*, compares the drop point with
  L3 and with L2 + L3. It knows that one thread only gets its own core's L2.
- **Reports:** new *Memory hierarchy* section. The Markdown report has a table. The HTML report has read and
  write charts (log-log, 1 thread vs all threads, dashed cache-size lines, hover values, table view).
- `--reanalyse` rebuilds the sweep results from `report.json`. Older runs keep their old sysbench numbers,
  still flagged low confidence.

### Fixed
- `--only mem` crashed: sysbench is filed under `cpu`, so it was marked "not needed".

### Measured on this PC (quick run)
RAM read-only 58 GB/s, write-only 26 GB/s, STREAM Copy 35 / Triad 39 GB/s (consistent). In-cache plateau
933 GB/s read (16 threads, loop-bound). Drop point ~34 MiB with all threads, close to the 32 MiB L3.

## [0.4.0-1] - 2026-11-30

Fixes from the first full run with the local network phase (2026-11-29 23:41).

### Fixed
- **Root-only network tests always failed with "sudo: a password is required"**, even after you agreed and
  entered your password. `Runner.exec` started every command in a new session. That cut it off from the
  terminal, and sudo caches credentials per terminal. Commands starting with `sudo` now stay in the run's session
  in their own process group, the same way root monitors like turbostat do. This affected the latency
  emulation (`tc netem`) and the NIC self-test (`ethtool -t`).
- The TCP-buffer estimate said the latency test "needs your consent and root" even when you had agreed. It now
  points to the Network test steps table, which gives the real reason.

## [0.4.0] - 2026-11-29

Local network benchmarking. A full run now covers the network without needing a server; a server test is added
only when you name one with `--iperf HOST`, as before.

### Added
- **Local network phase** (`suite/bench/netlocal.py`). Runs whenever the `net` component is selected, which is
  now part of every run by default. It sends nothing past the default gateway: no DNS, no internet. Each part
  is a logged step with its evidence:
  - **Adapters** (ethtool, iw, sysfs):
    - model, driver and firmware;
    - negotiated speed and duplex, against what the adapter *and the link partner* support (e.g. the RTL8125
      2.5GbE linking at 1000 Mb/s because the router/switch port advertises at most 1000);
    - offloads, ring buffers, Energy-Efficient Ethernet;
    - Wi-Fi signal, bitrate and band.
  - **TCP and queueing settings:**
    - congestion control, default qdisc and socket-buffer limits (`/proc/sys`);
    - `tc -s qdisc` on every adapter (kind, drops, overlimits, requeues).
  - **Router:** ping (latency, jitter, loss) and ARP of the default gateway.
  - **Loopback stack:**
    - iperf3 against a private server bound to 127.0.0.1 on a free port: TCP with 1 and 4 streams, and a UDP
      flood (full run);
    - an `ss -ti` sample mid-transfer (RTT, cwnd, delivery rate, retransmits);
    - shows the kernel network stack's own ceiling against the link (145 Gbit/s vs 941 Mbit/s here).
  - **Counters before vs after** (`ip -s link`, `ethtool -S`, `nstat -asz`, `tc -s`):
    - errors, drops and retransmits during the test and since boot;
    - real faults (CRC, frame, missed, FIFO, aborted) are separate from Linux's routine `rx_dropped` (unknown
      protocols, unsubscribed multicast; 100k since boot here, which is normal).
- **Consent for tests that can disrupt connectivity.** Asked once at the start with the install and sudo
  questions, one test at a time, default no:
  - **NIC self-test** (`ethtool -t <if> offline`): offered only if the driver supports it. Records the result,
    any failing tests, and how long the link took to come back.
  - **Latency emulation** (`tc netem` on `lo` at 20 / 50 ms RTT): measures whether one TCP connection can
    fill the link at that distance.
    - Refuses to touch `lo` if it already has a custom qdisc.
    - The delay is removed right after each test, again at exit / Ctrl+C (new `cleanup.register_undo`), and
      by a final check.

  Flags: `--allow-disruptive` (agree in advance) and `--no-disruptive` (never). Without a terminal they're
  skipped. Consent answers are listed in the Run plan.
- **New findings:**
  - link slower than both ends support, or below 1 Gb/s;
  - half duplex;
  - weak Wi-Fi on the route in use;
  - backup default routes (here Wi-Fi, metric 600);
  - FIFO qdisc;
  - router latency or loss;
  - kernel stack headroom;
  - TCP unable to fill the link at an emulated RTT, with the buffer settings to change. Without the latency
    test, an *estimate* labelled as such: your 4 MiB `tcp_wmem` max allows ~671 Mbit/s at 50 ms.
- **New cross-checks:**
  - TCP at each emulated RTT vs the socket-buffer ceiling (buffer / RTT);
  - for the server test, NIC byte counters vs iperf3's payload plus framing and ACK overhead, and kernel
    `TcpRetransSegs` vs iperf3's retransmits.
- **Tools:**
  - `iproute2` (`ip`, `ss`, `nstat`, `tc`) is the network component's required tool;
  - `ethtool` is optional;
  - `iw` is hardware-specific (Wi-Fi only);
  - `iperf3` is used even without `--iperf`.
- Network adapters (model, driver, link) are listed in the Hardware table.

### Changed
- The `net` component is part of every run (skip it with `--skip net`). It used to run only with `--iperf`.
- The server phase is titled "Network to HOST (iperf3 server)" and its plan options are listed under
  `remote.*`.

## [0.3.1-2] - 2026-11-29

Follow-up to the network run: log exactly which part of the network test failed, not a guess at why.

### Changed
- **The network test is logged step by step.** 0.3.1-1 turned the blocked ping into an info line that assumed a
  firewall. Each step is now logged on its own: status (ok / failed / partial / skipped) plus the exact
  evidence. Steps, lowest layer first:
  - **Route to server:** source address, interface, and either the gateway or "local subnet".
  - **ICMP echo (ping):** requests sent, replies, and ICMP errors returned. It distinguishes requests
    *silently dropped* from requests *rejected*.
  - **Link-layer neighbour (ARP):** the server's MAC address and neighbour state, which proves the machine is
    on and on the LAN. Skipped when the server is behind a router or is this machine.
  - **TCP connection to port 5201:** the exact local → remote socket. Failures are classified: *refused*
    means nothing is listening; *no answer* means filtered or off.
  - **Server identity:** the server's iperf3 version and OS, via `--get-server-output`. This needs the server
    started with `iperf3 -s -J`; plain and `-V` servers don't send it, and the step says so.
  - **iperf3 transfers:** one step per direction and stream count, with throughput and retransmits, or the
    exact error. Transfers are skipped (not attempted) when the TCP connection failed.
- **One finding per failed step** (warning), in three parts:
  - **Evidence:** exactly what was sent and what came back.
  - **Steps that worked.**
  - **Likely meaning:** an interpretation, labelled as such. For a server that answers ARP/TCP but silently
    drops echo requests, that's a host firewall rule. When the server reports Windows, the finding names the
    Windows Defender Firewall rule involved ("File and Printer Sharing (Echo Request - ICMPv4-In)").
- A failed step marks the network phase `partial` instead of `ok`. Steps aren't counted as tool failures in
  Coverage.
- New **Network test steps** section in the Markdown and HTML reports.
- `--reanalyse` rebuilds the step log from a run's raw ping and iperf3 files. Steps that run didn't record
  (ARP, server identity) are marked "not recorded by this run" rather than re-checked now and presented as
  if they came from the run.

### Fixed
- Step findings are also reported when the server is this machine (they were skipped before).

## [0.3.1-1] - 2026-11-29

Patch from the first real network run (`results/2026-11-29_225805`, `--only net` against a gigabit server).

### Verified
- The network phase works end to end. Upload 927 / 938 Mbit/s (1 / 4 streams), download 934 / 934 Mbit/s:
  98-100% of a gigabit link's 941 Mbit/s TCP maximum, with 0 retransmits.

### Fixed
- **False "Packet loss to the server: 100%" warning.** The server's firewall drops ping (ICMP), while iperf3's
  TCP traffic went through at full speed.
  - No replies at all is no longer recorded as packet loss.
  - If iperf3 reaches the server, the report says the server doesn't answer ping (info). If not, it says to
    check the address and that `iperf3 -s` is running.
- **Cooldown compared across unrelated runs.** A network-only run's cooldown was compared with a full run's
  post-GPU-stress cooldown (GPU edge "-32%"). Cooldown now records which components ran before it and is only
  compared with runs of the same kind.
- **The previous run used for "vs last run"** now prefers the most recent run with the same mode *and* the same
  components. It falls back to same mode, then any run.

### Added
- **Latency from TCP round-trip times** (Linux reports these for iperf3 uploads), so latency is measured even
  when ping is blocked:
  - idle RTT (minimum);
  - RTT under load, for 1 and 4 streams.

  This run: 1.12 ms idle, 1.14 ms at full single-stream load, 2.71 ms with 4 streams.
- **Bufferbloat warning** when latency under load is more than 30 ms above idle, with the usual fix (SQM /
  fq_codel on the router).
- `--reanalyse` re-reads ping and iperf3 raw output with these rules.

## [0.3.1] - 2026-11-29

Review of the first clean full run on 0.3.0-1 (`results/2026-11-29_213735`), and the network phase brought up
to the same standard as the rest before its first real test.

### Verified
- A full run on 0.3.0-1 completed unattended, with no throttling verdict. Every installed tool `ran` in
  Coverage. All results within about 0.5% of the previous full run.

### Added
- **Network phase rebuilt.** It was still at its 0.1 state: one 10 s single-stream test each way.
  - **Run plan:** finds the interface the kernel routes to the server through, plus its negotiated link speed,
    MTU and whether it's Wi-Fi. From these it works out the link's TCP maximum (941 Mbit/s on gigabit with MTU
    1500, after Ethernet/IP/TCP overhead).
  - **ping:** latency, max latency, jitter and packet loss. 30 samples on a full run, 10 on quick.
  - **iperf3:** upload and download with 1 stream (one connection) and, on a full run, 4 parallel streams (what
    the link can carry). 30 s each (10 s quick), ignoring the first 2 s of TCP ramp-up.
  - **Reliability:** retries if the server is still busy from the previous test. Each test gets its own raw
    file. A failed direction is recorded without losing the others.
  - **Findings:** a direction at or above 85% of the TCP maximum is "reaches link speed"; below that is a
    warning with likely causes. Also warns on:
    - a wired link negotiated below 1000 Mb/s (cable or port);
    - over 1000 TCP retransmits;
    - packet loss;
    - a server that is this machine (loopback).
  - **Cross-check:** iperf3 results against the link's TCP ceiling. A value above it means the traffic didn't
    go over that link.

### Fixed
- **Percentage results compared as percent-of-percent.** stress-ng "throughput change" going from 0.13% to 1.49%
  showed as "+1033%". Results measured in % now show their change in points (`+1.4 pts`).
- **Low-confidence results got better/worse arrows.** sysbench's single-thread random 4K read varies ±30% from
  run to run. Low-confidence results now show the change without ▲/▼.
- **Drive results never compared with older runs.** `--reanalyse` now fills in the drive phases' missing
  settings from the run plan and the recorded test file, so 0.3 runs compare drive results against 0.2 runs.
- Plan lists were joined with "x" like a resolution (streams `1x4`). They are now `1, 4`.

## [0.3.0-1] - 2026-11-29

Patch from the first quick run of 0.3.0 (`results/2026-11-29_204843`).

### Fixed
- **GPU still reported as throttling.** With clpeak now running only the graphics card, the compute phase is
  short and the RX 7800 XT spends half of it at its ~90 °C hotspot target. The `TEMP_HOTSPOT` flag was set in
  50% of samples, which tripped the "frequent = throttling" rule. But the clock was the same with and without
  the flag: 2536 MHz flagged vs 2529 MHz unflagged, at the same load.
  - Throttling now means performance actually lost: a measured clock cost over 5%, or a temperature within
    5 °C of critical.
  - How often the flag is set only decides the verdict when the clock cost can't be measured, which needs at
    least 5 loaded samples with the flag and 5 without.
  - The warning now says whether clocks dropped at all ("Clocks did not drop while the flag was set, so no
    performance was lost").

### Verified
- A `--quick` run on 0.3.0 completed unattended. clpeak 3 ran on the graphics card only, through Vulkan and
  OpenCL. Coverage shows every tool ran.

## [0.3.0] - 2026-11-29

Fixes from the first full run of 0.2 (`results/2026-11-29_190534`).

### Fixed
- **GPU compute (clpeak) failed on clpeak 3.x.** clpeak 3 replaced its options (`--global-bandwidth`,
  `--compute-sp`, ...) and its output format. The script's fallback then ran clpeak with no options, which also
  benchmarked the CPU's integrated graphics and the CPU itself.
  - Detects the clpeak version and uses the matching flags.
  - Picks the graphics card's device in each backend (`--devices vulkan:N,opencl:N`) and runs only the planned
    tests.
  - Parses the new output into fp32, fp16, fp64, mixed precision, fp16 matrix (WMMA/coopmat), int8 dot product,
    VRAM bandwidth and PCIe transfer, per API (Vulkan and OpenCL).
  - Never runs clpeak unrestricted.
  - clpeak 3 has a Vulkan backend, so the compute phase now runs even without an OpenCL runtime.
- **"Throttling detected: GPU" was overstated.** The RX 7800 XT sets `TEMP_HOTSPOT` from about 90 °C during
  clpeak's short bursts. That cost about 2% of clock speed, peaked at 93 °C against a 110 °C limit, and never
  happened in the 300 s heat test.
  - A thermal flag now counts as throttling only if it appears in 20% or more of samples, costs more than 5% of
    clock speed, or comes within 5 °C of the critical temperature.
  - Otherwise it is a warning that states the peak temperature, the limit and the clock cost (clock while
    flagged vs unflagged at similar load).
- **Misleading "vs last run" changes** (vkmark -28%, glmark2 -24%): the previous run used the tools' small
  default window and this run used 2560x1440.
  - Phases record the settings that change their numbers: resolution, test length, STREAM array size, fio file
    size, filesystem, encryption.
  - Results are compared only when the settings match. Otherwise they show `≠ settings` with the reason.
- **"RAM below rated speed" warning missing.** dmidecode reports only the JEDEC default (4800). The EXPO/XMP
  rating is now read from the part number. Recognised formats: "6000 Series", G.Skill `F5-6000J...`, Corsair
  `...B6000C36`, Patriot `...G600C30`, Kingston `KF560C36`, Crucial `...60C40...`.

### Added
- **Storage stack finding.** For each tested drive, the report names what sits between fio and the drive: LUKS
  encryption, LVM, filesystem, btrfs compression. It warns when drives on different stacks shouldn't be compared
  head to head. (Here, the 990 PRO is behind LUKS + btrfs zstd and the Kingston is plain ext4.)
- **GPU compute cross-checks:** clpeak Vulkan vs OpenCL, for fp32 compute and VRAM bandwidth. Bandwidth is checked
  against the card's theoretical peak, which amdgpu_top reports (623 GB/s on the RX 7800 XT).
- `--reanalyse` now:
  - re-parses clpeak 3 output;
  - adds the storage stack and the part-number RAM rating;
  - fills in missing settings from the run plan;
  - recomputes the comparison against the previous *older* run.
- README section "Comparing with earlier runs".

### Changed
- The plan option `clpeak_args` is now `clpeak_tests`: a version-independent list of tests, turned into flags
  for whichever clpeak is installed. A full run adds fp64, mixed precision, int8, matrix and PCIe transfer.
- The version string was corrected from 1.0.0 to 0.3.0 to match this changelog.

## [0.2.0] - 2026-11-29

Overhaul after reviewing the first real run of 0.1 (`results/2026-11-29_163330`). Goals: fully unattended runs,
options picked from the hardware, every tool accounted for, and tool disagreements explained.

### Added
- **Run plan** (`suite/plan.py`). Picks each tool's options from the detected hardware before benchmarking. Every
  choice and its reason are listed in a "Run plan" section of the report. On a full run:
  - y-cruncher: the largest size that fits in 45% of free RAM.
  - stress-ng: 300 s matrixprod, plus a 60 s pass of every CPU stress method.
  - STREAM: arrays sized well past the L3 cache.
  - Storage: every physical drive with a writable mount; test file 2x RAM (max 16 GiB, trimmed to free space);
    90 s sequential write.
  - vkmark, glmark2 and FurMark: the monitor's native resolution.
  - GravityMark: every renderer the GPU supports (Vulkan, compute rasteriser, mesh shaders, ray tracing, OpenGL),
    detected from `vulkaninfo`.
- **Cross-checks** (`suite/crosscheck.py`). Compares tools that measure the same quantity, marks the most
  trustworthy one ★ with the reason, and marks values above a hardware ceiling ✖. Checks:
  - memory bandwidth: STREAM vs sysbench, against MT/s × 8 bytes × channels;
  - CPU scaling per physical core: sysbench vs 7-Zip;
  - CPU clock and power: turbostat vs sensors;
  - GPU temperature, clock and power: sensors vs amdgpu_top vs FurMark;
  - disk throughput: fio vs the kernel's `/proc/diskstats`;
  - GPU scores, listed as not comparable.

  Disagreements also appear as findings and in the verdict.
- **Coverage table.** Every tool is listed as ran / partial / failed / skipped / no-hardware / not-needed /
  inventory, with a reason. An installed tool that never ran shows as `NOT RUN`, which means a bug.
- **No overwritten results.** Phase names are unique, each drive gets its own phases
  (`disk_<dev>_<job>`), and a repeated (tool, metric) is kept as `#2` with a warning.
- **Multi-drive testing.** One writable mount per physical disk. The script's own folder is preferred for its
  disk. Drives with no usable mount are listed as skipped, with the reason.
- `--reanalyse RUN_DIR`: rebuilds findings, cross-checks, coverage and reports from an existing run's raw files,
  without benchmarking.
- `opencl-mesa` (rusticl) as an optional tool. `RUSTICL_ENABLE` is set automatically for AMD and Intel GPUs.
- Theoretical RAM bandwidth and a "RAM below rated speed" warning.
- Native monitor resolution from DRM, and Vulkan feature detection (mesh shaders, ray tracing).
- New metrics:
  - y-cruncher multi-core efficiency;
  - per-core scaling efficiency and SMT uplift;
  - turbostat busy clock;
  - FurMark min/avg/max FPS, peak temperature and peak clock.

### Fixed
- **GravityMark opened a web dashboard and ignored its options.** The AUR `gravitymark` command starts
  `Browser.x64` on localhost:62828. It ran at the wrong resolution, never closed, and used up the full 15-minute
  timeout. The script now runs `/opt/gravitymark/bin/GravityMark.x64` directly with `-benchmark 1 -close 1` and
  stops any dashboard process left behind.
- **False GPU "throttling":**
  - `PPT`/`TDC`/`EDC` flags mean the card is at its power limit. They are now info, with the percentage of
    samples.
  - `EDC_CPU` came from the CPU's integrated graphics. amdgpu_top reasons are now filtered per PCI device, and
    `*_CPU`/`*_SOC` reasons are dropped.
- **y-cruncher results not parsed:** ANSI colour codes in its output are now stripped.
- **sysbench memory headlined as RAM bandwidth.** Its 872 GB/s "read" re-reads a cache-sized buffer. It is now
  marked low confidence, and STREAM is the reference.
- **CPU scaling efficiency** was divided by logical threads (51%). It is now per physical core (102%), with
  SMT uplift shown separately.
- **turbostat never produced data:** background `sudo -n` lost the terminal its cached password is tied to.
  Monitors now stay in the terminal's session (`process_group=0`), and cleanup can stop root processes.
- **The CPU's integrated graphics was misnamed** ("Radeon 610M"). It is now "AMD Radeon Graphics (integrated)".
- Duplicate findings removed.

### Changed
- **FurMark** runs with `--no-score-box --no-osi --title-bar 0` only. `--disable-traces` and
  `--furmark-vram-test-gb` crash FurMark 2.11 on Linux.
- A full run now takes about 45-60 minutes; `--quick` takes about 10.

## [0.1.0] - 2026-11-29

Initial build.

### Added
- `hwbench.py`: a single Python 3 script (standard library only) that inventories the hardware, benchmarks
  CPU, RAM, storage, GPU and, optionally, network, and logs sensors throughout.
- **Hardware inventory:** CPU, cache and frequency policy, motherboard and BIOS, RAM sticks (dmidecode), GPUs
  (discrete and integrated, VRAM, power cap, PCIe link), Vulkan and OpenGL drivers, drives with SMART health and
  wear.
- **Benchmarks:**
  - CPU: sysbench single and multi-thread, 7-Zip, y-cruncher, stress-ng sustained load.
  - RAM: sysbench memory and a bundled STREAM-style test compiled with gcc.
  - Storage: fio sequential and random, read and write.
  - GPU: vkmark, glmark2, GravityMark, clpeak, and FurMark sustained load (vkmark loop as fallback).
  - Network: iperf3 (`--iperf HOST`).
- **Sensor sampler:** temperature, clock, power, load and disk throughput from sysfs every second, saved to
  `samples.csv`. Includes an idle baseline and a cooldown phase.
- **Throttle analysis:** fresh vs heat-soaked clocks, temperatures near critical, vendor throttle reasons
  (nvidia-smi, amdgpu_top), PCIe link speed, and NVMe thermal limits / SLC-cache exhaustion.
- **Reports in `results/<timestamp>/`:**
  - `report.md` and `report.json`, rewritten after every phase;
  - `report.html` with inline SVG charts, opened at the end;
  - `raw/` with every tool's raw output;
  - a comparison with the previous run.
- **Three tool pools:** required, optional and hardware-specific.
  - Missing tools are offered for install with pacman, or yay/paru for AUR.
  - Declining a required tool exits with code 1 and writes nothing.
  - Declining an optional tool skips its phases.
- Flags: `--quick`, `--only`, `--skip`, `--disk-path`, `--disk-size`, `--iperf`, `--tool-path`, `--yes`,
  `--no-install`.
- Cleanup of temporary and test files, including on Ctrl+C. Logs and installed tools are kept.

### Known issues (found in the first real run, fixed in 0.2.0)
- GravityMark opened its web dashboard instead of running unattended.
- GPU power-limit flags and the integrated graphics' `EDC_CPU` were reported as throttling.
- y-cruncher, FurMark and turbostat results were missing.
- sysbench's cache-bound memory figure was presented as RAM bandwidth.
- CPU scaling efficiency was calculated per thread.
- One drive only, no cross-tool comparison, no record of skipped tools.

---

## Road to 1.0

1.0 is cut when a full run on real hardware meets every point of [the vision](#the-vision) with no manual
fixes in between. Status:

| Criterion | Vision | Status |
|---|---|---|
| Full run completes unattended: no windows, dashboards or prompts after start | 1 | ✅ verified in 0.2 / 0.3 |
| Every installed tool `ran` in Coverage: no `failed` or `NOT RUN` | 2, 3 | ✅ quick + full run on 0.3.0-1 |
| No false throttling verdicts; every warning explains itself | 5 | ✅ full run on 0.3.0-1 |
| Cross-checks agree, or the disagreement is explained (STREAM vs sysbench is expected) | 4 | ✅ |
| `--quick` run verified on the current version | 2 | ✅ verified on 0.3.0 |
| Run with RAM at its rated speed (EXPO on), with the comparison showing the gain | 4 | ⏳ waiting on the BIOS change |
| Local network phase in a full run, with ethtool installed | 2, 7 | ⏳ full run on 0.4.0: every step ran except netem (sudo bug, fixed in 0.4.0-1); re-check netem |
| Consent prompt on a terminal: each disruptive test asked separately, declining works, `lo` is clean afterwards (incl. Ctrl+C during the latency test) | 7 | ⏳ not run yet (needs your terminal and sudo) |
| Network phase (`--iperf`) tested against a real server | 2 | ✅ verified on 0.3.1 (gigabit, wired) |
| Required-tool decline path (exit 1, nothing written) re-tested on the current version | 6 | ⏳ last verified on 0.1 |
| No temporary files left in /tmp or on any tested drive after a run, including after Ctrl+C | 6 | ✅ normal exit / ⏳ Ctrl+C on 0.3 |

Not required for 1.0, but known to be untested: NVIDIA and Intel GPU paths (nvidia-smi, intel_gpu_top), and
distros other than Arch.
