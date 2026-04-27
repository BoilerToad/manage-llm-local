# Local LLM Model Management System

This project keeps one registry for model families, version history, and physical artifact locations across a fast local SSD and an external archive.

## What This Repo Does

- inventories local Ollama and Hugging Face caches into a single local registry file
- tracks immutable model versions and hashed artifacts
- records where artifacts live across managed local storage and an external archive
- supports moving registered artifacts between local SSD and archive storage
- includes a test suite and a single validation report runner

## Registry shape

The tracked template is `models.example.yaml`. Your live machine-specific registry should live in `models.local.yaml`.

The registry format is intentionally normalized:

- `models`: stable logical model IDs such as `qwen3-8b-instruct`
- `versions`: time-stamped or release-specific snapshots of a model
- `artifacts`: physical assets keyed by `sha256`, shared across versions when the bits match
- `locations`: where an artifact currently lives, including managed storage paths and discovered cache paths

That layout gives you:

- multiple versions of the same model over time
- reproducible experiment references by version ID and artifact hash
- dedupe across workflows because the same artifact hash can be referenced by more than one version
- support for file artifacts like GGUF and directory artifacts like Hugging Face snapshots or Ollama exports

## Commands

Rebuild `models.local.yaml` from your local Ollama and Hugging Face caches:

```bash
scripts/rebuild-model-registry
```

Run the inventory, syntax checks, and tests in one report:

```bash
./scripts/test-report
```

List registered models and versions from `models.local.yaml`:

```bash
bin/modelctl list
```

Inspect a file or directory hash:

```bash
bin/modelctl hash /path/to/model-or-snapshot
```

Register a new artifact and attach it to a version:

```bash
bin/modelctl register \
  qwen3-8b-instruct \
  qwen3-8b-instruct-2026-04-26 \
  gguf \
  /path/to/external-archive/llm-model-archive/qwen3-8b-instruct/qwen3-8b-instruct-2026-04-26/gguf/Qwen3-8B-Instruct-Q4_K_M.gguf \
  --storage archive \
  --quantization Q4_K_M \
  --source-workflow huggingface \
  --source-repo Qwen/Qwen3-8B-Instruct-GGUF \
  --source-revision main
```

Pull an artifact from external archive to local SSD:

```bash
scripts/pull-model qwen3-8b-instruct qwen3-8b-instruct-2026-04-26 gguf
```

Push an artifact back to external archive:

```bash
scripts/push-model qwen3-8b-instruct qwen3-8b-instruct-2026-04-26 gguf
```

## Workflow

1. Refresh the registry from your local caches with `scripts/rebuild-model-registry`.
2. Review `models.local.yaml` and decide which artifacts should be part of managed local storage versus archive storage.
3. Register or update managed artifact locations with `bin/modelctl register ... --storage local|archive`.
4. Move registered artifacts between local SSD and the external archive with `scripts/pull-model` and `scripts/push-model`.
5. Run `./scripts/test-report` after changes to confirm the tooling still behaves as expected.

## Important Notes

- `models.example.yaml` is safe to commit. `models.local.yaml` is ignored and meant for your real machine-specific inventory.
- `scripts/rebuild-model-registry` inventories what exists in your local Ollama and Hugging Face caches. It does not move files into the managed `local_root` or `archive_root` by itself.
- `scripts/pull-model` and `scripts/push-model` work with artifacts that already have managed `local` and `archive` locations recorded in `models.local.yaml`.
- The validation report currently provides test success rate, syntax/compile checks, and validation coverage across managed code files.
- Line-by-line Python coverage is not included unless `coverage.py` is installed locally.

## Conventions

- Use a stable `model.id` for the logical family you experiment with.
- Use immutable `version.id` values, ideally date-based or upstream-release-based.
- Treat `artifacts[*].sha256` as the source of truth for reproducibility.
- Keep archive paths versioned on external storage and local paths optimized for current working sets.
- Register every new downloaded or converted artifact immediately so hashes and locations stay current.
- Regenerate `models.local.yaml` after adding or removing models in Ollama or Hugging Face so the registry stays aligned with the local caches.
