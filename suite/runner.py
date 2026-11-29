"""Phase orchestration: tool execution, phase bookkeeping, live status, background writers."""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import cleanup
from .util import CmdResult, status_line, end_status_line, info, warn, dim, green, yellow, red


@dataclass
class Phase:
    name: str
    component: str
    title: str
    status: str = "running"         # running | ok | partial | failed | skipped | interrupted
    t_start: float = 0.0
    t_end: float | None = None
    results: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)
    post: list = field(default_factory=list)   # callables run after background monitors stop
    _failures: int = 0

    def add(self, metric: str, value, unit: str, tool: str, better: str = "higher") -> None:
        if value is None:
            return
        self.results.append({"metric": metric, "value": round(float(value), 3), "unit": unit,
                             "tool": tool, "better": better})

    def note(self, msg: str) -> None:
        self.notes.append(msg)

    def fail(self, tool: str, reason: str) -> None:
        self._failures += 1
        self.notes.append(f"{tool} failed: {reason}")
        warn(f"{self.title}: {tool} failed - {reason}")

    def as_dict(self) -> dict:
        return {"name": self.name, "component": self.component, "title": self.title,
                "status": self.status, "t_start": self.t_start, "t_end": self.t_end,
                "results": self.results, "notes": self.notes, "extra": self.extra}


class Context:
    def __init__(self, args, tools, hw, sampler, work_dir, raw_dir, on_change):
        self.args = args
        self.tools = tools
        self.hw = hw
        self.sampler = sampler
        self.work_dir = work_dir
        self.raw_dir = raw_dir
        self.phases: list[Phase] = []
        self.sudo = False
        self.interrupted = False
        self._on_change = on_change
        self._status_stop = threading.Event()
        self._current: Phase | None = None
        self._bg: list[tuple[subprocess.Popen, str]] = []

    # ------------------------------------------------------------ durations
    def dur(self, quick: float, full: float) -> float:
        return quick if self.args.quick else full

    # ------------------------------------------------------------ phases
    @contextmanager
    def phase(self, name: str, component: str, title: str):
        ph = Phase(name, component, title, t_start=self.sampler.now())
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
            end_status_line()
            mark = {"ok": green("ok"), "partial": yellow("partial"), "failed": red("failed"),
                    "skipped": dim("skipped"), "interrupted": red("interrupted")}.get(ph.status, ph.status)
            summary = ", ".join(f"{r['tool']} {r['metric']}={r['value']:g} {r['unit']}"
                                for r in ph.results[:4])
            print(f"   -> {mark} {dim(summary)}", flush=True)
            self._on_change()

    def skipped_phase(self, name: str, component: str, title: str, reason: str) -> None:
        ph = Phase(name, component, title, status="skipped", t_start=self.sampler.now(),
                   t_end=self.sampler.now(), notes=[reason])
        self.phases.append(ph)
        info(f"{title}: {dim('skipped - ' + reason)}")
        self._on_change()

    # ------------------------------------------------------------ execution
    def exec(self, cmd: list[str], timeout: float, cwd: str | None = None,
             env: dict | None = None, raw_name: str | None = None) -> CmdResult:
        """Run a tool in its own process group (so cleanup can kill it), capture output,
        and save it to raw/<raw_name>.txt."""
        full_env = os.environ.copy()
        if env:
            full_env.update(env)
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 stdin=subprocess.DEVNULL, text=True, errors="replace",
                                 cwd=cwd or self.work_dir, env=full_env, start_new_session=True)
        except OSError as e:
            return CmdResult(cmd, -1, "", "", error=str(e))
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
            raise
        finally:
            cleanup.stop_proc(p)
        res = CmdResult(cmd, p.returncode, out or "", err or "", timed_out=timed_out)
        if raw_name:
            self.save_raw(raw_name, res)
        return res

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

    def background(self, cmd: list[str], raw_name: str) -> subprocess.Popen | None:
        """Start a monitor (turbostat, nvidia-smi ...) for the duration of the current phase."""
        path = os.path.join(self.raw_dir, f"{raw_name}.txt")
        try:
            f = open(path, "a")
            p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 cwd=self.work_dir, start_new_session=True)
        except OSError as e:
            warn(f"could not start {cmd[0]}: {e}")
            return None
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
                bits = [f"[{el:5.0f}s] {ph.title}"]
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
            try:
                self._write()
            except Exception as e:  # never let reporting kill the run
                warn(f"report write failed: {e}")

    def stop(self) -> None:
        self._stop.set()
        self._ev.set()
        self._t.join(timeout=10)
        self.flush()
