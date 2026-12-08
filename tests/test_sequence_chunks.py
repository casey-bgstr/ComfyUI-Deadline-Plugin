"""BGSTR sequence mode: submit-side frame planning and worker-side chunk rendering."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import deadline_submit
from deadline_submit import DeadlineCommandHelper, DeadlineJobSubmitter, DeadlineSubmitNode, SequencePlanner
from test_reuse_endpoint import ComfyUIError, new_plugin


def images_loader(directory, skip=0, cap=0, nth=1):
    return {"class_type": "VHS_LoadImagesPath", "inputs": {
        "directory": str(directory), "skip_first_images": skip, "image_load_cap": cap, "select_every_nth": nth}}


def make_sequence(folder, first, count):
    folder.mkdir(parents=True, exist_ok=True)
    for frame in range(first, first + count):
        (folder / f"plate_{frame:04d}.png").write_bytes(b"x")
    (folder / "notes.txt").write_text("not an image")


class SequencePlannerTests(unittest.TestCase):
    def plan(self, root, prompt, **kwargs):
        settings = {"input_roots": [str(root)], "output_roots": [str(root)], "drive_mappings": {}}
        with patch.object(DeadlineCommandHelper, "get_farm_settings", return_value=settings):
            return SequencePlanner(str(root / "staged")).plan(prompt, **kwargs)

    def test_image_folder_range_uses_source_numbering(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_sequence(root / "plates", 1001, 48)
            plan = self.plan(root, {"1": images_loader(root / "plates")})
            self.assertEqual((plan["first"], plan["last"], plan["count"]), (1001, 1048, 48))

    def test_node_skip_nth_and_cap_are_respected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_sequence(root / "plates", 0, 100)
            plan = self.plan(root, {"1": images_loader(root / "plates", skip=10, nth=2)})
            self.assertEqual((plan["first"], plan["count"]), (10, 45))
            plan = self.plan(root, {"1": images_loader(root / "plates", skip=10, cap=20)})
            self.assertEqual(plan["count"], 20)

    def test_overrides_and_no_loader(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_sequence(root / "plates", 1, 10)
            plan = self.plan(root, {"1": images_loader(root / "plates")}, frame_count=4, first_frame=0)
            self.assertEqual((plan["first"], plan["last"]), (0, 3))
            self.assertIsNone(self.plan(root, {"1": {"class_type": "LoadImage", "inputs": {}}}))

    def test_linked_chunk_inputs_and_unapproved_folders_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as other:
            root = Path(temp)
            make_sequence(root / "plates", 1, 10)
            linked = images_loader(root / "plates")
            linked["inputs"]["skip_first_images"] = ["5", 0]
            with self.assertRaisesRegex(ValueError, "typed into the node"):
                self.plan(root, {"1": linked})
            make_sequence(Path(other) / "plates", 1, 10)
            with self.assertRaisesRegex(ValueError, "Allowed Storage Locations"):
                self.plan(root, {"1": images_loader(Path(other) / "plates")})


class SequenceSubmissionTests(unittest.TestCase):
    def test_job_and_plugin_info_and_workflow_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = dict(chunk_size=10, priority=50, pool="none", group="none", job_name="Shot 010 / relight",
                          output_directory=str(root / "out"), input_directory=str(root / "in"),
                          input_manifest=str(root / "m.json"), submission_id="abc123",
                          sequence={"first": 1001, "last": 1048, "count": 48},
                          standard_workflow={"nodes": []})
            submitter = DeadlineJobSubmitter({"1": {"class_type": "SaveImage", "inputs": {}}}, config)
            (root / "job").mkdir()
            job_info, plugin_info, aux = submitter._create_submission_files(str(root / "job"))
            self.assertEqual(aux, [])
            job = dict(line.split("=", 1) for line in Path(job_info).read_text(encoding="utf-8").splitlines())
            plugin = dict(line.split("=", 1) for line in Path(plugin_info).read_text(encoding="utf-8").splitlines())
            self.assertEqual((job["Frames"], job["ChunkSize"]), ("1001-1048", "10"))
            self.assertEqual((plugin["SequenceMode"], plugin["SequenceFirstFrame"], plugin["BatchMode"]), ("True", "1001", "False"))
            api = Path(plugin["ComfyWorkflowFile"])
            self.assertEqual(api, root / "out" / "_deadline" / "Shot_010_relight_abc123_api.json")
            self.assertEqual(json.loads(api.read_text())["1"]["class_type"], "SaveImage")
            self.assertTrue(Path(plugin["StandardWorkflowFile"]).is_file())

    def test_still_workflow_is_a_single_task(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = dict(chunk_size=10, priority=50, pool="none", group="none", job_name="still",
                          output_directory=str(root / "out"), input_directory=str(root / "in"),
                          input_manifest=str(root / "m.json"), submission_id="abc123")
            path = root / "job.txt"
            DeadlineJobSubmitter({}, config)._write_job_info(str(path))
            job = dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines())
            self.assertEqual((job["Frames"], job["ChunkSize"]), ("0", "1"))

    def test_spool_submissions_are_refused(self):
        with self.assertRaisesRegex(ValueError, "Spool"), \
                patch.object(DeadlineSubmitNode, "_prepare_output_directory", return_value="X"):
            DeadlineSubmitNode().submit_to_deadline("X", 10, 50, "none", "none", "R", prompt={},
                                                    extra_pnginfo={"spoolSubmission": {"submissionId": "a"}})


class WorkerChunkTests(unittest.TestCase):
    def worker(self, output, start, end, first=1001):
        info = {"SequenceMode": True, "SequenceFirstFrame": str(first)}
        plugin = new_plugin(
            comfyui_output_dir=str(output), custom_output_dir_specified=True,
            GetPluginInfoEntryWithDefault=lambda key, default: info.get(key, default),
            GetBooleanPluginInfoEntryWithDefault=lambda key, default: info.get(key, default),
            GetStartFrame=lambda: start, GetEndFrame=lambda: end,
            GetJob=lambda: types.SimpleNamespace(JobId="job42", ChunkSize=10), GetCurrentTaskId=lambda: "2",
        )
        plugin._setup_sequence_chunk()
        return plugin

    def test_loader_and_prefix_rewrite_for_a_chunk(self):
        with tempfile.TemporaryDirectory() as temp:
            plugin = self.worker(Path(temp), 1021, 1030)
            prompt = {"1": images_loader(r"\\nas\plates", skip=4, nth=2),
                      "2": {"class_type": "SaveImage", "inputs": {"filename_prefix": "renders/beauty"}}}
            plugin._apply_sequence_chunk(prompt)
            self.assertEqual(prompt["1"]["inputs"]["skip_first_images"], 4 + 20 * 2)
            self.assertEqual(prompt["1"]["inputs"]["image_load_cap"], 10)
            self.assertEqual(prompt["2"]["inputs"]["filename_prefix"], "_deadline/tmp/job42/task_2/2/beauty")
            self.assertEqual(plugin.sequence_prefixes, {"2": "renders/beauty"})

    def test_outputs_are_renamed_to_true_frame_numbers(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            plugin = self.worker(output, 1021, 1023)
            prompt = {"1": images_loader("x"), "2": {"class_type": "SaveImage", "inputs": {"filename_prefix": "renders/beauty"}}}
            plugin._apply_sequence_chunk(prompt)
            temp_dir = output / "_deadline/tmp/job42/task_2/2"
            temp_dir.mkdir(parents=True)
            images = []
            for counter in range(1, 4):
                name = f"beauty_{counter:05d}_.png"
                (temp_dir / name).write_bytes(str(counter).encode())
                images.append({"filename": name, "subfolder": "_deadline/tmp/job42/task_2/2", "type": "output"})
            plugin._finalize_sequence_outputs({"2": {"images": images}})
            self.assertEqual(sorted(p.name for p in (output / "renders").iterdir()),
                             ["beauty_01021.png", "beauty_01022.png", "beauty_01023.png"])
            self.assertEqual((output / "renders" / "beauty_01023.png").read_bytes(), b"3")
            self.assertFalse((output / "_deadline/tmp/job42/task_2").exists())

    def test_short_chunk_fails_the_task(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            plugin = self.worker(output, 1021, 1030)
            plugin.sequence_prefixes = {"2": "beauty"}
            (output / "a.png").write_bytes(b"x")
            with self.assertRaisesRegex(ComfyUIError, "saved 1 image"):
                plugin._finalize_sequence_outputs({"2": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}})

    def test_workflow_json_in_output_folder_is_loadable(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            workflow = output / "_deadline" / "shot_api.json"
            workflow.parent.mkdir()
            workflow.write_text("{}")
            plugin = new_plugin(comfyui_output_dir=str(output), temp_dir=None, GetDataFilename=lambda: "")
            self.assertEqual(os.path.normcase(plugin._resolve_workflow_file_path(str(workflow))), os.path.normcase(str(workflow)))


if __name__ == "__main__":
    unittest.main()
