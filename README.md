# sysbench-suite (`hwbench.py`)

One command that logs your hardware, benchmarks the CPU, RAM, storage and GPU, records
temperatures, clocks and power every second, and tells you if anything throttled.

```bash
python3 hwbench.py            # full run, ~45-60 min: every tool, every drive, every GPU renderer
python3 hwbench.py --quick    # quick run, ~10 min: one drive, small sizes, Vulkan only
python3 hwbench.py --only cpu,mem
python3 hwbench.py --skip gpu
python3 hwbench.py --only net                    # local network only: this PC + its router, no server needed
python3 hwbench.py --iperf 192.168.1.10          # also test against a server (run `iperf3 -s -J` on it first)
python3 hwbench.py --no-disruptive               # never run tests that can disrupt connectivity
python3 hwbench.py --disk-path /mnt/games        # benchmark only this drive
python3 hwbench.py --allow-drive /mnt/games --slc-test   # agree in advance: extra drive + SLC cache test
python3 hwbench.py --only cpu --repeat 3         # run the short tests 3 times, report the median
python3 hwbench.py --reanalyse results/<run>      # rebuild findings / cross-checks / reports of an old run
python3 hwbench.py --tool-path furmark=/opt/FurMark2/furmark
```

The Python code uses only the standard library. hwbench detects Linux or Windows when it starts.
Automatic package installation on Linux uses Arch's `pacman` and `yay` or `paru`.
On other Linux distributions, supply the tools yourself and use `--no-install`.

## Windows first run

From PowerShell in the project directory, run:

```powershell
py -3 hwbench.py --quick
```

The Windows backend runs with your current permissions and uses Python's built-in
workloads. It produces the same JSON, Markdown, HTML, and sample files as Linux.

- **CPU** measures SHA-256 throughput in single-thread, multi-thread, and sustained phases.
- **Memory** measures single-threaded buffer copy throughput. The copy rate can include CPU cache effects.
- **Storage** writes one scratch file locally under `--disk-path`, or under the program directory by default.
  `--quick` writes 256 MiB and the default run writes 1 GiB. The reported speed includes the final file
  flush. The run skips the write if it would use more than a quarter of the available space.
- **Telemetry** samples CPU utilization. The report marks GPU and network benchmarks and thermal
  assessment as unavailable.

Windows workload scores use separate metric identities from the existing Linux workload scores.
Compare runs that used the same workload and settings. To rebuild reports, use
`py -3 hwbench.py --reanalyse results/<run>` with the actual run directory.

The following tool and benchmark details cover the Linux backend. Version history is in
[CHANGELOG.md](CHANGELOG.md).

## Tool pools

| Pool | Tools | If missing |
|---|---|---|
| **Required** (one per major component) | `lscpu`, `lspci`, `sysbench` (CPU + RAM), `stress-ng` (CPU heat), `fio` (storage), `vkmark` (GPU), `iproute2` (network: `ip`, `ss`, `nstat`, `tc`) | You're asked to install. Say no, and the script exits with code 1. **Nothing is written to disk.** |
| **Optional** | `7zip`, `y-cruncher`, `gcc` (STREAM-style RAM test), `glmark2`, `clpeak` + `clinfo` + `opencl-mesa` (rusticl), FurMark 2, GravityMark, `iperf3`, `ethtool`, `turbostat`, `smartctl`, `dmidecode`, `vulkaninfo`, `eglinfo` | You're asked once (all / none / choose each). Declined tools are skipped. |
| **Hardware-specific** | `nvidia-smi`, `amdgpu_top`, `intel_gpu_top`, `nvme-cli`, `iw` (Wi-Fi) | Skipped silently when you don't have that hardware. If you do, they're offered like optional tools. |

- If you skip a component (for example `--skip gpu`), its required tool isn't demanded.
- `--yes` installs missing **repo** (pacman) packages without asking. AUR packages (y-cruncher, FurMark,
  GravityMark) are build scripts written by other people that run as your user, so `--yes` alone skips them.
  Install them interactively (yay/paru shows you the PKGBUILD) or add `--yes-aur`. `--no-install` never installs.
- Without a terminal, `--no-install` is the default.
- Tools that need root (`dmidecode`, `smartctl`, `turbostat`) use sudo if you allow it. Otherwise the extra detail they give is just left out.

## Unattended, hardware-driven runs

After the questions at the start (installs, consent for extra drives and for tests that can disrupt connectivity or add SSD wear, sudo), nothing needs input: there are no dashboards, score boxes or windows to click.
- **GravityMark:** the AUR `gravitymark` command opens a web dashboard (`Browser.x64` on localhost). The script runs the real `GravityMark.x64` directly, with `-close 1`, and never starts the dashboard.
- **FurMark:** runs fullscreen with `--no-score-box`. A window gets whatever size the window manager tiles it to (on Hyprland it was 1261x688 in one run and 1261x1390 in the next, for the same 2560x1440 request), and FurMark's FPS scales with the pixel count. The size FurMark reports is recorded, so runs at different sizes are never compared. It covers your screen for the sustained GPU test (5 min). Its `--furmark-vram-test-gb` and `--disable-traces` options crash FurMark 2.11 on Linux, so they're not used.
- **Root monitors:** turbostat runs through `sudo -n` in the script's own terminal session, because sudo's cached password is tied to the terminal.

Before benchmarking, `suite/plan.py` picks each tool's options from the detected hardware. Every choice and its reason are listed in the report's **Run plan** section.

| | Full run | `--quick` |
|---|---|---|
| CPU | sysbench, 7-Zip, y-cruncher (largest size that fits in RAM), stress-ng 300 s + a 60 s every-method pass | small sizes, 60 s |
| RAM | STREAM-style arrays sized well past the L3 cache; sysbench block-size sweep (1 thread + all threads, 4 KiB up to 16x L3): RAM read-only / write-only bandwidth and where the caches run out | x4 steps, smaller arrays |
| Storage | the `--disk-path` drive, plus **each other drive you agree to** at the start; file 2x RAM (max 16 GiB, trimmed to free space); writes are **size-bound**: one sequential pass + 4 GiB of random 4K writes (~21 GB per drive); reads 30 s each; opt-in SLC cache test | one drive, 1 GiB file, 8 GiB sequential + 1 GiB random |
| Network, local (always) | adapters (ethtool / iw), TCP and queueing settings, router ping + ARP (50 pings), loopback iperf3 TCP 1 + 4 streams and UDP flood (15 s each), error/drop/retransmit counters before vs after; with consent: latency emulation at 20 / 50 ms and the NIC self-test | 10 pings, TCP 1 stream 5 s, no UDP, latency 20 ms only |
| Network, server (with `--iperf HOST`) | ping latency/jitter/loss (30 pings); iperf3 upload + download with 1 and 4 streams, 30 s each; checked against the link's TCP maximum; NIC byte and kernel retransmit counters cross-checked against iperf3 | 10 pings, 1 stream, 10 s |
| GPU | vkmark + glmark2 at the monitor's native size; GravityMark in every renderer the GPU supports (Vulkan, compute, mesh shader, ray tracing, OpenGL); clpeak on the graphics card only, through Vulkan and OpenCL (fp32/fp16/fp64/mixed/int8/matrix, VRAM + PCIe bandwidth; clpeak 1.x and 3.x both supported, rusticl auto-enabled); FurMark fullscreen for 300 s | 720p, Vulkan only, 60 s |

## How results are measured

- **Pre-flight check (5 s, read-only, before anything is written).** It measures background CPU, drive and GPU
  activity, lists the busiest processes, and reads the power settings (governor, EPP, boost, frequency caps,
  power profile), CPU vulnerability mitigations and memory state. A busy or power-saving PC is warned about
  and noted in the report's **Before the run** section; the run never waits or stops for it.
- **Order: short tests first, sustained tests last.**
  idle → CPU single/multi → memory → storage → GPU graphics/compute → network → *cool down* → CPU sustained →
  *cool down* → GPU sustained → cooldown. No short test inherits the heat of a 5-minute stress test.
- **Cool-down gate.** Before each sustained test the script waits until the CPU (and GPU) are back within 3 °C of
  the idle baseline, at most 180 s (60 s quick). If it isn't reached, the report says how warm it started.
- **Start temperatures** are recorded for every phase. If a phase started more than 8 °C warmer or colder than last
  time, the comparison says so.
- **Spread (±).** Results show their spread (coefficient of variation) from data the run already collects:
  sysbench's per-second rate (second 1 left out as warm-up), stress-ng's 10 s chunks, the drive's per-second
  rate from kernel diskstats (first 2 s left out), STREAM's repetitions. A spread above 5% marks the result
  *low confidence*. Sustained tests and drive writes are exempt, because a falling rate is what they measure.
- **Your usual range.** With at least 3 earlier comparable runs (same mode, same recorded settings; up to the last
  5), each result shows its usual range, and a result more than 2% outside it gets an info finding.
- **`--repeat N`** (1-5, default 1) runs the short tests (sysbench CPU, 7-Zip, y-cruncher, STREAM, fio reads,
  clpeak) N times and reports the median. Across four full runs on the test PC almost every result repeated
  within 0.5%, so the default is 1. A repeated run is only compared with runs using the same N.
- **Warm-up:** fio reads skip their first 2 s (`--ramp_time`); STREAM skips its first repetition.
- **Extent check:** after the sequential write, `filefrag` shows how the test file landed on disk. On btrfs with
  compression, compressed extents would mean fio measured the compressor; the result would then be marked
  low confidence. (On the test PC's `compress=zstd:3` home drive, fio's random data was stored uncompressed.)
- **CPU pinning is not used:** single-thread sysbench already repeats within 0.1% without it.
- **Units:** MB, GB = 10^6, 10^9 bytes; MiB, GiB = 2^20, 2^30 bytes; Mbit/s = 10^6 bits/s. Each report repeats this.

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
| `samples.csv` | one row per second: every temperature, clock, power, load and disk counter. An empty cell means "not available" (never zero). `dt` is the time since the previous row; `mixed` = 1 marks the row whose interval spans two phases, which the analysis leaves out |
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
  - write speed collapsing. This is told apart from SLC cache exhaustion by temperature;
  - with the opt-in SLC test: the size of the fast write cache, and the speed before and after it.
- **System:** swapping during a phase, a busy system during the idle baseline, the pre-flight warnings, and a
  sustained test that started before the PC had cooled back to idle.
- **Telemetry:** late sensor samples, impossible readings (a 400 °C sensor glitch, a counter that went
  backwards: both are left blank, counted and reported, never used) and the sampler's own CPU use.

### What a finding tells you

A finding separates what was **measured** from what it most likely **means**, and says how sure it is:

| Confidence | Meaning |
|---|---|
| confirmed | two independent signals agree (clock drop *and* temperature at the limit), or a setting was read directly |
| probable | one strong signal with a well-known cause (write speed fell on a cool drive: the SLC cache) |
| possible | one signal; the cause is a guess (clocks fell, temperature fine, power not measured) |
| inconclusive | the signals contradict each other (clocks "fell" but stress-ng's work rate held); both are listed |

Each finding also lists its **evidence** (values, thresholds, times), the **other explanations** considered and
why each was ruled out or left open, and the **rule** that produced it. `meta.rules_version` in `report.json`
records which version of the rules analysed a run; `--reanalyse` re-runs the current rules on an old run.

## Writing to drives: what's asked, and how much is written

A run only writes to the drive holding `--disk-path` (by default, this folder) without asking. Everything
else is asked once at the start, default no; without a terminal it's declined unless a flag agreed in advance:

| Offer | What's written | Flags |
|---|---|---|
| Test files on another drive | a temporary test file: one sequential pass (≤16 GiB) + 4 GiB random writes, ~21 GB in all; deleted afterwards. The prompt lists the drive's model, mount, whether it's removable / USB, and the amount | `--allow-drive /mnt/games` (a mount path is safer than `nvme1n1`: kernel drive names can swap between boots), `--no-extra-drives` |
| SLC cache test (full runs) | keeps writing until the drive's fast write cache runs out, stops ~10 s after the speed drops, and reports the cache size. At most min(200 GB, 25% of free space) per drive | `--slc-test`, `--no-slc-test` |

The SLC test watches the drive's own write counter (`/proc/diskstats`) once a second. It stops once the
speed has stayed below half of its best for 10 s. Dynamic SLC caches shrink as a drive fills, so the size it
reports depends on how full the drive is.

## Cleanup

All scratch files go in temporary directories that are removed on exit, including on Ctrl-C and SIGTERM:
- the fio test file (in a hidden `.hwbench-fio-*` folder on each tested drive);
- tool working files, including y-cruncher's `Pi - *.txt` validation file;
- helper processes such as the private loopback iperf3 server.

System changes are reverted the same way, before anything else: the `tc netem` delay on `lo` is removed right
after each latency test, again at exit, and a final check makes sure no netem qdisc is left on `lo`.

If a run can't clean up, because it was killed with SIGKILL, ran out of memory or the power went, the next run
finds what it left and cleans it up after the prompts:
- a run folder whose report still says `running` is marked `killed` and re-analysed;
- scratch folders are deleted. Only folders carrying hwbench's `.hwbench-owner` marker are touched;
- leftover tool processes are stopped. They're recognised by the `HWBENCH_RUN` tag in their environment, or, for
  root monitors, by their exact `sudo -n turbostat` command line;
- a leftover latency delay on `lo` is removed if you say yes. It's recognised by its fixed handle `8b7e:`.
  Without a terminal you get the command to remove it instead.

`python3 hwbench.py --leftovers` only lists these and writes nothing (exit 1 if it found any).

**One run at a time.** Two runs would measure each other, so a second one exits straight away and names the
first one's PID. The lock is an abstract Unix socket: it writes nothing to disk and is released however the run
ends. Closing the terminal (SIGHUP) stops a run like Ctrl+C does, and the rest of its output goes to
`console.log` in the run folder. If the free space where the reports go is below what the run needs, the run
exits before writing anything; a full run needs about 60 MB, mostly the GPU monitor log.

Kept: `results/`, any packages installed, and the compiled STREAM-style binary in `~/.cache/sysbench-suite/`.
That binary is rebuilt when the source, compiler flags, compiler version or CPU change, and it's only run if
you own it and nobody else can write to it.

## Running the tests

```bash
python3 -m unittest discover -s tests          # ~2 s, no hardware or root needed
UPDATE_GOLDEN=1 python3 -m unittest discover -s tests   # accept an intended change in report output
```

The tests use recorded output from real runs (`tests/fixtures/`, scrubbed of hostname, IPs and MAC addresses by
`tests/fixtures/make_fixtures.py`). They cover every parser (including truncated and garbage input), the
diagnostic rules on synthetic telemetry (normal, degraded, ambiguous, contradictory, missing sensors), sampler
integrity, reports from every earlier version, live-vs-reanalysis equivalence, golden Markdown reports, process
cleanup on timeout and Ctrl+C, and the security checks. GitHub Actions runs them on Python 3.11 and 3.14 for every
push (`.github/workflows/tests.yml`).

## Notes

- `vendor/stream_lite.c` is an independent STREAM-style implementation (Copy/Scale/Add/Triad). Report its numbers as "STREAM-style", not as official STREAM results.
- **Integrated vs dedicated graphics:** each GPU is classified from sysfs. On AMD, a dedicated card has its own VRAM chips (`mem_info_vram_vendor`) and a board type; an integrated GPU has neither, because its "VRAM" is borrowed from system RAM. NVIDIA is always dedicated. Intel's built-in graphics always sits at PCI `00:02.0`. Exact AMD model names come from libdrm's `amdgpu.ids` table, so you see "RX 7800 XT" rather than "7700 XT / 7800 XT". The terminal, reports and charts label which GPU is which and explain why two show up.
- Mesa is pointed at the discrete GPU (`MESA_VK_DEVICE_SELECT`, `DRI_PRIME`), so on a CPU with an iGPU the benchmark doesn't run on the iGPU.

## Comparing with earlier runs

Each phase is compared with the newest earlier completed run (same mode, quick or full) in which that phase ran
with the same settings, so a one-off `--repeat 2` run doesn't block comparisons for the next normal run. When
phases were compared with different runs, the report lists which run each one used. Phases record the settings
that change their numbers (resolution, the size each GPU tool actually rendered at, test length, STREAM size, fio
file size, filesystem, drive model, `--repeat`). When no earlier run matches, or the older run didn't record them, the result
shows `≠ settings` with the reason instead of a misleading percentage. With 3 or more comparable earlier runs the
usual range is shown too (see [How results are measured](#how-results-are-measured)).

## Network: local by default, a server only if you name one

The network test needs no server. Without `--iperf` it uses only this PC and its default gateway (your router):
**nothing is sent past the router**, so there's no DNS, internet or third-party server. Each part is a logged step
with its evidence (see "Network test steps" in the report):

| Step | Tool | What it shows |
|---|---|---|
| Adapters | `ethtool`, `iw`, sysfs | model, driver and firmware; negotiated speed / duplex against what the adapter **and the other end** (switch/router port) support; offloads, ring buffers, EEE; Wi-Fi signal, bitrate, band |
| TCP / queueing settings | `/proc/sys`, `tc -s qdisc` | congestion control, default qdisc, socket-buffer limits; qdisc drops / overlimits per adapter |
| Router | `ping`, `ip neigh` | LAN latency, jitter and loss; whether the router answers ARP |
| Loopback stack | `iperf3` (private server on 127.0.0.1), `ss -ti` | how fast the kernel network stack itself is (TCP 1 / 4 streams, UDP flood), with the socket's RTT, cwnd and retransmits sampled mid-transfer |
| Counters | `ip -s link`, `ethtool -S`, `nstat` | errors, drops and retransmits **during the test** and **since boot**. Real faults (CRC, frame, missed, FIFO) are kept separate from routine kernel drops (unknown protocols, unsubscribed multicast) |

**Tests that can disrupt connectivity are never run without consent.** At the start, together with the install
and sudo questions, you're asked about each one separately; the default is no:

| Test | What happens while it runs | Why it's useful |
|---|---|---|
| NIC self-test (`ethtool -t <if> offline`) | The link usually drops for a few seconds. Only offered if the driver supports it. | The card's own hardware diagnostics; the report also records how long the link took to come back |
| Latency emulation (`tc netem` on `lo`) | Programs talking to local services (127.0.0.1) see 20 / 50 ms extra delay for about a minute; the real network isn't touched. The delay is removed afterwards, even on Ctrl+C. | Shows whether your TCP buffer settings let one connection fill your link to far-away servers, checked against the buffer / RTT limit |

Without a terminal, or with `--no-disruptive`, they're skipped and the report says why. `--allow-disruptive`
agrees in advance. Without the latency measurement, the report still gives an **estimate** (labelled as one) of
the speed your buffer settings allow at 20 / 50 / 100 ms.

`--iperf HOST` adds a second phase against that server: the steps below, plus NIC byte counters and kernel
retransmits cross-checked against what iperf3 reports.

## Network test steps (server)

With `--iperf HOST`, the server test logs each step on its own, lowest layer first. Each step is marked ok,
failed, partial or skipped, along with exactly what was sent and what came back:

| Step | What it checks |
|---|---|
| Route to server | which interface and gateway the kernel uses |
| ICMP echo (ping) | requests sent, replies, ICMP errors returned (silently dropped vs rejected) |
| Link-layer neighbour (ARP) | whether the machine answered ARP (only when it's on the same subnet) |
| TCP connection to port 5201 | iperf3's control connection (refused = nothing listening; no answer = filtered or off) |
| Server identity | the server's iperf3 version and OS (needs `iperf3 -s -J` on the server) |
| iperf3 transfers | one step per direction and stream count |

Every failed step gets its own finding. The finding gives the evidence, lists the steps that still worked, and
says what that combination most likely means, for example "answers ARP and TCP but silently drops ICMP echo:
a host firewall rule". A failed step marks the network phase `partial`.

