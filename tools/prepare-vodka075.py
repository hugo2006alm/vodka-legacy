import argparse
import gzip
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from prepare_vodka_shaders import prepare

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UPSTREAM = "926b76cb0a931daeb6f8bf04cd99907f4ff2f1cf"
UPSTREAM_TREE = "c7d1d185c47afc94601d5f23bf6a6912ceb64547"
FIRST_SOURCE_TREE = "3c6343dbd3201cce9c3aa887fb53ac9f55be388b"
CORE_SOURCE_TREE = "861589d6715d2fd7afb4ef7092015aafe98a5cee"
PEER_SOURCE_TREE = "61047aef1eb4e3206f2894edab2e2f0ea10e7c72"
COMPAT_SOURCE_TREE = "bfd78899020e3b4b88e103a49b2f33d49bdcf271"
TERRAIN_SOURCE_TREE = "5b8797af2395ada500cfc6059fd26183bd66673d"
UPSTREAM_076 = "0f331e0875b1fec4acfb663a098a4d4bd7bc0fdc"
UPSTREAM_076_TREE = "834a1a8596d74cb42c47caa750839cd1f5f740a9"
SYNC076_SOURCE_TREE = "995bae454d67e9fcc123f8dacec1743bd8ad1695"
SCREENPROBE_SOURCE_TREE = "8f9775c975c061a0b8cc63c0181826f417ff1d4f"
LAUNCHER_LOCK_SOURCE_TREE = "04c841bc9462eb133e8b15f70896f915d4a452c8"
COPY_STATE_SOURCE_TREE = "afb2758358de1e55bb12284484bfd3d0a811c8c9"
SOURCE_TREE = "306db95e07349ccbb941af0dde3610584b6eac2f"
SCRATCH_SHA256 = "747a4e6a5056b379cb96f5454e6c40f8377c2003fd65abced13e5099f08a97a3"
COPY_STATE_SHA256 = "59c5d68dc60a079c8ff6628f4a244ac67ad8c5e5fbd362b83252a401343e61f3"
LAUNCHER_LOCK_SHA256 = "fcf8663b0c3c927ea5349597ae2bbed81e20c3b1d79921da7e8d939a87a0b0b1"
SCREENPROBE_SHA256 = "6747e2ffdaf6e9b23ea1f19cca3ace2f3dffbcd51bee924118dbea9f4edaa3fb"
SYNC076_SHA256 = "e09ca35df75e7c81639e0ffad9c5037156ab6992f5563e208b6b21e959375c03"
SYNC076_PARTS = 6
TERRAIN_PATCH_SHA256 = "23d44f4901f8f891a6171c04194df247196034b0479d521938a01d657e5c62bf"
COMPAT_PATCH_SHA256 = "a712673d6b15045a7c96417391bdb07d4d7bee4cc1fce5764763bd91c17125d4"
PEER_PATCH_SHA256 = "269ce6c82ee6eaa03549b8344dca7201a6ddb7eba290fa9168558f7bd9383e6f"
CORE_PATCH_SHA256 = "cc98807d3c7a38164e84c4ef040c8929c7cb1950a04bfc50290563aaa1888fb6"
CORE_PARTS = 3
PATCH_SHA256 = "67d3746d9ce0372aa3eecf626aa0c086805cf04cc7e55194c4528d0c7e407c09"
PARTS = 12

def git(repo, *args, capture=False):
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.longpaths=true", "-C", str(repo), *map(str, args)], check=True, stdout=subprocess.PIPE if capture else None, text=True, encoding="utf-8").stdout

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--vodka", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    args = parser.parse_args()
    repo, out, ledger = map(Path.resolve, (args.vodka, args.out, args.ledger))
    if out.exists():
        raise SystemExit(f"destination already exists: {out}")
    if git(repo, "rev-parse", f"{UPSTREAM}^{{tree}}", capture=True).strip() != UPSTREAM_TREE:
        raise SystemExit("pinned upstream 0.7.5 tree mismatch")
    if git(repo, "rev-parse", f"{UPSTREAM_076}^{{tree}}", capture=True).strip() != UPSTREAM_076_TREE:
        raise SystemExit("pinned upstream 0.7.6 tree mismatch")
    sync076_packed = b"".join((HERE / "vodka075_candidate" / f"sync076.patch.gz.{i:02d}").read_bytes() for i in range(SYNC076_PARTS))
    if hashlib.sha256(sync076_packed).hexdigest() != SYNC076_SHA256:
        raise SystemExit("0.7.6 sync patch digest mismatch")
    packed = b"".join((HERE / "vodka075_candidate" / f"legacy.patch.gz.{i:02d}").read_bytes() for i in range(PARTS))
    if hashlib.sha256(packed).hexdigest() != PATCH_SHA256:
        raise SystemExit("candidate integration patch digest mismatch")
    core_packed = b"".join((HERE / "vodka075_candidate" / f"core.patch.gz.{i:02d}").read_bytes() for i in range(CORE_PARTS))
    if hashlib.sha256(core_packed).hexdigest() != CORE_PATCH_SHA256:
        raise SystemExit("core integration patch digest mismatch")
    peer_patch = HERE / "vodka075_candidate" / "peer-diagnostics.patch"
    if hashlib.sha256(peer_patch.read_bytes()).hexdigest() != PEER_PATCH_SHA256:
        raise SystemExit("peer diagnostic patch digest mismatch")
    compat_patch = HERE / "vodka075_candidate" / "compat-followup.patch"
    if hashlib.sha256(compat_patch.read_bytes()).hexdigest() != COMPAT_PATCH_SHA256:
        raise SystemExit("compatibility patch digest mismatch")
    terrain_patch = HERE / "vodka075_candidate" / "terrain-followup.patch"
    if hashlib.sha256(terrain_patch.read_bytes()).hexdigest() != TERRAIN_PATCH_SHA256:
        raise SystemExit("terrain patch digest mismatch")
    screenprobe_patch = HERE / "vodka075_candidate" / "screenprobe-followup.patch"
    if hashlib.sha256(screenprobe_patch.read_bytes()).hexdigest() != SCREENPROBE_SHA256:
        raise SystemExit("screen probe compatibility patch digest mismatch")
    launcher_lock_patch = HERE / "vodka075_candidate" / "launcher-lock-followup.patch"
    if hashlib.sha256(launcher_lock_patch.read_bytes()).hexdigest() != LAUNCHER_LOCK_SHA256:
        raise SystemExit("launcher lock patch digest mismatch")
    copy_state_patch = HERE / "vodka075_candidate" / "copy-state-followup.patch"
    if hashlib.sha256(copy_state_patch.read_bytes()).hexdigest() != COPY_STATE_SHA256:
        raise SystemExit("copy state patch digest mismatch")
    scratch_patch = HERE / "vodka075_candidate" / "rdna1-scratch-recovery.patch"
    if hashlib.sha256(scratch_patch.read_bytes()).hexdigest() != SCRATCH_SHA256:
        raise SystemExit("scratch recovery patch digest mismatch")
    with tempfile.TemporaryDirectory(prefix="vodka075-") as directory:
        stage = Path(directory) / "source"
        patch = Path(directory) / "legacy.patch"
        patch.write_bytes(gzip.decompress(packed))
        git(repo, "worktree", "add", "--detach", stage, UPSTREAM)
        try:
            git(stage, "apply", "--check", patch)
            git(stage, "apply", patch)
            variants = stage / "shaders" / "nomesh-variants"
            if variants.exists():
                shutil.rmtree(variants)
            prepare(stage, ROOT / "larp" / "shaders" / "replace")
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != FIRST_SOURCE_TREE:
                raise RuntimeError(f"first-pass tree differs: {tree}, expected {FIRST_SOURCE_TREE}")
            core_patch = Path(directory) / "core.patch"
            core_patch.write_bytes(gzip.decompress(core_packed))
            git(stage, "apply", "--check", core_patch)
            git(stage, "apply", core_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != CORE_SOURCE_TREE:
                raise RuntimeError(f"core source tree differs: {tree}, expected {CORE_SOURCE_TREE}")
            git(stage, "apply", "--check", peer_patch)
            git(stage, "apply", peer_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != PEER_SOURCE_TREE:
                raise RuntimeError(f"peer source tree differs: {tree}, expected {PEER_SOURCE_TREE}")
            git(stage, "apply", "--check", compat_patch)
            git(stage, "apply", compat_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != COMPAT_SOURCE_TREE:
                raise RuntimeError(f"compatibility source tree differs: {tree}, expected {COMPAT_SOURCE_TREE}")
            git(stage, "apply", "--check", terrain_patch)
            git(stage, "apply", terrain_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != TERRAIN_SOURCE_TREE:
                raise RuntimeError(f"terrain source tree differs: {tree}, expected {TERRAIN_SOURCE_TREE}")
            sync076_patch = Path(directory) / "sync076.patch"
            sync076_patch.write_bytes(gzip.decompress(sync076_packed))
            git(stage, "apply", "--check", sync076_patch)
            git(stage, "apply", sync076_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != SYNC076_SOURCE_TREE:
                raise RuntimeError(f"0.7.6 source tree differs: {tree}, expected {SYNC076_SOURCE_TREE}")
            git(stage, "apply", "--check", screenprobe_patch)
            git(stage, "apply", screenprobe_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != SCREENPROBE_SOURCE_TREE:
                raise RuntimeError(f"screen probe source tree differs: {tree}, expected {SCREENPROBE_SOURCE_TREE}")
            git(stage, "apply", "--check", launcher_lock_patch)
            git(stage, "apply", launcher_lock_patch)
            upstream_lock = git(repo, "show", f"{UPSTREAM_076}:launcher/src-tauri/Cargo.lock", capture=True)
            expected_lock = upstream_lock.replace('name = "larp-launcher"\nversion = "0.7.6"', 'name = "larp-launcher"\nversion = "0.8.8"', 1)
            if (stage / "launcher" / "src-tauri" / "Cargo.lock").read_text(encoding="utf-8") != expected_lock:
                raise RuntimeError("launcher dependency lock differs from upstream 0.7.6 beyond our package version")
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != LAUNCHER_LOCK_SOURCE_TREE:
                raise RuntimeError(f"launcher lock source tree differs: {tree}, expected {LAUNCHER_LOCK_SOURCE_TREE}")
            git(stage, "apply", "--check", copy_state_patch)
            git(stage, "apply", copy_state_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != COPY_STATE_SOURCE_TREE:
                raise RuntimeError(f"unmodified 0.8.8 release tree differs: {tree}, expected {COPY_STATE_SOURCE_TREE}")
            git(stage, "apply", "--check", scratch_patch)
            git(stage, "apply", scratch_patch)
            git(stage, "add", "-A")
            tree = git(stage, "write-tree", capture=True).strip()
            if tree != SOURCE_TREE:
                raise RuntimeError(f"release candidate tree differs: {tree}, expected {SOURCE_TREE}")
            names = [n for n in git(stage, "ls-files", "-z", capture=True).split("\0") if n]
            files = {n: hashlib.sha256((stage / n).read_bytes()).hexdigest() for n in names}
            shutil.copytree(stage, out, ignore=shutil.ignore_patterns(".git"))
            ledger.parent.mkdir(parents=True, exist_ok=True)
            ledger.write_text(json.dumps(dict(vodka_commit=UPSTREAM_076, vodka_release_commit=UPSTREAM_076, upstream_tree=UPSTREAM_076_TREE, base_upstream_commit=UPSTREAM, base_upstream_tree=UPSTREAM_TREE, legacy_base_commit="a6bac01298f471f584032acf21d64d14b9f74701", integration_patch_sha256=PATCH_SHA256, first_source_tree=FIRST_SOURCE_TREE, core_patch_sha256=CORE_PATCH_SHA256, core_source_tree=CORE_SOURCE_TREE, peer_patch_sha256=PEER_PATCH_SHA256, peer_source_tree=PEER_SOURCE_TREE, compat_patch_sha256=COMPAT_PATCH_SHA256, compat_source_tree=COMPAT_SOURCE_TREE, terrain_patch_sha256=TERRAIN_PATCH_SHA256, terrain_source_tree=TERRAIN_SOURCE_TREE, sync076_patch_sha256=SYNC076_SHA256, sync076_source_tree=SYNC076_SOURCE_TREE, screenprobe_patch_sha256=SCREENPROBE_SHA256, screenprobe_source_tree=SCREENPROBE_SOURCE_TREE, launcher_lock_patch_sha256=LAUNCHER_LOCK_SHA256, launcher_lock_source_tree=LAUNCHER_LOCK_SOURCE_TREE, copy_state_patch_sha256=COPY_STATE_SHA256, copy_state_source_tree=COPY_STATE_SOURCE_TREE, scratch_recovery_sha256=SCRATCH_SHA256, source_tree=tree, source_files_sha256=files, release_version="0.8.8", candidate=True, production_ready=False), indent=2) + "\n", encoding="utf-8")
            print(f"Vodka 0.7.6 Legacy sync candidate: {tree} ({len(names)} tracked source files)")
        finally:
            git(repo, "worktree", "remove", "--force", stage)

if __name__ == "__main__":
    main()
