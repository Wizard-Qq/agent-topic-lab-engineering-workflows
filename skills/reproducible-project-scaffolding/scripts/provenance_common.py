"""Shared provenance snapshots and release evidence helpers."""

from __future__ import annotations

import hashlib
import json
import os
import tarfile
from pathlib import Path
from typing import Any

REQUIRED_LOCK_PATHS = [
    "env/conda-lock.yml",
    "python/uv.lock",
    "R/renv.lock",
    "containers/base-image.lock.json",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def project_root(path: str | Path) -> Path:
    current = Path(path).expanduser().resolve()
    current = current.parent if current.is_file() else current
    for candidate in [current, *current.parents]:
        if (candidate / ".harness" / "project.toml").is_file():
            return candidate
    raise FileNotFoundError("Cannot locate .harness/project.toml")


def path_label(path: Path, root: Path) -> tuple[str, bool]:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix(), False
    except ValueError:
        return f"external://{path.name}", True


def snapshot(path: Path, root: Path, max_hash_bytes: int, max_files: int) -> dict[str, Any]:
    label, external = path_label(path, root)
    if not path.exists() and not path.is_symlink():
        return {"path": label, "external": external, "exists": False}
    if path.is_symlink():
        return {
            "path": label,
            "external": external,
            "exists": True,
            "type": "symlink",
            "target": os.readlink(path),
            "hash_status": "not-followed",
        }
    if path.is_file():
        size = path.stat().st_size
        digest = sha256_file(path) if size <= max_hash_bytes else None
        return {
            "path": label,
            "external": external,
            "exists": True,
            "type": "file",
            "size_bytes": size,
            "sha256": digest,
            "hash_status": "ok" if digest else "size_limit",
        }
    files: list[dict[str, Any]] = []
    truncated = False
    for child in sorted(path.rglob("*")):
        if child.is_symlink():
            files.append(snapshot(child, root, max_hash_bytes, max_files))
        elif child.is_file():
            files.append(snapshot(child, root, max_hash_bytes, max_files))
        if len(files) >= max_files:
            truncated = True
            break
    canonical = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    complete = not truncated and all(item.get("hash_status") in {"ok", "not-followed"} for item in files)
    return {
        "path": label,
        "external": external,
        "exists": True,
        "type": "directory",
        "files": files,
        "file_count": len(files),
        "truncated": truncated,
        "complete": complete,
        "manifest_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def snapshot_is_complete(item: dict[str, Any]) -> bool:
    if item.get("exists") is not True:
        return False
    if item.get("external"):
        return False
    if item.get("type") == "file":
        return item.get("hash_status") == "ok" and bool(item.get("sha256"))
    if item.get("type") == "directory":
        return item.get("truncated") is False and item.get("complete") is True and bool(item.get("manifest_sha256"))
    return False


def snapshot_matches(recorded: dict[str, Any], current: dict[str, Any]) -> bool:
    keys = {"path", "external", "exists", "type", "size_bytes", "sha256", "hash_status", "manifest_sha256", "truncated", "complete", "file_count"}
    return all(recorded.get(key) == current.get(key) for key in keys if key in recorded or key in current)


def lock_snapshots(root: Path, max_hash_bytes: int) -> list[dict[str, Any]]:
    return [snapshot(root / relative, root, max_hash_bytes, 1) for relative in REQUIRED_LOCK_PATHS]


def lock_hash_map(items: list[dict[str, Any]]) -> dict[str, str]:
    return {
        str(item.get("path")): str(item.get("sha256"))
        for item in items
        if item.get("exists") is True and item.get("sha256")
    }


def validate_ro_crate(path: Path, run_id: str) -> tuple[bool, list[str]]:
    errors: list[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, [f"invalid JSON: {exc}"]
    if data.get("@context") != "https://w3id.org/ro/crate/1.1/context":
        errors.append("unexpected RO-Crate context")
    graph = data.get("@graph")
    if not isinstance(graph, list):
        errors.append("@graph must be an array")
        return False, errors
    ids = {item.get("@id") for item in graph if isinstance(item, dict)}
    for required in {"ro-crate-metadata.json", "./", "#run", "run.json"}:
        if required not in ids:
            errors.append(f"missing graph entity {required}")
    run_nodes = [item for item in graph if isinstance(item, dict) and item.get("@id") == "#run"]
    if run_nodes and run_id not in str(data):
        errors.append("run id is not represented in crate metadata")
    return not errors, errors


def inspect_oci_attestations(path: Path) -> dict[str, Any]:
    """Validate OCI descriptor links and inspect only referenced attestation statements."""

    errors: list[str] = []
    predicate_types: set[str] = set()
    image_manifest_digests: set[str] = set()
    attestation_references: set[str] = set()
    verified_blobs = 0

    def normalize_member(name: str) -> str:
        normalized = name.lstrip("./")
        if not normalized or normalized.startswith("/") or ".." in Path(normalized).parts:
            raise ValueError(f"unsafe OCI member path: {name}")
        return normalized

    try:
        with tarfile.open(path, "r:*") as archive:
            members: dict[str, tarfile.TarInfo] = {}
            for member in archive.getmembers():
                normalized = normalize_member(member.name)
                if normalized in members:
                    errors.append(f"duplicate OCI member: {normalized}")
                members[normalized] = member

            def read_member(name: str, max_bytes: int = 64 * 1024 * 1024) -> bytes:
                member = members.get(name)
                if member is None or not member.isfile():
                    raise ValueError(f"missing OCI file: {name}")
                if member.size > max_bytes:
                    raise ValueError(f"OCI file exceeds size limit: {name}")
                handle = archive.extractfile(member)
                if handle is None:
                    raise ValueError(f"cannot read OCI file: {name}")
                return handle.read()

            def read_descriptor(descriptor: dict[str, Any]) -> tuple[str, dict[str, Any]]:
                nonlocal verified_blobs
                digest = str(descriptor.get("digest", ""))
                if not digest.startswith("sha256:") or len(digest) != 71:
                    raise ValueError(f"invalid OCI descriptor digest: {digest}")
                hex_digest = digest.split(":", 1)[1]
                if any(character not in "0123456789abcdef" for character in hex_digest):
                    raise ValueError(f"invalid OCI SHA-256 digest: {digest}")
                blob_name = f"blobs/sha256/{hex_digest}"
                raw = read_member(blob_name)
                if hashlib.sha256(raw).hexdigest() != hex_digest:
                    raise ValueError(f"OCI blob digest mismatch: {digest}")
                declared_size = descriptor.get("size")
                if not isinstance(declared_size, int) or declared_size != len(raw):
                    raise ValueError(f"OCI blob size mismatch: {digest}")
                try:
                    document = json.loads(raw.decode("utf-8"))
                except Exception as exc:
                    raise ValueError(f"OCI descriptor is not JSON: {digest}: {exc}") from exc
                if not isinstance(document, dict):
                    raise ValueError(f"OCI descriptor JSON must be an object: {digest}")
                verified_blobs += 1
                return digest, document

            layout = json.loads(read_member("oci-layout").decode("utf-8"))
            if not isinstance(layout, dict) or layout.get("imageLayoutVersion") != "1.0.0":
                raise ValueError("OCI layout must declare imageLayoutVersion 1.0.0")
            index = json.loads(read_member("index.json").decode("utf-8"))
            if not isinstance(index, dict) or index.get("schemaVersion") != 2:
                raise ValueError("OCI index.json must use schemaVersion 2")
            manifests = index.get("manifests")
            if not isinstance(manifests, list) or not manifests:
                raise ValueError("OCI index must contain at least one manifest descriptor")

            attestation_documents: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for descriptor in manifests:
                if not isinstance(descriptor, dict):
                    errors.append("OCI index contains a non-object descriptor")
                    continue
                try:
                    digest, document = read_descriptor(descriptor)
                except Exception as exc:
                    errors.append(str(exc))
                    continue
                annotations = descriptor.get("annotations") if isinstance(descriptor.get("annotations"), dict) else {}
                platform_value = descriptor.get("platform") if isinstance(descriptor.get("platform"), dict) else {}
                reference_type = str(annotations.get("vnd.docker.reference.type", ""))
                artifact_type = str(descriptor.get("artifactType", document.get("artifactType", "")))
                is_attestation = (
                    reference_type == "attestation-manifest"
                    or "attestation" in artifact_type.lower()
                    or (
                        platform_value.get("os") == "unknown"
                        and platform_value.get("architecture") == "unknown"
                    )
                )
                if is_attestation:
                    reference = str(annotations.get("vnd.docker.reference.digest", ""))
                    if reference:
                        attestation_references.add(reference)
                    attestation_documents.append((descriptor, document))
                else:
                    if (
                        document.get("schemaVersion") != 2
                        or not isinstance(document.get("config"), dict)
                        or not isinstance(document.get("layers"), list)
                    ):
                        errors.append("image manifest has an invalid OCI manifest structure")
                        continue
                    image_manifest_digests.add(digest)

            for descriptor, manifest in attestation_documents:
                if manifest.get("schemaVersion") != 2 or not isinstance(manifest.get("layers"), list):
                    errors.append("attestation manifest has an invalid OCI manifest structure")
                    continue
                annotations = descriptor.get("annotations") if isinstance(descriptor.get("annotations"), dict) else {}
                reference = str(annotations.get("vnd.docker.reference.digest", ""))
                if not reference or reference not in image_manifest_digests:
                    errors.append("attestation manifest is not linked to an image manifest in the OCI index")
                    continue
                for layer in manifest.get("layers", []):
                    if not isinstance(layer, dict):
                        errors.append("attestation manifest contains a non-object layer descriptor")
                        continue
                    try:
                        _, statement = read_descriptor(layer)
                    except Exception as exc:
                        errors.append(str(exc))
                        continue
                    statement_type = str(statement.get("_type", ""))
                    if "in-toto.io/Statement" not in statement_type or not isinstance(statement.get("subject"), list):
                        errors.append("attestation layer is not a valid in-toto statement")
                        continue
                    predicate_type = statement.get("predicateType")
                    if isinstance(predicate_type, str):
                        predicate_types.add(predicate_type)

    except Exception as exc:
        errors.append(str(exc))

    lowered = "\n".join(sorted(predicate_types)).lower()
    provenance_verified = "slsa" in lowered or "provenance" in lowered
    sbom_verified = "spdx" in lowered or "cyclonedx" in lowered or "sbom" in lowered
    archive_valid = bool(image_manifest_digests) and bool(attestation_references) and not errors
    return {
        "archive_valid": archive_valid,
        "verified_blob_count": verified_blobs,
        "image_manifest_digests": sorted(image_manifest_digests),
        "attestation_references": sorted(attestation_references),
        "predicate_types": sorted(predicate_types),
        "provenance_verified": archive_valid and provenance_verified,
        "sbom_verified": archive_valid and sbom_verified,
        "errors": errors,
    }

