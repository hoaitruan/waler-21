"""Manifest-driven model storage, SHA-256 verification, and on-demand download."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from snaptext.config import get_project_root


@dataclass(frozen=True)
class ModelFileSpec:
    path: str
    url: str
    sha256: str
    size: int = 0


@dataclass(frozen=True)
class ModelEntry:
    name: str
    group: str
    required: bool
    version: str
    license: str
    description: str
    files: list[ModelFileSpec]


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute hex SHA-256 checksum of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class ModelManager:
    """Manages models inside ./models/ using ./models/manifest.json."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or get_project_root()).resolve()
        self.models_dir = self.root / "models"
        self.manifest_path = self.models_dir / "manifest.json"

    def load_manifest(self) -> dict[str, ModelEntry]:
        if not self.manifest_path.exists():
            raise FileNotFoundError(f"Model manifest not found: {self.manifest_path}")
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        entries: dict[str, ModelEntry] = {}
        for name, item in raw.get("models", {}).items():
            files = [
                ModelFileSpec(
                    path=f["path"],
                    url=f["url"],
                    sha256=f.get("sha256", ""),
                    size=int(f.get("size", 0)),
                )
                for f in item.get("files", [])
            ]
            entries[name] = ModelEntry(
                name=name,
                group=item.get("group", name),
                required=bool(item.get("required", False)),
                version=item.get("version", "unknown"),
                license=item.get("license", "unknown"),
                description=item.get("description", ""),
                files=files,
            )
        return entries

    def resolve_file(self, rel_path: str) -> Path:
        return (self.models_dir / rel_path).resolve()

    def verify_model(self, name: str) -> tuple[bool, list[str]]:
        """Verify all files for a model exist and match their SHA-256 checksums."""
        entries = self.load_manifest()
        if name not in entries:
            return False, [f"Unknown model: {name}"]
        issues: list[str] = []
        for spec in entries[name].files:
            fpath = self.resolve_file(spec.path)
            if not fpath.exists():
                issues.append(f"Missing: {spec.path}")
                continue
            if spec.sha256 and spec.sha256 != "PENDING_VERIFY":
                actual = sha256_file(fpath)
                if actual.lower() != spec.sha256.lower():
                    issues.append(
                        f"Checksum mismatch for {spec.path}: expected {spec.sha256[:12]}..., got {actual[:12]}..."
                    )
        return len(issues) == 0, issues

    def verify_all(self, *, required_only: bool = True) -> dict[str, tuple[bool, list[str]]]:
        entries = self.load_manifest()
        results: dict[str, tuple[bool, list[str]]] = {}
        for name, entry in entries.items():
            if required_only and not entry.required:
                continue
            results[name] = self.verify_model(name)
        return results

    def download_model(
        self,
        name: str,
        *,
        force: bool = False,
        progress_cb: Callable[[str, int, int], None] | None = None,
    ) -> list[Path]:
        """Download files for a model entry into ./models/ and verify checksums."""
        entries = self.load_manifest()
        if name not in entries:
            raise KeyError(f"Unknown model: {name}")
        entry = entries[name]
        downloaded: list[Path] = []

        with httpx.Client(follow_redirects=True, timeout=120.0) as client:
            for spec in entry.files:
                dest = self.resolve_file(spec.path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists() and not force:
                    if not spec.sha256 or spec.sha256 == "PENDING_VERIFY":
                        downloaded.append(dest)
                        continue
                    if sha256_file(dest).lower() == spec.sha256.lower():
                        downloaded.append(dest)
                        continue

                tmp = dest.with_suffix(dest.suffix + ".part")
                with client.stream("GET", spec.url) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length", spec.size or 0))
                    written = 0
                    with tmp.open("wb") as out:
                        for chunk in resp.iter_bytes(chunk_size=65536):
                            out.write(chunk)
                            written += len(chunk)
                            if progress_cb:
                                progress_cb(spec.path, written, total)

                if spec.sha256 and spec.sha256 != "PENDING_VERIFY":
                    actual = sha256_file(tmp)
                    if actual.lower() != spec.sha256.lower():
                        tmp.unlink(missing_ok=True)
                        raise ValueError(
                            f"SHA-256 mismatch after downloading {spec.path}: "
                            f"expected {spec.sha256}, got {actual}"
                        )
                tmp.replace(dest)
                downloaded.append(dest)
        return downloaded

    def update_manifest_checksums(self) -> dict[str, str]:
        """Pin exact SHA-256 and byte sizes in manifest.json for all downloaded files."""
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        updated: dict[str, str] = {}
        for model_data in raw.get("models", {}).values():
            for fspec in model_data.get("files", []):
                fpath = self.resolve_file(fspec["path"])
                if fpath.exists():
                    digest = sha256_file(fpath)
                    fspec["sha256"] = digest
                    fspec["size"] = fpath.stat().st_size
                    updated[fspec["path"]] = digest
        self.manifest_path.write_text(
            json.dumps(raw, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return updated
