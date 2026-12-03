"""Persistence store for untruncated RawEvidenceArtifact records."""

from __future__ import annotations

import re
from pathlib import Path

from hypocode.contracts import RawEvidenceArtifact

_SAFE_ARTIFACT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ArtifactStore:
    """Persists complete RawEvidenceArtifact JSON files under <artifacts_dir>/evidence/."""

    def __init__(self, artifacts_dir: Path | str) -> None:
        self._artifacts_dir = Path(artifacts_dir).resolve()
        self._evidence_dir = self._artifacts_dir / "evidence"
        self._evidence_dir.mkdir(parents=True, exist_ok=True)

    @property
    def artifacts_dir(self) -> Path:
        return self._artifacts_dir

    @property
    def evidence_dir(self) -> Path:
        return self._evidence_dir

    def _validate_artifact_id(self, artifact_id: str) -> str:
        cleaned = artifact_id.strip()
        if not cleaned or ".." in cleaned or not _SAFE_ARTIFACT_ID_RE.fullmatch(cleaned):
            raise ValueError(f"Invalid artifact_id: {artifact_id!r}")
        return cleaned

    def artifact_path(self, artifact_id: str) -> Path:
        valid_id = self._validate_artifact_id(artifact_id)
        filename = valid_id if valid_id.endswith(".json") else f"{valid_id}.json"
        target = (self._evidence_dir / filename).resolve()
        if not target.is_relative_to(self._evidence_dir):
            raise ValueError(f"Artifact path escapes evidence directory: {artifact_id!r}")
        return target

    def save(self, artifact: RawEvidenceArtifact) -> str:
        """Persist a RawEvidenceArtifact to disk and return its artifact_id."""
        self._evidence_dir.mkdir(parents=True, exist_ok=True)
        path = self.artifact_path(artifact.artifact_id)
        payload = artifact.model_dump_json(indent=2)
        path.write_text(payload, encoding="utf-8")
        return artifact.artifact_id

    def load(self, artifact_ref: str | Path) -> RawEvidenceArtifact:
        """Load a RawEvidenceArtifact by artifact_id or direct file path."""
        ref_str = str(artifact_ref).strip()
        if not ref_str:
            raise ValueError("artifact_ref must be non-empty")

        candidate_paths: list[Path] = []

        raw_path = Path(ref_str)
        if raw_path.is_absolute():
            candidate_paths.append(raw_path)
        else:
            if "/" in ref_str or "\\" in ref_str:
                candidate_paths.append((self._artifacts_dir / raw_path).resolve())
                candidate_paths.append(raw_path.resolve())
            else:
                stem = ref_str[:-5] if ref_str.endswith(".json") else ref_str
                if _SAFE_ARTIFACT_ID_RE.fullmatch(stem) and ".." not in stem:
                    candidate_paths.append(self._evidence_dir / f"{stem}.json")
                candidate_paths.append((self._artifacts_dir / raw_path).resolve())
                candidate_paths.append(raw_path.resolve())

        for path in candidate_paths:
            if path.is_file():
                content = path.read_text(encoding="utf-8")
                return RawEvidenceArtifact.model_validate_json(content)

        raise FileNotFoundError(f"RawEvidenceArtifact not found for ref: {artifact_ref!r}")

    def list_artifacts(self) -> list[str]:
        """Return sorted list of persisted artifact IDs."""
        if not self._evidence_dir.is_dir():
            return []
        return sorted(path.stem for path in self._evidence_dir.glob("*.json") if path.is_file())
