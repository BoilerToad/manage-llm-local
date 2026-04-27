import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DISCOVER_SCRIPT = REPO_ROOT / "scripts" / "discover-local-models"
REBUILD_SCRIPT = REPO_ROOT / "scripts" / "rebuild-model-registry"


class DiscoveryScriptTests(unittest.TestCase):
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

    def build_fixture_tree(self, root: Path):
        ollama_root = root / "ollama"
        hf_root = root / "hf"

        manifest_path = (
            ollama_root
            / "manifests"
            / "registry.ollama.ai"
            / "library"
            / "demo-model"
            / "latest"
        )
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(
                {
                    "schemaVersion": 2,
                    "config": {"digest": "sha256:config123", "size": 12},
                    "layers": [
                        {
                            "mediaType": "application/vnd.ollama.image.model",
                            "digest": "sha256:feedface1234567890",
                            "size": 42,
                        }
                    ],
                }
            )
        )

        snapshot_dir = (
            hf_root
            / "models--org--demo-gguf"
            / "snapshots"
            / "abcdef1234567890"
        )
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        (snapshot_dir / "demo-Q4_K_M.gguf").write_bytes(b"gguf-data")

        refs_dir = hf_root / "models--org--demo-gguf" / "refs"
        refs_dir.mkdir(parents=True, exist_ok=True)
        (refs_dir / "main").write_text("abcdef1234567890")

        return ollama_root, hf_root

    def test_discover_local_models_builds_registry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            output_path = root / "generated-models.yaml"
            ollama_root, hf_root = self.build_fixture_tree(root)

            env = {
                "MODEL_DISCOVERY_OUTPUT_PATH": str(output_path),
                "OLLAMA_MODELS_ROOT": str(ollama_root),
                "HUGGINGFACE_HUB_ROOT": str(hf_root),
            }
            result = self.run_cmd([str(DISCOVER_SCRIPT)], env=env)
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertTrue(output_path.exists())

            data = self.load_yaml(output_path)
            self.assertEqual(data["schema_version"], 1)
            self.assertEqual(data["discovery"]["ollama_root"], str(ollama_root))
            self.assertEqual(data["discovery"]["huggingface_root"], str(hf_root))

            models = {model["id"]: model for model in data["models"]}
            self.assertIn("demo-model", models)
            self.assertIn("org-demo-gguf", models)

            hf_model = models["org-demo-gguf"]
            self.assertEqual(hf_model["versions"][0]["tags"], ["huggingface", "main"])

            artifacts = {artifact["format"]: artifact for artifact in data["artifacts"]}
            self.assertIn("ollama", artifacts)
            self.assertIn("gguf", artifacts)
            self.assertEqual(artifacts["gguf"]["quantization"], "Q4_K_M")

    def test_rebuild_model_registry_wrapper_uses_env_overrides(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            output_path = root / "wrapped-output.yaml"
            ollama_root, hf_root = self.build_fixture_tree(root)

            env = {
                "MODEL_DISCOVERY_OUTPUT_PATH": str(output_path),
                "OLLAMA_MODELS_ROOT": str(ollama_root),
                "HUGGINGFACE_HUB_ROOT": str(hf_root),
            }
            result = self.run_cmd([str(REBUILD_SCRIPT)], env=env)
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertTrue(output_path.exists())

            data = self.load_yaml(output_path)
            model_ids = sorted(model["id"] for model in data["models"])
            self.assertEqual(model_ids, ["demo-model", "org-demo-gguf"])
