# NoMesh scratch recovery: 0.8.8-based test build

This is a candidate build of the compatibility layer, **not the game**. It has not been validated in gameplay on a physical RX 5600 XT. There is no certified frame rate, lighting fix, or claim that all crashes are resolved.

## Changes

- Previously, if the renderer could not allocate even its smallest mesh scratch pool once, every later mesh draw in that session could still see the cached failure. A healthy device may now retry after 1 second, backing off to at most one attempt per minute; a successful pool is reused. Device removal and unavailable pipeline state do not trigger repeated allocations.
- During initialization, the pool takes current local DXGI headroom into account, not just physical VRAM or total budget. It prefers fewer slots before reducing the geometry capacity of a slot; the smallest ring remains a last resort when Windows' advisory budget is already exhausted.
- The VRAM banner distinguishes exceeding a process budget from approaching it. The general recovery hint no longer recommends NVIDIA DLSS on an AMD card. Other causes of indoor overexposure and missing assets remain under investigation.
- The optional PowerShell launcher retains the selected console and honors an explicit auto stream budget after a manual setting. These script fixes do not change another launcher's command line. The metrics tools reject non-comparable samples or restarted counters.

## Windows candidate

The build produces matching `vodka.exe` and `vodka-launcher.exe` for the upstream 0.8.8 runtime directory. It does not redistribute third-party runtimes, the title, credentials, or saves. Stage the build in a **separate copy** of a working 0.8.8 runtime with its existing shader and runtime files. Keep the original unchanged. Use the fork's matching executable, not an existing launcher entry that still targets the previous executable. The packaged PowerShell launcher is optional. Exact source (including shader sources) and both archive checksums accompany the artifact.

For hardware acceptance compare the same save/scene, graphics settings, resolution, and warmed shader cache between versions. Check missing meshes, lighting and crashes separately from frame time; compare gameplay rather than loading screens, and measure base FPS with frame generation **off**. A software-adapter or fixture pass is not equivalent to this test.
