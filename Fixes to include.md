1. Measurement Accuracy & Thermal Hygiene

    [ ] Reorder phases in main() to run cool-silicon tests before heat soaks: Run idle → cpu_single / cpu_multi → mem → disk → gpu_graphics / gpu_compute → net → cpu_sustained → gpu_sustained → cooldown. Right now cpu_sustained heats the package right before mem, and net lets the GPU cool down before cooldown even starts timing recovery.

    [ ] Add a thermal settle gate between sustained phases: Wait briefly (or until CPU/GPU drops near idle baseline) between cpu_sustained and gpu_sustained—and before any future Level 4 latency sweeps—so residual case heat does not skew the next phase.

    [ ] Add a pre-flight environment audit before idle: Capture active CPU governor/EPP, background CPU/disk noise, active security mitigations, and memory profile state up front so noisy or misconfigured runs are flagged immediately.

    [ ] Always record phase settings at capture time: Eliminate hardcoded fallback values in reanalyse() (like 20 if quick else 60 for cooldown) so ≠ settings comparisons never rely on version-dependent defaults.   
    CHANGELOG.md+ 1

2. Runtime & Reporting Efficiency

    [ ] Incrementalize per-phase sensor aggregation: build() currently snapshots the entire samples list and recomputes throttle.sensor_stats(phases, samples, sampler.columns) across all completed phases on every live report write. Cache each phase's stats once the phase closes instead of rescanning thousands of 1 Hz rows on every update.

    [ ] Cache compare(prev, phases) for finished phases: Only diff newly completed phases inside write_reports() rather than re-comparing the entire run history after every phase.

    [ ] Stop full-snapshot copies inside idle_phase(): Replace the while time.monotonic() < end: time.sleep(0.5) loop with a single interruptible wait, and pass only the idle / cooldown sample slice into summarise() instead of copying the full sampler.snapshot().

    [ ] Key compiled C caches by source hash and build flags: Hash vendor/stream_lite.c (and future microbenchmarks) plus compiler flags in ~/.cache/sysbench-suite/ so source updates or CPU migrations never silently reuse a stale binary.

    [ ] Keep microbenchmark telemetry out of samples.csv: Reserve samples.csv strictly for continuous 1 Hz thermal/clock/power polling; store high-rate distributions (percentiles, PMU counters, cache/latency sweeps) in phase.extra or per-phase files under raw/.   
    CHANGELOG.md+ 1

3. Architecture & Code Cleanliness (Prep for Level 3/4)

    [ ] Move _reparse() and _reparse_net() out of hwbench.py: Extract the ~160 lines of legacy tool reparsing into per-module reparse(phase, raw_dir, specs) hooks inside suite/bench/, and add a schema_version field to meta in report.json to keep hwbench.py purely orchestration.

    [ ] Decouple setup_consent() from net: Turn DISRUPTIVE into a component-agnostic consent registry with risk classes (disruptive, high_wear, high_load) and human-readable display labels so future tests (like pSLC cache exhaustion) plug in cleanly and setup_sudo() stops printing raw keys (nic_selftest, netem) in the prompt.

    [ ] Fix file-handle leaks and minor cleanup in hwbench.py: Replace bare open(...).read() and json.load(open(path)) calls in _reparse(), _raw_result(), and reanalyse() with with open(...) context managers, remove the duplicate import json inside reanalyse(), and replace the inline # noqa: E731 lambdas (raw, res_s) with small named functions.

    [ ] Make the sudo keepalive thread cleanly stoppable: Drive keepalive() in setup_sudo() with a threading.Event cleared in finally rather than an infinite while True daemon loop.

    [ ] Drive summary color from finding severity, not verdict text: Replace v.startswith("Throttling") and "warning" in v in main() with a check on the highest severity present in state["findings"] so rewording the verdict string cannot break terminal coloring.   
    hwbench.py

4. Pre-1.0 Polish & Verification

    [ ] Sync runtime estimates in CLI help and docstrings: Update ~20-30 min / ~8-10 min in hwbench.py's docstring and --quick help string to match the actual ~45-60 min / ~10 min full and quick run times documented in CHANGELOG.md.

    [ ] Verify zero-write abort paths: Re-test declining a required tool and hitting Ctrl+C during install prompts to confirm exit code 1 / 130 with nothing written to disk (including no __pycache__).

    [ ] Verify Ctrl+C cleanup under disruptive tests: Interrupt a run mid-tc netem and mid-fio to confirm cleanup.register_undo restores lo with no leftover netem qdisc and deletes all .hwbench-fio-* scratch directories.

    [ ] Close the remaining 1.0 hardware checks: Run a full local network phase with ethtool installed and a full comparison run with EXPO enabled to validate the rated-speed RAM check and diff output end to end.   
    CHANGELOG.md+ 1

5. Statistical validity & measurement methodology
- [ ] Separate warm-up from measured execution: Exclude initialization, shader compilation, memory allocation and other startup overhead from steady-state measurements.
- [ ] Implement configurable benchmark repetitions: Allow repeated measurements rather than relying on a single execution.
- [ ] Report measurement variability: Include median, standard deviation, coefficient of variation and confidence intervals where statistically appropriate.
- [ ] Detect unstable measurements: Flag results with excessive run-to-run variance rather than presenting them as authoritative.
- [ ] Control CPU affinity: Support deliberate core selection and prevent unintended migration during latency-sensitive workloads.
- [ ] Account for heterogeneous CPU architectures: Distinguish performance cores, efficiency cores, SMT siblings and separate cache domains.
- [ ] Control memory placement: Account for NUMA locality, page faults and first-touch allocation.
- [ ] Standardize units: Explicitly distinguish MB/s from MiB/s, GB/s from GiB/s and latency from throughput.
- [ ] Distinguish cold-cache and warm-cache measurements: Never silently compare results collected under different cache conditions.
- [ ] Detect measurement interference: Identify when telemetry collection, report generation or background processes materially affect benchmark results.
6. Telemetry integrity
- [ ] Use monotonic timestamps for elapsed measurements: Reserve wall-clock timestamps for human-readable reporting.
- [ ] Detect missing and delayed samples: Report sampling gaps and actual sampling intervals.
- [ ] Distinguish unavailable readings from zero: Missing sensor values must never become valid zero measurements.
- [ ] Normalize sensor identities: Prevent incorrect associations between devices with similar sensor names.
- [ ] Validate sensor plausibility: Flag impossible temperatures, frequencies, power readings and counter values.
- [ ] Handle hardware counter rollover: Correctly process cumulative counters that wrap or reset.
- [ ] Measure telemetry overhead: Quantify the sampler's CPU, memory and I/O consumption.
- [ ] Synchronize phase boundaries with telemetry: Ensure samples are attributed to the correct workload.
- [ ] Distinguish measured and inferred metrics: Clearly identify estimated power, utilization and throttling conclusions.
7. Execution reliability & fault isolation
- [ ] Implement per-tool execution timeouts: Prevent malfunctioning benchmark tools from indefinitely blocking the suite.
- [ ] Terminate entire subprocess groups: Ensure child processes cannot survive cancellation.
- [ ] Handle SIGTERM and SIGHUP: Extend cleanup beyond ordinary Ctrl+C interruption.
- [ ] Isolate individual benchmark failures: A failed GPU test should not invalidate otherwise successful CPU or storage measurements.
- [ ] Introduce explicit phase states: Pending, running, completed, failed, skipped, unsupported and interrupted.
- [ ] Implement concurrent-run protection: Prevent multiple hwbench instances from contaminating each other's results.
- [ ] Check available disk space: Validate scratch-space and report-storage requirements before execution.
- [ ] Write reports atomically: Prevent interrupted writes from corrupting the latest valid report.
- [ ] Preserve incomplete benchmark results: Make interrupted runs inspectable and distinguish them from completed runs.
- [ ] Verify cleanup after abnormal termination: Provide a recovery mechanism for stale scratch files or recoverable system modifications after an uncatchable termination.
8. Hardware compatibility & discovery
- [ ] Detect virtualized environments: Distinguish bare metal, virtual machines, containers and WSL.
- [ ] Detect resource restrictions: Account for cgroups, CPU quotas, CPU sets and memory limits.
- [ ] Handle multiple GPUs correctly: Associate workloads, telemetry and results with the correct physical device.
- [ ] Handle multiple storage devices correctly: Prevent accidentally benchmarking the wrong disk or filesystem.
- [ ] Detect storage abstraction layers: Account for RAID, LVM, encryption, ZFS and Btrfs.
- [ ] Detect CPU topology accurately: Physical cores, logical processors, sockets, NUMA nodes and cache domains.
- [ ] Validate instruction-set availability: Check actual runtime support rather than relying solely on processor model names.
- [ ] Implement capability-based test selection: Avoid assuming hardware from a particular vendor supports every benchmark.
- [ ] Detect battery-powered execution: Flag laptop power restrictions and AC adapter state.
- [ ] Gracefully degrade when sensors are inaccessible: Continue supported measurements without fabricating missing data.
9. Diagnostic correctness
This deserves its own section because incorrect conclusions are arguably worse than missing conclusions.
- [ ] Separate observations from diagnoses: A clock reduction is an observation; thermal throttling is a possible explanation.
- [ ] Introduce diagnostic confidence levels: Confirmed, probable, possible and inconclusive.
- [ ] Require corroborating evidence: Avoid assigning causes based on a single metric.
- [ ] Support multiple competing explanations: Distinguish between thermal limits, power limits, workload behavior and configuration issues.
- [ ] Prevent false-positive throttling findings: Normal boost behavior should not automatically be classified as degradation.
- [ ] Validate expected-performance baselines: Account for hardware variants, power limits and benchmark settings.
- [ ] Reject incompatible historical comparisons: Different tool versions, workload parameters or environments may invalidate comparisons.
- [ ] Attach evidence to every finding: Include supporting metrics, thresholds and relevant timestamps.
- [ ] Version diagnostic rules: Allow historical reports to identify which analytical logic produced their conclusions.
- [ ] Test diagnostic rules against synthetic datasets: Deliberately construct normal, degraded, ambiguous and contradictory telemetry scenarios.
10. Security & privilege management
Considering hwbench executes external programs and sometimes requires elevated privileges, I would take this category seriously.
- [ ] Minimize privileged execution: Elevate only the operations that actually require it.
- [ ] Audit subprocess argument handling: Avoid unsafe shell interpolation and command injection.
- [ ] Validate executable resolution: Prevent unintended execution through untrusted PATH entries.
- [ ] Secure compiled binary caches: Verify ownership, permissions and cache integrity before executing cached binaries.
- [ ] Secure temporary files and directories: Prevent symlink attacks, predictable filename collisions and unsafe permissions.
- [ ] Validate imported reports: Treat external JSON and raw benchmark files as untrusted input.
- [ ] Escape HTML report content: Prevent script injection through hardware names, tool output or imported metadata.
- [ ] Audit automatic dependency installation: Clearly disclose packages, commands and required privileges.
- [ ] Redact sensitive hardware information: Provide optional sanitization of serial numbers, MAC addresses, IP addresses and hostnames.
- [ ] Restore original system state: Preserve preexisting network and system configuration instead of assuming defaults.
11. Automated testing & regression prevention
- [ ] Unit tests for every benchmark parser.
- [ ] Unit tests for diagnostic rules.
- [ ] Unit tests for unit conversions.
- [ ] Unit tests for hardware discovery.
- [ ] Golden-file tests for report generation.
- [ ] Historical report compatibility tests.
- [ ] Mocked subprocess failure tests.
- [ ] Cancellation and cleanup integration tests.
- [ ] Incremental versus full reanalysis equivalence tests.
- [ ] Malformed and truncated tool-output tests.
- [ ] Continuous integration for non-hardware-dependent tests.
- [ ] Maintain a corpus of real benchmark reports across hardware configurations.
- [ ] Track hwbench's own runtime and memory consumption across releases.
12. Reproducibility & provenance
- [ ] Record hwbench version and Git commit.
- [ ] Record benchmark dependency versions.
- [ ] Record kernel version and boot parameters.
- [ ] Record CPU microcode version.
- [ ] Record GPU driver and runtime versions.
- [ ] Record BIOS/UEFI version.
- [ ] Record compiler versions and build flags.
- [ ] Record exact benchmark commands and arguments.
- [ ] Record relevant environment variables.
- [ ] Record benchmark configuration hashes.
- [ ] Record diagnostic rule versions.
- [ ] Generate report integrity checksums.
- [ ] Provide a reproducible benchmark configuration export.


Definition of done
Before expanding the benchmark pool, I'd require:
- Repeatable measurements under equivalent conditions.
- Identical analytical results from live reporting and offline reanalysis.
- No orphaned processes, temporary files or network modifications after cancellation.
- Explicitly recorded benchmark settings.
- Backward-compatible report parsing.
- Reporting overhead that does not materially interfere with benchmark results.
- Clean integration points for future benchmark modules.


# Feedback from Claude

Real issues

1. A full run writes about 500 GB to your SSDs. The sequential write is --time_based for 90 s, so fio keeps looping over the 16 GiB file for the whole 90 seconds. In your own 213735 run, nvme0 wrote about 3 GB/s × 90 s, plus about 43 GB of random writes. With nvme1 added, that's around 500 GB per run, and you did several full runs yesterday. A 990 PRO can take it, but it's a hidden cost, and it doesn't fit the "clean and safe" goal. Possible fixes:

Size-bound the sequential write: one or two passes over the file (--loops=2, no --time_based).
Or print the expected GB written next to the consent questions.

2. On a full run it writes to every drive without asking. /run is excluded, so USB drives auto-mounted there are safe. But anything mounted under /mnt or /media (an external SSD, a backup drive, a USB stick) gets a 16 GiB file plus hundreds of GB of writes. Every drive has a writable mount, and none of them asks first. Treat "write to drives other than the one in --disk-path" the same way you treat the disruptive network tests: list the drives and ask once at the start.

3. The btrfs numbers may not be measuring what you think. nvme1 uses btrfs with compress=zstd:3. On compressed btrfs, O_DIRECT can quietly fall back to buffered I/O, which lets the page cache back in. Then the "2× RAM" reasoning matters, but you have 32 GB of RAM and the file is capped at 16 GiB, so the file is smaller than RAM. I'd confirm this before trusting the nvme1 read numbers. The clean fix is chattr +m (no compression) on the .hwbench-fio-* directory before fio creates the file. Also, the comment in plan.py says 2× RAM keeps the page cache from hiding results, but with --direct=1 the page cache isn't involved at all, so the stated reason doesn't hold.

4. --yes installs AUR packages without review. _aur_install runs yay -S --noconfirm. That runs PKGBUILDs nobody looked at, with your user's rights, before anything gets sudo. For a tool written by someone with a pentester mindset, that's the first thing a reviewer will point out. Keep --yes for pacman only, and require a separate flag like --yes-aur.

5. --iperf is silently ignored when --skip is also given (hwbench.py:85). I ran it: --only cpu --skip mem --iperf 1.2.3.4 gives ['cpu'], so the server test is quietly dropped. The condition should be "net wasn't explicitly skipped," not "no --skip at all."

6. Memory channels are hardcoded to min(DIMMs, 2) (specs.py:133). That's right on AM5 or LGA1700, but wrong on Threadripper, Xeon or any server board. There, a correct STREAM result gets flagged ✖ "physically impossible," the exact opposite of goal #4 in your changelog. Either detect the platform or label the ceiling as "assumes dual-channel desktop."

Smaller things
Results are committed to the repo. That's six runs with your hostname, LAN IPs (192.168.4.x) and a full hardware inventory. It's low sensitivity, but there's no .gitignore, so the next push will add more. Move one sample run to examples/ and ignore results/.
No tests. The parsers (parse_ethtool, parse_furmark, clpeak 1.x/3.x, _rated_from_part) are pure functions with real raw output sitting in results/*/raw/. That's a free fixture set. Half the changelog entries are parser fixes that a regression test would have caught.
No LICENSE. Without one, nobody else can legally use the code.
The HTML report uses innerHTML to insert chart titles and tooltips built from report data (GPU names and similar). It's local data, so the risk is low, but the Python side escapes everything carefully and the JS side doesn't.
Undo for netem: the undo is registered after tc qdisc add succeeds, and the undo lambda reports "reverted" even if tc del failed. Your final check in the finally block covers both cases, so this is only a cleanliness issue.
The docstring and the README disagree on run time (20–30 min vs. 45–60 min).

## About the writes
Ten full runs use about half a percent of the NV2's rated life. You won't notice that, but it's wear spent on nothing. The NV2 also has the cheaper NAND of the two, so it's the drive that matters more here.

The catch is that the big write exists for a reason. To see the SLC cache run out, you have to write more than the cache holds. On an NV2 that's mostly empty, the dynamic SLC cache can hold more than 16 GiB, so the 16 GiB file alone wouldn't show the drop. The 90 seconds of looping writes is what reveals it. So "just write less" quietly removes the test.

A better fix is to stop writing once you've seen what you need:

Default: a size-bound sequential write (one pass over the file). That's 16 GB instead of about 275 GB, and it still gives you a real peak write speed.
SLC test, opt-in (e.g. --slc-test, asked at the start like the network tests): run fio with --status-interval=1, watch throughput, and kill fio about 10 seconds after it drops below roughly 50% of its peak. You get the exhaustion point (and you can report "cache ≈ X GB") without the extra minute of steady-state writes after it.
Random write: make it size-bound too (e.g. --io_size=4G) instead of 30 seconds. On the NV2 that cuts it from about 43 GB to 4 GB.

Together that brings a normal full run down to roughly 20–40 GB across both drives. It also gives you a new number for the report, the drive's SLC cache size, which most benchmark tools don't show.

