#!/usr/bin/env python3
"""
Best-effort resource sampler for the Wednesday newsletter run.

Answers two questions about the shared VPS: does the newsletter run create
memory pressure, and does Ordfnatt have room above its container limit?

Started by its own cron line a few minutes before the newsletter
(55 6 * * 3). It is never called by the pipeline and only READS /proc,
/sys/fs/cgroup, `docker inspect` and the newsletter's day log, so a crash or
hang here cannot touch the send. Run it niced, under `timeout`.

Lifecycle: sample until run_newsletter.sh appears, follow it until it exits,
keep sampling --tail-seconds more, then write a summary and stop. If the run
never appears within --wait-minutes, stop and say so. --max-minutes is a hard
cap either way.

Samples (every --interval s; Docker state every --docker-interval s):
  host.csv     MemAvailable, swap used, pswpin/pswpout deltas, CPU %, load
  groups.csv   per group: memory + CPU % for the newsletter process tree,
               the subscriber service and each container (from cgroup v2)
  docker.csv   container restart count, OOMKilled, start time, oom_kill events
  stages.csv   newsletter stage markers ("[3/8] ...") with the time first seen
  summary.txt / summary.json
Only resource counters and the pipeline's own fixed stage names are recorded:
no log lines, addresses or other content.

Stdlib only; runs on the system python3 on purpose (independent of the
newsletter's venv).

Usage:
  monitor_newsletter_resources.py                     # cron mode
  monitor_newsletter_resources.py --wait-minutes 1    # quick manual check
"""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/musemaniac")
CGROUP = Path("/sys/fs/cgroup")
SUBSCRIBER_CGROUP = CGROUP / "system.slice/musemaniac-subscriber.service"
CONTAINERS = ["ordfnatt", "baserow"]
JOB_MARKER = "run_newsletter.sh"
STAGE_RE = re.compile(r"^\[(\d+)/(\d+)\] ([A-Za-z][A-Za-z ]{0,60})\.\.\.\s*$")
END_RE = re.compile(r"^\s*Pipeline complete\s*$")
CLK_TCK = os.sysconf("SC_CLK_TCK")
PAGE_KB = os.sysconf("SC_PAGE_SIZE") // 1024
RETENTION_DAYS = 180


def now():
    return datetime.now(timezone.utc).astimezone()


def iso(dt):
    return dt.isoformat(timespec="seconds")


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def kv_file(path, sep=None):
    out = {}
    for line in read(path).splitlines():
        parts = line.split(sep) if sep else line.split()
        if len(parts) >= 2:
            key = parts[0].rstrip(":")
            try:
                out[key] = int(parts[1])
            except ValueError:
                pass
    return out


# ---------------------------------------------------------------- host

def host_cpu_ticks():
    fields = read("/proc/stat").splitlines()[0].split()[1:]
    vals = [int(x) for x in fields]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)  # idle + iowait
    return sum(vals), idle


def host_snapshot():
    mem = kv_file("/proc/meminfo")
    vm = kv_file("/proc/vmstat")
    total, idle = host_cpu_ticks()
    return {
        "mem_available_kb": mem.get("MemAvailable", 0),
        "mem_total_kb": mem.get("MemTotal", 0),
        "swap_used_kb": mem.get("SwapTotal", 0) - mem.get("SwapFree", 0),
        "pswpin": vm.get("pswpin", 0),
        "pswpout": vm.get("pswpout", 0),
        "cpu_total": total,
        "cpu_idle": idle,
        "load1": float(read("/proc/loadavg", "0").split()[0]),
    }


# ---------------------------------------------------------------- processes

def all_procs():
    """pid -> (ppid, cmdline, rss_kb, cpu_ticks) for every live process."""
    procs = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            stat = read(f"/proc/{d}/stat")
            # comm may contain spaces/parens: split after the last ')'
            rest = stat[stat.rindex(")") + 2:].split()
            ppid = int(rest[1])
            ticks = int(rest[11]) + int(rest[12])  # utime + stime
            rss_kb = int(rest[21]) * PAGE_KB
            cmd = read(f"/proc/{d}/cmdline").replace("\0", " ").strip()
            procs[int(d)] = (ppid, cmd, rss_kb, ticks)
        except (ValueError, IndexError, OSError):
            continue  # process exited mid-read
    return procs


def job_tree(procs):
    """pids of every run_newsletter.sh process and all their descendants."""
    roots = {p for p, (_, cmd, _, _) in procs.items() if JOB_MARKER in cmd and p != os.getpid()}
    children = {}
    for p, (pp, _, _, _) in procs.items():
        children.setdefault(pp, []).append(p)
    tree, stack = set(), list(roots)
    while stack:
        p = stack.pop()
        if p in tree:
            continue
        tree.add(p)
        stack.extend(children.get(p, []))
    return roots, tree


# ---------------------------------------------------------------- cgroups

def cgroup_snapshot(path):
    """Memory in kB and CPU usec for a cgroup v2 directory, or None."""
    if not path or not (path / "memory.current").exists():
        return None
    stat = kv_file(path / "memory.stat")
    events = kv_file(path / "memory.events")
    cpu = kv_file(path / "cpu.stat")
    limit = read(path / "memory.max").strip()
    current = int(read(path / "memory.current", "0").strip() or 0)
    inactive = stat.get("inactive_file", 0)
    return {
        "mem_current_kb": current // 1024,
        # what `docker stats` shows: usage minus reclaimable inactive file cache
        "mem_working_kb": max(current - inactive, 0) // 1024,
        "mem_anon_kb": stat.get("anon", 0) // 1024,
        "mem_limit_kb": int(limit) // 1024 if limit.isdigit() else "",
        "cpu_usec": cpu.get("usage_usec", 0),
        "oom": events.get("oom", 0),
        "oom_kill": events.get("oom_kill", 0),
    }


def docker_inspect(name):
    try:
        out = subprocess.run(
            ["docker", "inspect", "-f",
             "{{.Id}}|{{.RestartCount}}|{{.State.OOMKilled}}|{{.State.StartedAt}}|"
             "{{.State.Status}}|{{.HostConfig.Memory}}", name],
            capture_output=True, text=True, timeout=10)
        if out.returncode != 0:
            return None
        cid, restarts, oom, started, status, mem = out.stdout.strip().split("|")
        return {"id": cid, "restart_count": int(restarts), "oom_killed": oom == "true",
                "started_at": started, "status": status, "configured_limit_bytes": int(mem)}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def container_cgroup(cid):
    if not cid:
        return None
    p = CGROUP / f"system.slice/docker-{cid}.scope"
    return p if p.exists() else None


# ---------------------------------------------------------------- stage log

class StageTail:
    """Follows today's newsletter log from its current end; records markers only."""

    def __init__(self, log_dir):
        self.log_dir = log_dir
        self.path = None
        self.pos = 0
        self._open_current(seek_end=True)
        # last marker already in the log, used only if we start mid-run
        self.initial = ""
        if self.pos:
            with open(self.path, errors="replace") as f:
                for line in f.read(self.pos).splitlines():
                    self.initial = self._marker(line) or self.initial

    def _today_path(self):
        return self.log_dir / f"newsletter-{datetime.now().strftime('%Y-%m-%d')}.log"

    def _open_current(self, seek_end):
        self.path = self._today_path()
        try:
            self.pos = self.path.stat().st_size if seek_end else 0
        except OSError:
            self.pos = 0

    def poll(self):
        if self._today_path() != self.path:  # crossed midnight
            self._open_current(seek_end=False)
        try:
            size = self.path.stat().st_size
        except OSError:
            return []
        if size < self.pos:
            self.pos = 0
        if size == self.pos:
            return []
        with open(self.path, errors="replace") as f:
            f.seek(self.pos)
            data = f.read()
        # keep a partial last line for the next poll
        cut = data.rfind("\n") + 1
        self.pos += len(data[:cut].encode("utf-8", errors="replace"))
        return [m for m in map(self._marker, data[:cut].splitlines()) if m]

    @staticmethod
    def _marker(line):
        m = STAGE_RE.match(line)
        if m:
            return f"{m.group(1)}/{m.group(2)} {m.group(3).strip()}"
        return "complete" if END_RE.match(line) else ""


# ---------------------------------------------------------------- writers

class Csv:
    def __init__(self, path, fields):
        self.f = open(path, "w", newline="", buffering=1)
        self.w = csv.DictWriter(self.f, fieldnames=fields, extrasaction="ignore")
        self.w.writeheader()

    def row(self, d):
        self.w.writerow(d)

    def close(self):
        self.f.close()


HOST_FIELDS = ["time", "phase", "stage", "mem_available_kb", "mem_total_kb", "swap_used_kb",
               "swap_in_pages", "swap_out_pages", "cpu_pct", "load1"]
GROUP_FIELDS = ["time", "phase", "stage", "group", "procs", "rss_kb", "mem_current_kb",
                "mem_working_kb", "mem_anon_kb", "mem_limit_kb", "cpu_pct", "oom", "oom_kill"]
DOCKER_FIELDS = ["time", "phase", "stage", "container", "status", "restart_count", "oom_killed",
                 "started_at", "configured_limit_bytes"]


# ---------------------------------------------------------------- main loop

def run(args):
    start = now()
    out_dir = Path(args.out_dir) / start.strftime("%Y-%m-%dT%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    host_csv = Csv(out_dir / "host.csv", HOST_FIELDS)
    group_csv = Csv(out_dir / "groups.csv", GROUP_FIELDS)
    docker_csv = Csv(out_dir / "docker.csv", DOCKER_FIELDS)
    stage_csv = Csv(out_dir / "stages.csv", ["time", "stage"])
    errors = []

    tail = StageTail(Path(args.log_dir))
    phase, stage = "before", ""
    job_seen_at = job_ended_at = None
    deadline_wait = time.monotonic() + args.wait_minutes * 60
    deadline_hard = time.monotonic() + args.max_minutes * 60
    stop_at = None

    prev_host = host_snapshot()
    prev_proc_ticks = {}            # pid -> ticks, for the newsletter tree
    prev_cg = {}                    # group -> (cpu_usec, monotonic)
    prev_t = time.monotonic()
    first = True                    # first sample: deltas span ~0 s, CPU is noise
    docker_state = {}               # name -> last inspect result
    last_docker = 0.0
    note = ""

    stats = {"host_min": None, "groups": {}, "swap_in": 0, "swap_out": 0,
             "host_cpu_peak": None, "docker_changes": [], "oom_kill_delta": {}}
    first_oom = {}

    while True:
        loop_t = time.monotonic()
        t = now()
        try:
            procs = all_procs()
            roots, tree = job_tree(procs)
            if roots and job_seen_at is None:
                job_seen_at = t
                phase = "running"
                if not stage and tail.initial and tail.initial != "complete":
                    stage = tail.initial  # started mid-run
                    stage_csv.row({"time": iso(t), "stage": f"{stage} (already running)"})
            if not roots and job_seen_at and job_ended_at is None:
                job_ended_at = t
                phase = "after"
                stop_at = loop_t + args.tail_seconds

            for s in tail.poll():
                stage = s
                stage_csv.row({"time": iso(t), "stage": s})

            # --- host
            h = host_snapshot()
            dt_ticks = h["cpu_total"] - prev_host["cpu_total"]
            busy = dt_ticks - (h["cpu_idle"] - prev_host["cpu_idle"])
            cpu_pct = round(100 * busy / dt_ticks, 1) if dt_ticks > 0 and not first else ""
            sin = max(h["pswpin"] - prev_host["pswpin"], 0)
            sout = max(h["pswpout"] - prev_host["pswpout"], 0)
            prev_host = h
            host_csv.row({"time": iso(t), "phase": phase, "stage": stage, **h,
                          "swap_in_pages": sin, "swap_out_pages": sout, "cpu_pct": cpu_pct})
            stats["swap_in"] += sin
            stats["swap_out"] += sout
            if stats["host_min"] is None or h["mem_available_kb"] < stats["host_min"]["mem_available_kb"]:
                stats["host_min"] = {"mem_available_kb": h["mem_available_kb"], "time": iso(t),
                                     "phase": phase, "stage": stage, "swap_used_kb": h["swap_used_kb"]}
            if cpu_pct != "" and (stats["host_cpu_peak"] is None
                                  or cpu_pct > stats["host_cpu_peak"]["cpu_pct"]):
                stats["host_cpu_peak"] = {"cpu_pct": cpu_pct, "time": iso(t), "phase": phase,
                                          "stage": stage}

            elapsed = max(loop_t - prev_t, 1e-6)
            prev_t = loop_t

            # --- newsletter process tree
            ticks_now = {p: procs[p][3] for p in tree}
            dticks = sum(max(ticks_now[p] - prev_proc_ticks.get(p, ticks_now[p]), 0) for p in tree)
            prev_proc_ticks = ticks_now
            rows = []
            if tree:
                rows.append({"group": "newsletter", "procs": len(tree),
                             "rss_kb": sum(procs[p][2] for p in tree),
                             "cpu_pct": "" if first else round(100 * dticks / CLK_TCK / elapsed, 1)})

            # --- cgroups: subscriber service + containers
            if loop_t - last_docker >= args.docker_interval:
                last_docker = loop_t
                for name in CONTAINERS:
                    info = docker_inspect(name)
                    old = docker_state.get(name)
                    if info:
                        docker_csv.row({"time": iso(t), "phase": phase, "stage": stage,
                                        "container": name, **info})
                        if old and (info["restart_count"] != old["restart_count"]
                                    or info["started_at"] != old["started_at"]
                                    or info["oom_killed"] != old["oom_killed"]
                                    or info["status"] != old["status"]):
                            stats["docker_changes"].append({
                                "container": name, "time": iso(t), "stage": stage,
                                "restart_count": f'{old["restart_count"]} -> {info["restart_count"]}',
                                "status": f'{old["status"]} -> {info["status"]}',
                                "oom_killed": info["oom_killed"],
                                "started_at": info["started_at"]})
                        docker_state[name] = info
                    elif old:
                        stats["docker_changes"].append({"container": name, "time": iso(t),
                                                        "stage": stage, "status": "inspect failed"})

            groups = {"subscriber": SUBSCRIBER_CGROUP}
            for name in CONTAINERS:
                groups[name] = container_cgroup((docker_state.get(name) or {}).get("id"))
            for g, path in groups.items():
                snap = cgroup_snapshot(path)
                if not snap:
                    continue
                prev = prev_cg.get(g)
                cpu = ""
                if prev and snap["cpu_usec"] >= prev[0]:
                    cpu = round(100 * (snap["cpu_usec"] - prev[0]) / 1e6 / (loop_t - prev[1]), 1)
                prev_cg[g] = (snap["cpu_usec"], loop_t)
                first_oom.setdefault(g, snap["oom_kill"])
                stats["oom_kill_delta"][g] = snap["oom_kill"] - first_oom[g]
                rows.append({"group": g, **snap, "cpu_pct": cpu})
            first = False

            for r in rows:
                r.update({"time": iso(t), "phase": phase, "stage": stage})
                group_csv.row(r)
                mem = r.get("mem_working_kb") or r.get("rss_kb") or 0
                g = stats["groups"].setdefault(r["group"], {"peak_mem_kb": -1})
                if mem > g["peak_mem_kb"]:
                    g.update({"peak_mem_kb": mem, "time": iso(t), "phase": phase, "stage": stage,
                              "limit_kb": r.get("mem_limit_kb", "")})
                cpu_v = r.get("cpu_pct")
                if isinstance(cpu_v, (int, float)) and cpu_v > g.get("peak_cpu_pct", -1):
                    g.update({"peak_cpu_pct": cpu_v, "peak_cpu_time": iso(t), "peak_cpu_stage": stage})
        except Exception:  # never die on one bad sample
            err = traceback.format_exc(limit=2)
            if len(errors) < 50:
                errors.append(f"{iso(t)} {err.strip().splitlines()[-1]}")

        if stop_at and loop_t >= stop_at:
            break
        if job_seen_at is None and loop_t >= deadline_wait:
            note = f"newsletter run not seen within {args.wait_minutes} min"
            break
        if loop_t >= deadline_hard:
            note = f"hard cap of {args.max_minutes} min reached" + (
                " while the newsletter was still running" if job_ended_at is None and job_seen_at else "")
            break
        time.sleep(max(args.interval - (time.monotonic() - loop_t), 0.2))

    for c in (host_csv, group_csv, docker_csv, stage_csv):
        c.close()
    summary = {
        "started": iso(start), "ended": iso(now()), "note": note,
        "newsletter_started": iso(job_seen_at) if job_seen_at else None,
        "newsletter_ended": iso(job_ended_at) if job_ended_at else None,
        "lowest_mem_available": stats["host_min"],
        "swap_pages_in": stats["swap_in"], "swap_pages_out": stats["swap_out"],
        "host_cpu_peak": stats["host_cpu_peak"],
        "groups": stats["groups"],
        "oom_kills_during_window": stats["oom_kill_delta"],
        "container_changes": stats["docker_changes"],
        "sampler_errors": errors,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    (out_dir / "summary.txt").write_text(format_summary(summary))
    prune(Path(args.out_dir))
    print(f"wrote {out_dir}")
    return 0


def mib(kb):
    return f"{kb / 1024:.0f} MiB" if isinstance(kb, (int, float)) else "?"


def format_summary(s):
    lines = [f"Window: {s['started']} -> {s['ended']}"]
    if s["note"]:
        lines.append(f"NOTE: {s['note']}")
    lines.append(f"Newsletter run: {s['newsletter_started'] or 'not seen'} -> "
                 f"{s['newsletter_ended'] or '-'}")
    m = s["lowest_mem_available"]
    if m:
        lines.append(f"Lowest MemAvailable: {mib(m['mem_available_kb'])} at {m['time']} "
                     f"({m['phase']}, stage: {m['stage'] or '-'}); swap in use then {mib(m['swap_used_kb'])}")
    swapping = "YES" if (s["swap_pages_in"] or s["swap_pages_out"]) else "no"
    lines.append(f"Swap activity during window: {swapping} "
                 f"(pages in {s['swap_pages_in']}, out {s['swap_pages_out']})")
    c = s["host_cpu_peak"]
    if c:
        lines.append(f"Host CPU peak: {c['cpu_pct']}% at {c['time']} (stage: {c['stage'] or '-'})")
    lines.append("Peak memory per group (containers/service: usage minus inactive file cache; "
                 "newsletter: summed RSS):")
    for g, d in s["groups"].items():
        lim = d.get("limit_kb")
        pct = f", {100 * d['peak_mem_kb'] / lim:.0f}% of {mib(lim)} limit" if isinstance(lim, int) and lim else ""
        lines.append(f"  {g:<11} {mib(d['peak_mem_kb'])}{pct} at {d.get('time')} "
                     f"({d.get('phase')}, stage: {d.get('stage') or '-'}); "
                     f"CPU peak {d.get('peak_cpu_pct', '?')}% (stage: {d.get('peak_cpu_stage') or '-'})")
    kills = {g: n for g, n in s["oom_kills_during_window"].items() if n}
    lines.append(f"OOM kills during window: {kills or 'none'}")
    if s["container_changes"]:
        lines.append("Container restarts/state changes:")
        for ch in s["container_changes"]:
            lines.append(f"  {ch}")
    else:
        lines.append("Container restarts/state changes: none")
    if s["sampler_errors"]:
        lines.append(f"Sampler errors ({len(s['sampler_errors'])}): {s['sampler_errors'][:3]}")
    return "\n".join(lines) + "\n"


def prune(base):
    cutoff = time.time() - RETENTION_DAYS * 86400
    for d in base.iterdir():
        try:
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    ap.add_argument("--interval", type=float, default=5)
    ap.add_argument("--docker-interval", type=float, default=15)
    ap.add_argument("--wait-minutes", type=float, default=40,
                    help="stop if the newsletter run has not appeared by then (default 40)")
    ap.add_argument("--tail-seconds", type=float, default=300,
                    help="keep sampling this long after the run ends (default 300)")
    ap.add_argument("--max-minutes", type=float, default=240, help="hard cap (default 240)")
    ap.add_argument("--out-dir", default=str(ROOT / "monitoring"))
    ap.add_argument("--log-dir", default=str(ROOT / "logs"))
    args = ap.parse_args()
    try:
        return run(args)
    except Exception:
        traceback.print_exc()
        return 0  # best-effort: never report failure upward


if __name__ == "__main__":
    sys.exit(main())
