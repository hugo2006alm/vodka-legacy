import argparse
import bisect
import csv
import json
import math
import statistics
from pathlib import Path

def read(path):
    with open(path, newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))

def quantile(values, fraction):
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)]

def integer(row, key):
    value = row.get(key)
    return int(value) if value not in (None, "") else None

def counter_delta(before, after, key):
    a, b = integer(before, key), integer(after, key)
    if a is None or b is None:
        return None
    if b < a:
        raise ValueError(f"counter reset: {key}")
    return b - a

def analyze(path, start=None, end=None, tail=None, window=None):
    path = Path(path)
    rows = read(path)
    if not rows:
        raise ValueError("empty capture")
    windows = {row["window"] for row in rows}
    if window is None and len(windows) != 1:
        raise ValueError(f"multiple windows {sorted(windows)}; specify --window")
    window = str(window) if window is not None else next(iter(windows))
    rows = [row for row in rows if row["window"] == window]
    if len(rows) < 2:
        raise ValueError("not enough frames")
    times = [int(row["elapsed_us"]) for row in rows]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("timestamps not strictly increasing")
    hi = times[-1] if end is None else round(end * 1e6)
    lo = (hi - round(tail * 1e6)) if tail is not None else round((start or 0) * 1e6)
    if hi <= lo or hi > times[-1] or (tail is not None and lo < times[0]):
        raise ValueError("requested interval unavailable")
    left = bisect.bisect_left(times, lo)
    right = bisect.bisect_right(times, hi) - 1
    if right - left < 2:
        raise ValueError("not enough frames in interval")
    before, after = rows[left], rows[right]
    # Comparing only endpoints conceals resets when a counter later recovers.
    counters = ("native_present_ok_total", "generated_present_ok_total", "present_nonzero_total",
                "fast_draws_total", "dropped_draws_total", "mesh_scoped_barriers_total",
                "mesh_pruned_draws_total", "mesh_indexed_draws_total", "mesh_fused_draws_total")
    previous = {}
    for row in rows[left:right + 1]:
        for key in counters:
            value = integer(row, key)
            if value is not None:
                if key in previous and value < previous[key]:
                    raise ValueError(f"counter reset: {key}")
                previous[key] = value
    frames = rows[left + 1:right + 1]
    dt = (times[right] - times[left]) / 1e6
    us = [int(row["frame_us"]) for row in frames]
    if min(us) <= 0:
        raise ValueError("nonpositive frame time in scoring window")
    count = len(us)
    worst = max(1, math.ceil(count * .01))
    native = counter_delta(before, after, "native_present_ok_total")
    generated = counter_delta(before, after, "generated_present_ok_total")
    failure = counter_delta(before, after, "present_nonzero_total")
    result = {
        "file": str(path), "window": window, "start_s": times[left]/1e6,
        "end_s": times[right]/1e6, "duration_s": dt, "title_frames": count,
        "title_fps": 1e6 / statistics.mean(us),
        "native_present_fps": native / dt if native is not None else None,
        "generated_present_fps": generated / dt if generated is not None else None,
        "application_present_fps": (native + generated) / dt if native is not None and generated is not None else None,
        "present_nonzero": failure,
        "p50_ms": statistics.median(us)/1000, "p95_ms": quantile(us,.95)/1000, "p99_ms": quantile(us,.99)/1000,
        "true_1pct_low_fps": 1e6/statistics.mean(sorted(us, reverse=True)[:worst]),
        "slowest_1pct_count": worst,
    }
    quarter = max(1, count//4)
    result["last_vs_first_quarter_frame_time_pct"] = 100*(statistics.mean(us[-quarter:])/statistics.mean(us[:quarter])-1)
    for key in ("local_used_bytes","local_budget_bytes","shared_used_bytes"):
        samples = [integer(row,key) for row in rows[left:right+1] if integer(row,key) is not None]
        result[key] = {"min_mib":min(samples)/2**20,"max_mib":max(samples)/2**20,
                       "end_minus_start_mib":(samples[-1]-samples[0])/2**20,"samples":len(samples)} if samples else None
    for key in ("fast_draws_total","dropped_draws_total","mesh_scoped_barriers_total","mesh_pruned_draws_total","mesh_indexed_draws_total","mesh_fused_draws_total"):
        diff = counter_delta(before,after,key)
        result[key+"_delta"] = diff
        result[key+"_per_s"] = diff/dt if diff is not None else None
    wall = {}
    for key in ("submission_prepare_us","submission_pre_prepare_us","submission_wait_us","present_call_us","framegen_call_us","thin_wait_us","reflex_wait_us","pacer_wait_us","heapfeed_us","pso_wait_us"):
        values = [integer(row,key) for row in frames]
        if all(v is not None for v in values):
            wall[key] = {"mean_ms_per_title_frame":statistics.mean(values)/1000,
                         "p99_ms_per_title_frame":quantile(values,.99)/1000}
    result["profile_frame_counters"] = wall
    phases = {}
    cpu_path = path.with_suffix(".cpu.csv")
    if cpu_path.exists():
        for row in read(cpu_path):
            t = int(row["elapsed_us"])
            if times[left] <= t <= times[right]:
                phases.setdefault(row["phase"],[]).append(row)
    cpu = {}
    for key, samples in phases.items():
        if len(samples) < 2:
            continue
        a,b = samples[0],samples[-1]
        t0,t1 = int(a["elapsed_us"]),int(b["elapsed_us"])
        if t1 <= t0:
            continue
        ns = counter_delta(a,b,"total_ns")
        calls = counter_delta(a,b,"total_calls")
        if ns is None or calls is None or not calls:
            cpu[key] = None
            continue
        i,j = bisect.bisect_right(times,t0)-1,bisect.bisect_right(times,t1)-1
        num = counter_delta(rows[i],rows[j],"native_present_ok_total")
        cpu[key] = {"sample_duration_s":(t1-t0)/1e6, "calls":calls,
                    "cpu_ms_per_s":ns/(t1-t0), "us_per_call":ns/calls/1000,
                    "us_per_native_present":ns/num/1000 if num else None}
    result["cpu_phases"] = cpu
    gpu_path = path.with_suffix(".phases.csv")
    gpu = {}
    if gpu_path.exists():
        groups = {}
        for row in read(gpu_path):
            groups.setdefault(int(row["elapsed_us"]),[]).append(row)
        stamps = sorted(groups)
        for a,b in zip(stamps,stamps[1:]):
            if a < times[left] or b > times[right]:
                continue
            for row in groups[b]:
                n = float(row["frames"])
                if n <= 0:
                    continue
                summary = gpu.setdefault(row["phase"],[0.0,0.0,0.0])
                summary[0] += n * float(row["ms_per_frame"])
                summary[1] += n
                summary[2] = max(summary[2],float(row["longest_ms"]))
    result["gpu_phase_windows"] = {k:{"weighted_ms_per_frame":v[0]/v[1],"reported_frames":v[1],"longest_ms":v[2]} for k,v in gpu.items()}
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", nargs="+")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--start",type=float)
    group.add_argument("--tail",type=float)
    parser.add_argument("--end",type=float)
    parser.add_argument("--window")
    args = parser.parse_args()
    print(json.dumps([analyze(p,args.start,args.end,args.tail,args.window) for p in args.csv], indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
