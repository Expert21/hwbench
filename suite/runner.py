"""Phase orchestration: tool execution, phase bookkeeping, live status, background writers."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import cleanup
from . import stats
from .util import CmdResult, status_line, end_status_line, info, warn, dim, green, yellow, red


@dataclass
class Phase:
    name: str
    component: str
    title: str
    # pending (planned, not started; live reports only) | running | ok | partial | failed |
    # skipped (left out by choice or circumstance) | unsupported (hardware / tool can't) | interrupted
    status: str = "running"
    t_start: float = 0.0
    t_end: float | None = None
    results: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)
    post: list = field(default_factory=list)   # callables run after background monitors stop
    failed_tools: list = field(default_factory=list)
    _failures: int = 0

    def add(self, metric: str, value, unit: str, tool: str, better: str = "higher",
            confidence: str | None = None, why: str | None = None, spread: dict | None = None,
            flag_unstable: bool = True) -> None:
        """spread: from stats.spread(); above UNSTABLE_CV the result is marked low confidence, unless
        flag_unstable is False (sustained tests, where a falling rate is the thing being measured)."""
        if value is None:
            return
        if flag_unstable and stats.unstable(spread):
            confidence = "low"
            why = (why + "; " if why else "") + f"unstable: CV {spread['cv_pct']:.1f}% over {spread['n']} samples"
        # never let a second result silently replace / shadow an earlier one
        base, n = metric, 2
        while any(r["tool"] == tool and r["metric"] == metric for r in self.results):
            metric = f"{base} #{n}"
            n += 1
        if metric != base:
            warn(f"{self.title}: duplicate result {tool} '{base}' kept as '{metric}'")
        r = {"metric": metric, "value": round(float(value), 3), "unit": unit, "tool": tool, "better": better}
        if confidence:
            r["confidence"] = confidence
        if why:
            r["why"] = why
        if spread:
            r["spread"] = spread
        self.results.append(r)

    def set_spread(self, metric: str, tool: str, spread: dict | None, flag_unstable: bool = True,
                   source: str | None = None) -> None:
        """Attach a spread to a result added earlier (when the data only exists after the phase)."""
        r = next((r for r in self.results if r["tool"] == tool and r["metric"] == metric), None)
        if not r or not spread:
            return
        if source:
            spread = {**spread, "source": source}
        r["spread"] = spread
        if flag_unstable and stats.unstable(spread):
            r["confidence"] = "low"
            r["why"] = (r["why"] + "; " if r.get("why") else "") + \
                f"unstable: CV {spread['cv_pct']:.1f}% over {spread['n']} samples"

    def note(self, msg: str) -> None:
        self.notes.append(msg)

    def fail(self, tool: str, reason: str) -> None:
        self._failures += 1
        self.failed_tools.append({"tool": tool, "reason": reason})
        self.notes.append(f"{tool} failed: {reason}")
        warn(f"{self.title}: {tool} failed - {reason}")

    def as_dict(self) -> dict:
        return {"name": self.name, "component": self.component, "title": self.title,
                "status": self.status, "t_start": self.t_start, "t_end": self.t_end,
                "results": self.results, "notes": self.notes, "extra": self.extra,
                "failed_tools": self.failed_tools}


class Context:
    def __init__(self, args, tools, hw, sampler, work_dir, raw_dir, on_change):
        self.consent: dict = {}
        self.args = args
        self.tools = tools
        self.hw = hw
        self.sampler = sampler
        self.work_dir = work_dir
        self.raw_dir = raw_dir
        self.phases: list[Phase] = []
        self.sudo = False
        self.sudo_why = None
        self.activity: str | None = None   # what the current phase is doing right now (live status line only)
        self.interrupted = False
        self._on_change = on_change
        self._status_stop = threading.Event()
        self._current: Phase | None = None
        self._bg: list[tuple[subprocess.Popen, str]] = []
        self.plan: dict = {}
        # coverage ledger: tool key -> {"attempts", "ok", "phases", "skipped"}
        self.ledger: dict[str, dict] = {}
        self._paths: dict[str, str] | None = None

    # ------------------------------------------------------------ coverage ledger
    def _tool_for(self, cmd: list[str]) -> str | None:
        if self._paths is None:
            self._paths = {}
            for t in self.tools:
                if t.path:
                    self._paths[os.path.realpath(t.path)] = t.key
        args = cmd[2:] if cmd[:2] == ["sudo", "-n"] else cmd
        return self._paths.get(os.path.realpath(args[0])) if args else None

    def _entry(self, key: str) -> dict:
        return self.ledger.setdefault(key, {"attempts": 0, "ok": 0, "phases": [], "skipped": []})

    def record_tool(self, key: str | None, ok: bool | None) -> None:
        if not key:
            return
        e = self._entry(key)
        e["attempts"] += 1
        if ok:
            e["ok"] += 1
        ph = self._current.name if self._current else None
        if ph and ph not in e["phases"]:
            e["phases"].append(ph)

    def skip_tool(self, key: str, reason: str) -> None:
        """Record that an installed tool was deliberately not run (and why)."""
        e = self._entry(key)
        ph = self._current.name if self._current else None
        e["skipped"].append(f"{ph}: {reason}" if ph else reason)

    # ------------------------------------------------------------ durations
    def dur(self, quick: float, full: float) -> float:
        return quick if self.args.quick else full

    # ------------------------------------------------------------ phases
    def doing(self, what: str | None) -> None:
        """Name the step a long phase is on, for the live status line (phases with several sub-tests)."""
        self.activity = what

    @contextmanager
    def phase(self, name: str, component: str, title: str):
        self.activity = None
        name = self._unique_name(name)
        ph = Phase(name, component, title, t_start=self.sampler.now())
        # temperatures at the start, so a phase that started warm is never compared silently with a cold one
        latest = dict(self.sampler.latest or {})
        temps = {k: latest[k] for k in latest
                 if (k in ("cpu_temp", "gpu0_edge") or k.endswith("_temp") and k.startswith("nvme"))
                 and isinstance(latest[k], (int, float))}
        if temps:
            ph.extra["start_temps"] = temps
        self.phases.append(ph)
        self._current = ph
        self.sampler.set_phase(name)
        info(f"{title}")
        try:
            yield ph
            if ph.status == "running":
                if ph._failures and ph.results:
                    ph.status = "partial"
                elif ph._failures:
                    ph.status = "failed"
                elif not ph.results and not ph.extra.get("no_results_expected"):
                    ph.status = "skipped" if not ph.notes else "failed"
                else:
                    ph.status = "ok"
        except KeyboardInterrupt:
            ph.status = "interrupted"
            ph.note("interrupted by user")
            self.interrupted = True
            raise
        except Exception as e:
            ph.status = "partial" if ph.results else "failed"
            ph.note(f"internal error: {type(e).__name__}: {e}")
            raise
        finally:
            for p, _ in list(self._bg):
                cleanup.stop_proc(p)
            self._bg.clear()
            for fn in ph.post:
                try:
                    fn()
                except Exception as e:
                    ph.note(f"post-processing error: {e}")
            ph.t_end = self.sampler.now()
            self.sampler.set_phase("-")
            self._current = None
            self.activity = None
            end_status_line()
            mark = {"ok": green("ok"), "partial": yellow("partial"), "failed": red("failed"),
                    "skipped": dim("skipped"), "unsupported": dim("unsupported"), "interrupted": red("interrupted")}.get(ph.status, ph.status)
            summary = ", ".join(f"{r['tool']} {r['metric']}={r['value']:g} {r['unit']}"
                                for r in ph.results[:4])
            print(f"   -> {mark} {dim(summary)}", flush=True)
            self._on_change()

    def _unique_name(self, name: str) -> str:
        base, n = name, 2
        while any(p.name == name for p in self.phases):
            name = f"{base}_{n}"
            n += 1
        if name != base:
            warn(f"phase name {base!r} already used; recording as {name!r}")
        return name

    def skipped_phase(self, name: str, component: str, title: str, reason: str, kind: str = "skipped") -> None:
        """kind: "skipped" (left out: declined, no space ...) or "unsupported" (no hardware / tool for it)."""
        name = self._unique_name(name)
        ph = Phase(name, component, title, status=kind, t_start=self.sampler.now(),
                   t_end=self.sampler.now(), notes=[reason])
        self.phases.append(ph)
        info(f"{title}: {dim(kind + ' - ' + reason)}")
        self._on_change()

    # ------------------------------------------------------------ execution
    def exec(self, cmd: list[str], timeout: float, cwd: str | None = None,
             env: dict | None = None, raw_name: str | None = None, tool: str | None = None) -> CmdResult:
        """Run a tool in its own process group (so cleanup can kill it), capture output,
        and save it to raw/<raw_name>.txt."""
        full_env = os.environ.copy()
        if env:
            full_env.update(env)
        # `sudo -n` only sees the cached credentials from our terminal (sudo's default tty-scoped
        # timestamp), so sudo commands stay in our session in their own process group, like
        # background(keep_tty=True). Everything else gets a new session.
        sudo = cmd[:1] == ["sudo"]
        group = {"process_group": 0} if sudo else {"start_new_session": True}
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 stdin=subprocess.DEVNULL, text=True, errors="replace",
                                 cwd=cwd or self.work_dir, env=full_env, **group)
        except OSError as e:
            self.record_tool(tool or self._tool_for(cmd), False)
            return CmdResult(cmd, -1, "", "", error=str(e))
        p.hwbench_sudo = sudo
        cleanup.register_proc(p)
        timed_out = False
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            cleanup.stop_proc(p)
            out, err = p.communicate()
        except KeyboardInterrupt:
            cleanup.stop_proc(p)
            for pipe in (p.stdout, p.stderr):   # communicate() never finished, so close them here
                try:
                    pipe.close()
                except OSError:
                    pass
            raise
        finally:
            cleanup.stop_proc(p)
        res = CmdResult(cmd, p.returncode, out or "", err or "", timed_out=timed_out)
        self.record_tool(tool or self._tool_for(cmd), res.ok)
        if raw_name:
            self.save_raw(raw_name, res)
        return res

    def watch(self, cmd: list[str], timeout: float, poll, interval: float = 1.0,
              raw_name: str | None = None, tool: str | None = None) -> tuple[CmdResult, bool]:
        """Run a tool like exec(), calling poll() every `interval` seconds while it runs. When poll()
        returns True the tool is asked to stop (SIGINT, which fio and most benchmarks answer by printing
        their results), and killed if it doesn't within 60 s. Returns (result, stopped_early).

        Output goes to unnamed temp files, not pipes, so a chatty tool can't fill a pipe and block
        while we're busy polling."""
        try:
            out_f, err_f = tempfile.TemporaryFile("w+", errors="replace"), tempfile.TemporaryFile("w+", errors="replace")
            p = subprocess.Popen(cmd, stdout=out_f, stderr=err_f, stdin=subprocess.DEVNULL,
                                 cwd=self.work_dir, start_new_session=True)
        except OSError as e:
            self.record_tool(tool or self._tool_for(cmd), False)
            return CmdResult(cmd, -1, "", "", error=str(e)), False
        cleanup.register_proc(p)
        stopped = timed_out = False
        deadline = time.monotonic() + timeout
        try:
            while p.poll() is None:
                try:
                    p.wait(timeout=interval)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if time.monotonic() > deadline:
                    timed_out = True
                elif not stopped and poll():
                    stopped = True
                else:
                    continue
                try:
                    os.killpg(p.pid, signal.SIGINT)
                    p.wait(timeout=60)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                break
        finally:
            cleanup.stop_proc(p)
            out_f.seek(0)
            err_f.seek(0)
            out, err = out_f.read(), err_f.read()
            out_f.close()
            err_f.close()
        res = CmdResult(cmd, p.returncode, out, err, timed_out=timed_out)
        ok = res.ok or (stopped and bool(out.strip()))   # stopped on purpose = not a failure
        self.record_tool(tool or self._tool_for(cmd), ok)
        if raw_name:
            self.save_raw(raw_name, res)
        return res, stopped

    def save_raw(self, name: str, res: CmdResult | str) -> None:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
        path = os.path.join(self.raw_dir, f"{safe}.txt")
        with open(path, "a") as f:
            if isinstance(res, CmdResult):
                f.write(f"$ {' '.join(res.cmd)}\n# exit={res.returncode} timed_out={res.timed_out}\n")
                f.write(res.stdout)
                if res.stderr:
                    f.write("\n# --- stderr ---\n" + res.stderr)
                f.write("\n\n")
            else:
                f.write(res + "\n")

    def background(self, cmd: list[str], raw_name: str, keep_tty: bool = False,
                   tool: str | None = None) -> subprocess.Popen | None:
        """Start a monitor (turbostat, nvidia-smi ...) for the duration of the current phase.

        keep_tty: stay in our session (own process group) instead of a new session. Needed for
        `sudo -n`, whose cached credentials are tied to the controlling terminal."""
        path = os.path.join(self.raw_dir, f"{raw_name}.txt")
        key = tool or self._tool_for(cmd)
        try:
            group = {"process_group": 0} if keep_tty else {"start_new_session": True}
            with open(path, "a") as f:   # the child keeps its own copy of the handle
                p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     cwd=self.work_dir, **group)
        except OSError as e:
            warn(f"could not start {cmd[0]}: {e}")
            self.record_tool(key, False)
            return None
        p.hwbench_sudo = cmd[:1] == ["sudo"]
        self.record_tool(key, True)
        cleanup.register_proc(p)
        self._bg.append((p, path))
        return p

    # ------------------------------------------------------------ live status
    def start_status(self) -> None:
        def loop():
            while not self._status_stop.wait(1.0):
                ph = self._current
                if not ph:
                    continue
                r = self.sampler.latest
                el = self.sampler.now() - ph.t_start
                bits = [f"[{el:5.0f}s] {ph.title}" + (f": {self.activity}" if self.activity else "")]
                if r.get("cpu_temp") is not None:
                    bits.append(f"CPU {r['cpu_temp']:.0f}°C {r.get('cpu_mhz_avg') or 0:.0f}MHz "
                                f"{r.get('cpu_load') or 0:.0f}%")
                if r.get("gpu0_edge") is not None or r.get("gpu0_junction") is not None:
                    bits.append(f"GPU {r.get('gpu0_junction') or r.get('gpu0_edge'):.0f}°C "
                                f"{r.get('gpu0_sclk') or 0}MHz {r.get('gpu0_power_w') or 0:.0f}W")
                nv = [v for k, v in r.items() if k.endswith("n1_temp") and v is not None]
                if nv:
                    bits.append(f"NVMe {max(nv):.0f}°C")
                status_line(dim(" | ".join(bits)))
        threading.Thread(target=loop, daemon=True, name="status").start()

    def stop_status(self) -> None:
        self._status_stop.set()
        end_status_line()


def guarded(fn, *args):
    """Run one benchmark group; an unexpected bug in it must not abort the whole run."""
    try:
        return fn(*args)
    except KeyboardInterrupt:
        raise
    except Exception as e:
        import traceback
        warn(f"{getattr(fn, '__name__', fn)} hit an internal error and was skipped: {type(e).__name__}: {e}")
        traceback.print_exc()
        return None


class ReportWriter:
    """Rewrites report.md / report.json in the background whenever poked."""

    def __init__(self, write_fn):
        self._write = write_fn
        self._ev = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._t = threading.Thread(target=self._loop, daemon=True, name="report-writer")
        self.n = 0
        self.wall_s = 0.0
        self.cpu_s = 0.0
        self.max_ms = 0.0

    def stats(self) -> dict:
        """How much the live report writing cost (it runs while benchmarks run)."""
        return {"writes": self.n, "avg_ms": round(1000 * self.wall_s / self.n, 1) if self.n else None,
                "max_ms": round(self.max_ms, 1), "cpu_s": round(self.cpu_s, 3)}

    def start(self) -> None:
        self._t.start()

    def poke(self) -> None:
        self._ev.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._ev.wait(timeout=30)   # also refresh periodically
            self._ev.clear()
            self.flush()

    def flush(self) -> None:
        with self._lock:
            w0, c0 = time.monotonic(), time.thread_time()
            try:
                self._write()
            except Exception as e:  # never let reporting kill the run
                warn(f"report write failed: {e}")
            dw = time.monotonic() - w0
            self.n += 1
            self.wall_s += dw
            self.cpu_s += time.thread_time() - c0
            self.max_ms = max(self.max_ms, 1000 * dw)

    def stop(self) -> None:
        self._stop.set()
        self._ev.set()
        self._t.join(timeout=10)
        self.flush()


# ---------------------------------------------------------------- coverage

# result "tool" labels that differ from the registry key
LABEL_TO_KEY = {"STREAM-style": "gcc"}
# tools whose job is inventory / helping another tool, not producing benchmark numbers
HELPERS = {"clinfo", "opencl-mesa"}
# inventory-only tools whose component is a benchmark component
INVENTORY = {"nvme-cli": "drive health via SMART log - used only when smartctl is unavailable"}


def build_coverage(tools: list[dict], phases: list[dict], ledger: dict, components: list[str]) -> list[dict]:
    """One row per benchmark tool: did it run, fail, get skipped (and why), or silently not run?"""
    results, fails, skipped_phases = {}, {}, {}
    for ph in phases:
        if ph.get("status") == "skipped":
            skipped_phases.setdefault(ph["component"], []).append(f"{ph['title']}: {'; '.join(ph.get('notes', []))}")
        for r in ph.get("results", []):
            k = LABEL_TO_KEY.get(r["tool"], r["tool"])
            results.setdefault(k, set()).add(ph["title"])
        for f in ph.get("failed_tools", []):
            k = LABEL_TO_KEY.get(f["tool"], f["tool"])
            fails.setdefault(k, []).append(f"{ph['title']}: {f['reason']}")
    rows = []
    for t in tools:
        comp = t["component"]
        if comp == "specs":
            continue
        key = t["tool"]
        e = ledger.get(key, {})
        if t["status"] != "found":
            status, detail = t["status"], t.get("note") or ""
        elif key in results and key in fails:
            status, detail = "partial", "; ".join(fails[key])
        elif key in results:
            status, detail = "ran", ", ".join(sorted(results[key]))
        elif key in fails:
            status, detail = "failed", "; ".join(fails[key])
        elif e.get("skipped"):
            status, detail = "skipped", "; ".join(e["skipped"])
        elif e.get("attempts"):
            status = "ran" if e.get("ok") else "failed"
            detail = ("used as helper / monitor" if key in HELPERS or e.get("ok") else "every run failed") + \
                (f" ({', '.join(e['phases'])})" if e.get("phases") else "")
        elif key in INVENTORY:
            status, detail = "inventory", INVENTORY[key]
        elif skipped_phases.get(comp):
            status, detail = "skipped", "; ".join(skipped_phases[comp])
        elif comp not in components:
            status, detail = "not-needed", f"{comp} not selected"
        else:
            status, detail = "NOT RUN", "installed but no phase used it (bug - please report)"
        rows.append({"tool": key, "component": comp, "pool": t["pool"], "status": status, "detail": detail})
    return rows
