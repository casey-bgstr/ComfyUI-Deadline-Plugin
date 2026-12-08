# Changelog

## bgstr-custom 1.0.0 (2026-12-08)

The BGSTR fork of ComfyUI-Deadline-Plugin, based on upstream 1.1.2. It renders an image sequence in frame chunks spread across the farm.

### How it works
1. **Submit:** the `Submit to Deadline` node saves the workflow next to the project in `<output>\_deadline\<job>_<id>_api.json`. It also saves `..._workflow.json`, which you can drag back into ComfyUI. The node then submits one Deadline job, using `Frames=<first>-<last>` and `ChunkSize=<chunk_size>`.
2. **Load:** each Worker loads that JSON straight from the output folder.
3. **Render:** each task sets the VHS loader's skip and cap inputs so the loader reads only that task's frames. The task saves its frames to `_deadline\tmp\<job>\task_<n>` and then renames them into the output folder as `<prefix>_<frame>.<ext>`, padded to 5 digits and numbered with true frame numbers.

### Added
- Sequence mode for `VHS_LoadImagesPath`, `VHS_LoadVideoPath` and `VHS_LoadVideo`.
  - Every VHS loader in the workflow gets the same chunk, so a plate and its matte stay in sync.
  - The loader's own `skip_first_*`, `select_every_nth` and `*_load_cap` settings still apply. They set the overall range, and the chunks are cut from inside it.
- Frame range detection at submit time.
  - Image folders are counted with the same rule VHS uses, and the first output frame takes the source numbering (`plate_1001.png` gives frame 1001).
  - Video is counted with OpenCV, and output numbering starts at 0.
- New optional inputs on the submit node:
  - `frame_count`: 0 counts frames automatically. Any other value overrides the count.
  - `first_frame`: -1 uses the source numbering. Any other value sets the number of the first output frame.
- A video output, such as a VHS Video Combine set to save output, makes one file per chunk, named `<prefix>_<first>-<last>.<ext>`.
- `scripts\deploy_bgstr.ps1` and `scripts\deploy_bgstr.bat` deploy the plugin to `\\10.20.1.5\DeadlineRepository\custom\plugins\ComfyUI`.
  - Before copying, they back up the current plugin to `custom\plugins\_backups\ComfyUI_<timestamp>`.
  - `-DryRun` previews the changes without copying anything.
- `tests\test_sequence_chunks.py`.

### Changed
- `plugins\ComfyUI\ComfyUI.py` starts with `#!/usr/bin/env python3`. Without that line, Deadline 10.1 ran the plugin as Python 2 and failed with `SyntaxError ... get_distributed_config_for_plugin(plugin) -> Tuple[...]`.
- `chunk_size` now means frames per task. The default is 10.
- A workflow with no VHS sequence loader is submitted as a single-task job.
- Workers may load workflow JSON from the job output folder as well as from the job's auxiliary files.
- A `VHS_LoadImagesPath` folder on a mapped drive is converted to its UNC path at submit time. The folder must be inside the plugin's Allowed Storage Locations.

### Removed
- The `batch_count` input and seed variations. In sequence mode, `DeadlineSeed` keeps its base seed on every task, so all chunks use the same seed.
- Spool submissions. The submit node now refuses them.

### Notes and limits
- Chunks are rendered separately, so temporal models such as AnimateDiff or Wan lose context at chunk boundaries. Use chunking for per-frame work like upscaling, relighting, depth or matting, or set a chunk size that covers the whole shot.
- If a chunk saves a different number of images than it was given frames, the task fails and nothing is renamed. If the source turns out to be shorter than the detected range, set `frame_count`.
- The skip, cap and every-nth inputs on the loader must be typed into the node. They cannot be connected from other nodes.
- Deploy `deadline_submit.py` to every artist's `ComfyUI\custom_nodes\ComfyUI-Deadline-Plugin` as well. The deploy script only updates the farm repository.
