import json
from pathlib import Path

from snaptext.core.model_manager import ModelManager, sha256_file


def test_model_manager_verify_and_checksum_mismatch(tmp_path: Path):
    models_dir = tmp_path / "models"
    (models_dir / "det").mkdir(parents=True)
    sample = models_dir / "det" / "dummy.onnx"
    sample.write_bytes(b"hello-onnx-model")
    digest = sha256_file(sample)

    manifest = {
        "schema_version": 1,
        "models": {
            "dummy_det": {
                "group": "det",
                "required": True,
                "version": "1.0",
                "license": "Apache-2.0",
                "description": "Test model",
                "files": [
                    {
                        "path": "det/dummy.onnx",
                        "url": "https://example.invalid/dummy.onnx",
                        "sha256": digest,
                        "size": sample.stat().st_size,
                    }
                ],
            }
        },
    }
    (models_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    mgr = ModelManager(root=tmp_path)
    ok, issues = mgr.verify_model("dummy_det")
    assert ok is True
    assert issues == []

    # Corrupt the file and re-verify
    sample.write_bytes(b"corrupted-bytes")
    ok2, issues2 = mgr.verify_model("dummy_det")
    assert ok2 is False
    assert any("Checksum mismatch" in msg for msg in issues2)
