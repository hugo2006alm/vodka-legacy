import argparse
import json
import re
from pathlib import Path
from statistics import median

FIELDS = {
    "local_mib": "the card's own in use",
    "budget_mib": "its budget",
    "shared_mib": "the PC's shared with the card in use",
    "process_commit_mib": "the process's commit",
    "system_commit_mib": "the system's commit",
    "system_headroom_mib": "system commit headroom",
    "alias_total_mib": "alias pool, shared",
    "alias_current_mib": "alias current layout memory",
    "alias_retired_mib": "alias memory outside current layouts",
    "pipeline_entries": "pipeline cache entries",
    "pipeline_cache_only": "cache-only pipelines",
    "shader_entries": "shader cache entries",
    "shader_container_mib": "shader cache containers",
    "shader_translation_mib": "shader cache translations",
    "retire_objects": "retirement queue objects",
    "unretired_submission_tags": "unretired submission tags",
    "graphics_fence_backlog": "graphics queue fence backlog",
    "compute_fence_backlog": "compute queue fence backlog",
    "heap_free_mib": "free in the layer's heaps on the card",
    "texture_heap_free_mib": "free in the streamed textures' heaps",
}


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    # ASCII timestamps dominate the start of typical UTF-16 logs without BOM.
    prefix = data[:64]
    even, odd = prefix[::2].count(0), prefix[1::2].count(0)
    if max(even, odd) >= 2 and max(even, odd) > 2 * min(even, odd):
        return data.decode("utf-16-be" if even > odd else "utf-16-le", errors="replace")
    return data.decode("utf-8-sig", errors="replace")


def allocation_failures(data):
    text = re.sub(r"\x1b\[\s*[\d;\s]*m", "", decode(data))
    record_start = r"(?=^(?:\[(?:stdout|stderr)\][ \t]+)?\d{4}-\d{2}-\d{2}T)"
    failures = []
    for block in re.split(record_start, text, flags=re.M):
        block = re.sub(r"\s+", " ", block)
        if "host buffer allocation failed" not in block and not re.search(r"host buffers: no (?:shared|unordered-access) buffer", block):
            continue
        point = {}
        time = re.search(r"\d{4}-\d{2}-\d{2}T[^\s]+", block)
        if time:
            point["time"] = time[0]
        stage = re.search(r'stage=(?:"([^"\n]+)"|([^\s]+))', block)
        if stage:
            point["stage"] = stage[1] or stage[2]
        elif "no shared buffer" in block:
            point["stage"] = "legacy shared allocation/map"
        elif "no unordered-access buffer" in block:
            point["stage"] = "legacy UAV allocation"
        result = re.search(r"(?:hresult=|\()(?P<code>0x[0-9a-fA-F]{8})(?:\)|\b)", block)
        if result:
            point["hresult"] = result["code"].upper().replace("0X", "0x")
        pool = re.search(r"\bpool=(\w+)", block)
        if pool:
            point["pool"] = pool[1]
        for key in ("size", "suppressed", "started", "finished", "process_commit_bytes"):
            result = re.search(rf"\b{key}=(\d+)", block)
            if result:
                point[key] = int(result[1])
        for key in ("available_commit_bytes", "available_ram_bytes"):
            result = re.search(rf"\b{key}=(?:Some\((\d+)\)|None)", block)
            if result:
                point[key] = int(result[1]) if result[1] else None
        completed = re.search(r"\bcompleted=\[(\d+),\s*(\d+)\]", block)
        if completed:
            point["completed"] = [int(completed[1]), int(completed[2])]
        queued = re.search(r"\bqueued=(?:Some\(\((\d+),\s*(\d+),\s*(\d+)\)\)|None)", block)
        if queued:
            point["queued"] = [int(queued[i]) for i in (1, 2, 3)] if queued[1] else None
        failures.append(point)
    return failures


def sample_sessions(data):
    text = re.sub(r"\x1b\[\s*[\d;\s]*m", "", decode(data))
    sessions = []
    new_runtime = False
    # The launcher tags runtime records; bare console logs omit the tag.
    record_start = r"(?=^(?:\[(?:stdout|stderr)\][ \t]+)?\d{4}-\d{2}-\d{2}T)"
    for block in re.split(record_start, text, flags=re.M):
        block = re.sub(r"\s+", " ", block)
        if re.search(r"\bvodka: vodka build\b", block):
            new_runtime = True
        match = re.search(r"session watch .*?minute (\d+):", block)
        if not match:
            continue
        minute = int(match[1])
        # The minute counter starts over when the runtime restarts.
        if new_runtime or not sessions or minute <= sessions[-1][-1]["minute"]:
            sessions.append([])
        new_runtime = False
        point = {"minute": minute}
        fps = re.search(r"in the world ([\d.]+) fps", block)
        if fps:
            point["fps"] = float(fps[1])
            waiting = re.search(r"in the world [\d.]+ fps with ([\d.]+) ms a frame waiting for the GPU", block)
            if waiting:
                point["gpu_wait_ms"] = float(waiting[1])
        for key, label in FIELDS.items():
            pattern = r"\s*".join(re.escape(c) for c in label)
            found = re.search(pattern + r"\s+(-?\d+)", block)
            if found:
                point[key] = int(found[1])
        sessions[-1].append(point)
    return sessions


def report(points, warmup=10, window=10):
    world = [p for p in points if "fps" in p]
    if not world:
        return {"status": "no_gameplay_samples", "samples": len(points)}
    start = world[0]["minute"] + warmup
    eligible = [p for p in world if p["minute"] >= start]
    if len(eligible) < 2 * window:
        return {"status": "insufficient_post_warmup_samples", "samples": len(eligible)}
    first, last = eligible[:window], eligible[-window:]
    metrics = {}
    for key in ["fps", "gpu_wait_ms", *FIELDS]:
        a = [p[key] for p in first if key in p]
        b = [p[key] for p in last if key in p]
        if 2 * len(a) < window or 2 * len(b) < window:
            continue
        base, end = median(a), median(b)
        metrics[key] = {"early_median": base, "late_median": end, "delta": end - base}
    return {
        "status": "compared",
        "early_minutes": [first[0]["minute"], first[-1]["minute"]],
        "late_minutes": [last[0]["minute"], last[-1]["minute"]],
        "metrics": metrics,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--window", type=int, default=10)
    parser.add_argument("--samples", action="store_true",
                        help="show all minute samples, even for short runs; a minute reset starts a new session")
    parser.add_argument("--allocation-failures", action="store_true",
                        help="extract buffer allocation failure records, including legacy logs")
    args = parser.parse_args()
    if args.warmup < 0 or args.window < 2:
        parser.error("warmup must be nonnegative and window must be at least two")
    data = args.log.read_bytes()
    if args.allocation_failures:
        print(json.dumps({"allocation_failures": allocation_failures(data)}, indent=2))
        return
    sessions = sample_sessions(data)
    if args.samples:
        result = {"sessions": sessions}
    else:
        reports = [report(points, args.warmup, args.window) for points in sessions]
        if len(reports) > 1:
            result = {"status": "multiple_sessions", "sessions": reports}
        else:
            result = reports[0] if reports else report([])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
