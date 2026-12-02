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

## [0.8.0-3] - 2026-12-02

From run `2026-12-02_064827`: the latency test ran (20 / 50 ms, removed after each), but nothing on the console
showed it. The network phase is about 2 minutes of sub-tests behind one status line, "Local network (no server)",
and its steps were only logged once finished.

### Fixed
- **The live status line names the sub-test a phase is on** (`Context.doing()`), e.g.
  `[ 75s] Local network (no server): latency emulation, TCP at 20 ms RTT (15 s)`. The network phase names its
  gateway ping, loopback TCP / UDP tests, latency emulation and NIC self-test.
- **System changes get a permanent console line:** "Latency emulation: 20 ms round-trip delay added to lo ..."
  and "... delay removed from lo"; the NIC self-test says the adapter goes offline.
- `info()` / `warn()` clear a live status line first, so a message never lands in the middle of one.
- Tests: 176 (+ the status line's activity).

## [0.8.0-2] - 2026-12-02

From runs `2026-12-02_063938` and `_064314`: you agreed to the latency test, sudo ended up unused, and the
test was skipped about 3 minutes later with "sudo isn't available" and no reason given.

### Fixed
- **A test you agreed to that can't run without sudo is now flagged at the start.** Right after the sudo step,
  the run says which ones will be skipped and why.
- **The run records why sudo is off** (`meta.sudo_why`: you answered no, the password wasn't accepted or was
  cancelled, `--no-sudo`, no terminal), and the skipped step quotes it.
- Tests: 175 (+ the sudo reasons).

## [0.8.0-1] - 2026-12-02

Fixes from the 0.8.0 runs of 2026-12-01 (`_225030`, `_234623`, `_235234`).

### Fixed
- **`--leftovers` listed the browser showing the report, and the next run would have closed it.** The report is
  opened from the run, so the browser inherited `HWBENCH_RUN` and looked like a tool of a dead run (seen after the
  full run `2026-12-01_235234`: xdg-open, Firefox and its content processes). The report is now opened without the
  tag, and a process whose tagged run finished (complete, interrupted or error) is never a leftover: a run that
  finishes stops its own tools.
- **A changed setting of one tool no longer blocks the phase's other tools from "vs last run" and the usual
  range.** Run `2026-12-01_234623` (EXPO on) showed no memory comparison at all: the sysbench sweep changed in
  0.4.1, so STREAM was marked "settings changed" too, though its array size hadn't changed. Settings that only one
  tool uses are listed in `SETTING_TOOL` (`suite/report/json_out.py`): STREAM's array size, the sysbench sweep, and
  each graphics suite's render size. Re-analysed, that run shows STREAM Triad +20.6% against the last full run at
  4800 MT/s.
- Tests: 174 (+ a finished run's processes, + per-tool settings).

## [0.8.0] - 2026-12-01

Review batch 4: the remaining 1.0 checks. A run that's killed, run twice, or left without its terminal now
cleans up after itself, and the checks that need your terminal are written up in
`.documentation/batch4-checks.md`.

### Added
- **One run at a time.** A second hwbench exits straight away and names the PID of the run in progress; two runs
  would measure each other. The lock is an abstract Unix socket (`suite/lock.py`): nothing on disk, and it's
  released however the run ends.
- **Recovery after a kill** (`suite/recovery.py`). SIGKILL, OOM or a power cut leaves things the normal cleanup
  can't reach. The next run lists them before any prompt and fixes them after the prompts:
  - run folders still marked `running` become `killed` and are re-analysed;
  - scratch folders carrying the new `.hwbench-owner` marker are deleted;
  - tool processes tagged `HWBENCH_RUN` are stopped (root monitors: by their exact `sudo -n` command line);
  - the latency delay on `lo` is removed if you say yes.
- **`--leftovers`:** lists those leftovers and exits, writing nothing (exit 1 if any are found).
- **Closing the terminal (SIGHUP)** stops the run like Ctrl+C: system changes are reverted, temp files removed and
  reports written. The rest of the console output goes to `console.log` in the run folder.
- **A disk-space check for the reports.** The run folder's size is estimated (about 60 MB for a full run, mostly
  the GPU monitor log). Too little space: exit before anything is written. Less than 3x: a warning.
- **Tests:** 172 in total.
  - `test_abort.py` runs the real command and checks that a declined required tool, a second run, `--leftovers` and
    Ctrl+C before the first write leave no results folder, temp file or `__pycache__`.
  - `test_recovery.py` and `test_compare.py` are new.

### Changed
- **"vs last run" compares like with like.** Each phase is compared with the newest earlier run in which it ran
  with the same settings. Before, every phase used the newest run, so one `--repeat 2` run made the next normal
  run show "settings changed" everywhere. Phases without settings (idle, cool-down) prefer a run of the same
  components. The report says which run each phase was compared with when they differ, and each comparison
  records `prev_started`.
- **The latency test's netem qdisc** gets a fixed handle (`8b7e:`), so a leftover one is provably hwbench's.
- **Tests that can't run here are named at the consent step.** They're listed under "not asked about" with the
  reason, e.g. "NIC self-test: no adapter's driver supports the ethtool self-test (enp14s0: r8169, wlp15s0:
  mt7921e)". Before, the reason was only in the report, so a missing question looked like a bug.
- **Ctrl+C before the first write** exits 130 with "nothing was written to disk" instead of a traceback (it used to
  do so only during installs).

### Verified (no terminal needed)
- Required tool declined: exit 1, nothing written. Last checked on 0.1.
- Ctrl+C during fio (run `2026-12-01_155116`): interrupted, reports written, no scratch file or fio left.
- SIGHUP during the CPU phase (`2026-12-01_155036`): interrupted, `console.log` written.
- SIGKILL during fio (`2026-12-01_155155`): the next run removed 1 GiB of scratch and marked the run `killed`.
- A second run while one is going is refused.

## [0.7.0] - 2026-12-01

Review batch 3, tests and refactor. The goal: a run analysed live and the same run re-analysed later give
identical results, every conclusion says how sure it is and why, and regressions are caught by tests instead of
by the next full run.

### Added
- **Test suite** (`tests/`, standard-library `unittest`, ~3 s, 148 tests). It covers:
  - every tool parser on real output, plus empty, truncated and garbage input;
  - the diagnostic rules on synthetic telemetry (normal, degraded, ambiguous, contradictory, missing sensors;
    boost decay is never flagged);
  - sampler integrity on a fake `/proc`;
  - reports from 0.3.0, 0.3.1, 0.4.0, 0.5.0, 0.6.0 and 0.7.0 runs;
  - live-vs-reanalysis equivalence;
  - golden Markdown reports;
  - process cleanup on timeout and Ctrl+C;
  - consent flags;
  - the security checks.

  Fixtures are trimmed copies of real runs with the hostname, IPs, MAC addresses and username scrubbed
  (`tests/fixtures/make_fixtures.py`); a test checks nothing identifying is left.
- **CI:** `.github/workflows/tests.yml` runs the tests on Python 3.11 and 3.14 for every push.
- **Structured findings.** Every finding now has:
  - a `rule` id;
  - a `confidence` level: confirmed (two independent signals agree, or a setting was read directly), probable,
    possible, or inconclusive (the signals contradict each other);
  - the `observation` (what was measured) apart from the `explanation` (what it likely means);
  - an `evidence` dict with values, thresholds and times;
  - the `alternatives` considered.

  The reports show a confidence column, with evidence under each finding (expandable in HTML). New cases:
  - a CPU clock drop while stress-ng's work rate held is *inconclusive*;
  - a disk write drop is *confirmed* as the SLC cache only when an SLC test measured it;
  - a GPU thermal flag with no measurable clock cost is *possible*.
- **`meta.schema_version`** (report layout) and **`meta.rules_version`** (diagnostic rules, now 1).
- **Telemetry integrity** (`meta.telemetry`, a line at the top of the report):
  - every sample records `dt` (time since the previous one), and late samples are counted;
  - impossible readings (temperature outside −20…150 °C, clocks, watts, %, MB/s) are blanked, counted and
    reported;
  - a cumulative counter that goes backwards (disk, swap, CPU time) gives "unknown" for that second, not a
    negative or huge rate;
  - RAPL energy wraparound is corrected;
  - the sampler's own CPU use and the live report writer's time are measured. On this PC the sampler used
    0.22% of one core and a report write took 1.9 ms on average.
- **`mixed` sample column:** the row whose interval spans two phases is left out of the analysis, so no phase
  inherits a second of the one before it.
- **Phase states `unsupported`** (no hardware or tool for it, e.g. no GPU, iperf3 missing; before this it was
  "skipped") **and `pending`** (live reports list the phases still to come).
- **Executable checks:** each tool's real path is recorded (`real_path`). There's a warning when a binary or
  its folder can be written by someone other than you or root, or when PATH has an empty or relative entry.
- **Report validation:** `report.json` files read from disk are treated as untrusted. History and comparisons
  skip malformed or oversized ones (and say so), and `--reanalyse` refuses them with the reasons.
- **Sensor identities** (`thresholds.sensor_ids`): which physical drive (by model) and GPU (by PCI address)
  each column reads.

### Changed
- **One analysis path.** `suite/analysis.py` (`analyse_run`) is used by both the end of a live run and
  `--reanalyse`, so they can't drift apart. Reanalysing a fresh run gives identical findings, comparisons,
  history, sensor statistics, cross-checks and coverage (tested).
- **Reanalysis moved out of `hwbench.py`** into `suite/reanalyse.py`, with a `reparse()` hook in each bench
  module. Parsers that were inline in the run functions are now pure `parse_*()` functions, shared by the
  live run and reanalysis: sysbench, 7-Zip, y-cruncher, stress-ng, turbostat, sysbench memory, vkmark,
  glmark2, GravityMark, ping and iperf3. `hwbench.py` went from 913 to 636 lines.
- A drive's start temperature is only compared against the same drive model: kernel names swap between boots.
- An interrupted run's verdict now says "(incomplete run: interrupted)" after reanalysis too, as it already
  did live.
- The HTML template is filled in one pass, so report text containing `__RESULTS__` etc. is never treated as a
  placeholder.
- The idle and cool-down phases read only their own samples instead of copying the whole sample list.

### Fixed
- A tool that exited normally but left a background child running: the child now gets stopped with the
  tool's process group. Before, only a timeout or Ctrl+C stopped the group.
- Ctrl+C during a tool left its output pipes open.
- `gpu*_vram_mb` recorded 0 MB when the reading was unavailable; it's now blank.
- File handles were left open in many places: the sampler, the nvidia-smi parser, `storage_stack`, the
  monitor logs, and the sysfs / `/proc` reads in hw, specs, plan, mem and netlocal. All are closed now
  (`util.slurp`).

Found in a review of batches 1-3 (2026-12-01):
- **Memory channels on Intel boards were undercounted.** Slots named `Controller0-ChannelA-DIMM0` and
  `Controller1-ChannelA-DIMM0` counted as one channel, which halved the theoretical peak and could mark a
  correct STREAM result ✖ impossible. The controller number is now part of the channel. (From 0.5.0.)
- **The same CPU setting was reported twice** (boost off, power-saving EPP, frequency caps): once by the
  pre-flight check and once by the CPU rules. Runs with a pre-flight check now report them once. (From 0.6.0.)
- **Cross-check findings repeated their whole verdict as "Measured"** and listed every source with its trust
  text as evidence. The evidence is now just each tool's number.
- **`--skip` with a misspelled component** (e.g. `--skip nett`) was silently ignored; it's an error now, like
  `--only`.
- **A bug in the final analysis lost the run's reports.** The measurements are now written anyway, with a hint
  to run `--reanalyse` once the bug is fixed.
- **A write error on `samples.csv`** (e.g. a full disk) silently stopped the sensor sampler. It now keeps
  sampling in memory and reports the problem as a finding.
- **The netem last-chance cleanup** didn't check whether the delay was really removed from `lo`. If it's
  still there, the run now warns and prints the command to remove it.
- **STREAM's array size in the settings was the planned one.** When free RAM was short and the arrays
  shrank, the run was still compared as if they hadn't. The size actually used is recorded now. (From 0.4.1.)
- **Cross-checks** didn't leave out the phase-boundary (`mixed`) rows, unlike the throttle rules.
- **Reanalysis moved the memory sweep rows below STREAM**, so the results table order changed.
- **The drive-consent write estimate** left out the sequential write amount when it's larger than the test
  file (quick runs loop a 1 GiB file to 8 GiB).
- **History and cool-down medians** took the upper middle value for an even number of runs.

### Measured, not changed
- **Incremental sensor statistics and a cached comparison** (review items) aren't needed: a live report write
  takes ~2 ms. Recorded in every run's `meta.telemetry.report_writes`.
- **Subprocess audit:** no `shell=True`, `os.system` or `os.popen` anywhere; every command is an argument list.
  A test keeps it that way.

## [0.6.0] - 2026-11-30

Review batch 2, measurement method. Shaped by the four full runs of 2026-11-29: almost every result repeated
within 0.5% between runs, FurMark's FPS halved with identical recorded settings, and phases started up to 20 °C
above idle because of the test before them.

### Added
- **Pre-flight check** (`suite/preflight.py`). Read-only, 5 s, before the run folder is created. It records
  background CPU / drive / GPU activity with the busiest processes (grouped by name), power settings (driver,
  governor, EPP, boost, frequency caps, power profile), CPU vulnerability mitigations (counts, plus only the
  `mitigations=` boot option, since the rest of the kernel command line holds disk IDs) and memory / swap state.
  A busy or power-saving PC gets a warning in the terminal and the report (**Before the run**); the run never
  waits or stops for it.
- **Cool-down gate** before each sustained test (`settle_<phase>` phases): wait until the CPU (and GPU) are
  within 3 °C of the idle baseline, at most 180 s (60 s quick). If the cap is reached, an info finding says how
  warm the test started.
- **Start temperatures** on every phase (`extra.start_temps`). A phase that started more than 8 °C warmer or colder
  than last time gets a note in the comparison.
- **Spread (±) on results** (`suite/stats.py`, `spread` on each result), from data the run already collects:
  - sysbench CPU per-second rates (`--report-interval=1`, second 1 left out as warm-up);
  - stress-ng's 10 s chunks;
  - the drive's per-second rate from kernel diskstats for every fio job (first 2 s left out);
  - STREAM's repetitions (`stream_lite.c` now prints best, average, slowest and SD).

  A spread above 5% marks a result low confidence ("unstable"), except for sustained tests and drive writes,
  where a falling rate is what's being measured.
- **Your usual range.** With 3 or more earlier comparable runs (same mode and recorded settings; up to 5), each
  result shows its range in the "vs last run" column. A value more than 2% outside it (or 3x its own spread)
  becomes an info finding.
- **`--repeat N`** (1-5, default 1): repeat sysbench CPU, 7-Zip, y-cruncher, STREAM, fio reads and clpeak, and
  report the median and the spread of the repeats. Recorded in the settings only when N > 1, so default runs still
  compare with older ones.
- **Extent check** after each sequential write: `filefrag -v` on the test file records extents and flags. Compressed
  (`encoded`) extents mark the throughput low confidence. `filefrag` (e2fsprogs) is a new optional tool. On the test
  PC's btrfs `compress=zstd:3` home drive, fio's data was stored uncompressed (806 extents, none encoded).
- Run plan: a **method** section (order, cool-down, repeat, unstable threshold); fio read ramp-up.
- A units legend in the reports.

### Changed
- **Phase order:** short tests first, sustained last. idle → CPU single/multi → memory → storage → GPU
  graphics/compute → network → cool down → CPU sustained → cool down → GPU sustained → cooldown.
- **FurMark runs fullscreen.** As a window it got whatever size Hyprland tiled it to (1261x688, then 1261x1390,
  both asked for 2560x1440), halving the FPS with no recorded change. The size FurMark reports is now a setting
  (`render_size`), as are the sizes glmark2 and GravityMark report. `--reanalyse` reads them from the raw output
  of older runs, so the 2026-11-29 FurMark runs at different sizes are no longer compared.
- **fio reads** use `--ramp_time=2`. Read results show "≠ settings" once against 0.5.0 runs.
- **Comparisons** check settings both ways: a run with `--repeat` is never compared with one without it.
- Units: link speeds are `Mbit/s` everywhere (were partly `Mb/s`); fio sizes in the run plan show as GiB.

### Not changed, on purpose
- **No CPU pinning.** Single-thread sysbench repeated within 0.1% across four runs without it.
- **No default repeats.** They would add ~11 min to a full run for results that already repeat within 0.5%;
  `--repeat` is there when you want them.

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
| Run with RAM at its rated speed (EXPO on), with the comparison showing the gain | 4 | ✅ runs `2026-12-01_234623` / `_235234`: 2x16 GiB DDR5 at 6000 MT/s, "below rated speed" gone, theoretical peak 76.8 → 96 GB/s, STREAM Triad 38.6 → 46.6 GB/s (+20.6% "vs last run" since 0.8.0-1) |
| Local network phase in a full run, with ethtool installed | 2, 7 | ✅ 0.8.0 runs `2026-12-01_224636` and `_225130`: every step `ok`, netem 20 / 50 ms measured at 20.02 / 50.02 ms and removed after each; NIC self-test not supported by these drivers |
| Consent prompt on a terminal: each disruptive test asked separately, declining works, `lo` is clean afterwards (incl. Ctrl+C during the latency test) | 7 | Partly: declining verified on 0.8.0 (run `2026-12-01_164215`: asked once, latency test `skipped`, NIC self-test listed as not supported, nothing left on `lo`). ⏳ Ctrl+C during the latency test (`2026-12-02_063938` / `_064314` ran without sudo, so netem never started). On this PC only the latency test can be offered: the r8169 / mt7921e drivers have no `ethtool -t`. |
| Network phase (`--iperf`) tested against a real server | 2 | ✅ verified on 0.3.1 (gigabit, wired) |
| Required-tool decline path (exit 1, nothing written) re-tested on the current version | 6 | ✅ 0.8.0, also enforced by `tests/test_abort.py` |
| FurMark fullscreen renders at the monitor's size (2560x1440) and exits by itself | 1, 4 | ✅ 2026-12-01 run: render size 2560x1440, 166 FPS avg, exited after 300 s |
| No temporary files left in /tmp or on any tested drive after a run, including after Ctrl+C | 6 | ✅ normal exit, Ctrl+C, SIGHUP (0.8.0); real terminal close on 0.8.0-1 (`2026-12-02_064511`); after SIGKILL the next run cleans up |

Not required for 1.0, but known to be untested: NVIDIA and Intel GPU paths (nvidia-smi, intel_gpu_top), and
distros other than Arch.
