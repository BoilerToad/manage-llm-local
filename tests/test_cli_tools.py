import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
MODELCTL = REPO_ROOT / "bin" / "modelctl"
PULL_SCRIPT = REPO_ROOT / "scripts" / "pull-model"
PUSH_SCRIPT = REPO_ROOT / "scripts" / "push-model"


class CLIToolTests(unittest.TestCase):
    def parse_yaml_text(self, yaml_text: str):
        result = subprocess.run(
            [
                "ruby",
                "-e",
                "require 'yaml'; require 'json'; puts JSON.dump(YAML.safe_load(ARGF.read))",
            ],
            cwd=REPO_ROOT,
            text=True,
            input=yaml_text,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        return json.loads(result.stdout)

    def load_yaml(self, path: Path):
        result = self.run_cmd(
            [
                "ruby",
                "-e",
                "require 'yaml'; require 'json'; puts JSON.dump(YAML.load_file(ARGV[0]))",
                str(path),
            ]
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        return json.loads(result.stdout)

    def run_cmd(self, cmd, *, env=None, cwd=REPO_ROOT):
        merged_env = os.environ.copy()
        if env:
            merged_env.update(env)
        return subprocess.run(
            cmd,
            cwd=cwd,
            env=merged_env,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_ruby_and_shell_syntax(self):
        for script in (MODELCTL, REPO_ROOT / "scripts" / "discover-local-models"):
            result = self.run_cmd(["ruby", "-c", str(script)])
            self.assertEqual(result.returncode, 0, msg=result.stderr or result.stdout)

        for script in (PULL_SCRIPT, PUSH_SCRIPT, REPO_ROOT / "scripts" / "rebuild-model-registry"):
            result = self.run_cmd(["bash", "-n", str(script)])
            self.assertEqual(result.returncode, 0, msg=result.stderr or result.stdout)

    def test_modelctl_hash_reports_file_sha(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            sample = Path(temp_dir) / "sample.gguf"
            sample.write_bytes(b"hello model")

            result = self.run_cmd([str(MODELCTL), "hash", str(sample)])
            self.assertEqual(result.returncode, 0, msg=result.stderr)

            data = self.parse_yaml_text(result.stdout)
            self.assertEqual(data["artifact_type"], "file")
            self.assertEqual(data["size_bytes"], len(b"hello model"))
            self.assertEqual(data["sha256"], hashlib.sha256(b"hello model").hexdigest())

    def test_modelctl_register_and_wrapper_push_pull(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            local_root = root / "local-models"
            archive_root = root / "archive-models"
            manifests_root = root / "manifests"
            local_root.mkdir()
            archive_root.mkdir()
            manifests_root.mkdir()

            local_copy = local_root / "test-model" / "v1" / "gguf" / "tiny.gguf"
            local_copy.parent.mkdir(parents=True, exist_ok=True)
            local_copy.write_bytes(b"tiny artifact")

            registry_path = root / "models.yaml"
            registry = {
                "schema_version": 1,
                "storage": {
                    "local_root": str(local_root),
                    "archive_root": str(archive_root),
                    "manifests_root": str(manifests_root),
                },
                "defaults": {"verification": "sha256", "copy_mode": "copy"},
                "models": [
                    {
                        "id": "test-model",
                        "family": "test-model",
                        "display_name": "Test Model",
                        "versions": [
                            {
                                "id": "v1",
                                "created_at": "2026-04-26T00:00:00Z",
                                "source": {"workflow": "huggingface", "repo": "org/test", "revision": "abc123"},
                                "tags": ["baseline"],
                                "artifacts": [],
                            }
                        ],
                    }
                ],
                "artifacts": [],
            }
            registry_path.write_text(json.dumps(registry))

            env = {"MODEL_REGISTRY_PATH": str(registry_path)}
            register = self.run_cmd(
                [
                    str(MODELCTL),
                    "register",
                    "test-model",
                    "v1",
                    "gguf",
                    str(local_copy),
                    "--storage",
                    "local",
                    "--quantization",
                    "Q4_K_M",
                ],
                env=env,
            )
            self.assertEqual(register.returncode, 0, msg=register.stderr)

            self.assertTrue(local_copy.exists())

            push = self.run_cmd([str(PUSH_SCRIPT), "test-model", "v1", "gguf"], env=env)
            self.assertEqual(push.returncode, 0, msg=push.stderr)

            archive_copy = archive_root / "test-model" / "v1" / "gguf" / "tiny.gguf"
            self.assertTrue(archive_copy.exists())
            self.assertEqual(archive_copy.read_bytes(), b"tiny artifact")

            local_copy.unlink()
            self.assertFalse(local_copy.exists())

            pull = self.run_cmd([str(PULL_SCRIPT), "test-model", "v1", "gguf"], env=env)
            self.assertEqual(pull.returncode, 0, msg=pull.stderr)
            self.assertTrue(local_copy.exists())
            self.assertEqual(local_copy.read_bytes(), b"tiny artifact")

            updated_registry = self.load_yaml(registry_path)
            self.assertEqual(len(updated_registry["artifacts"]), 1)
            artifact = updated_registry["artifacts"][0]
            storages = sorted(location["storage"] for location in artifact["locations"])
            self.assertEqual(storages, ["archive", "local"])
