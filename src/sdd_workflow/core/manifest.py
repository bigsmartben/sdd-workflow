"""Hash-tracked installation manifest for SDD Workflow Core.

Records the files installed by Core together with their SHA-256 hashes at
``.sdd/core.manifest.json``. On uninstall or in-place upgrade only files whose
hash still matches the recorded baseline are removed — user-modified files are
left in place and reported to the caller.
"""

from __future__ import annotations

import hashlib
import json
import stat
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..file_helper import FileHelper, FileHelperError
from .file_changes import after_file_change, before_file_change

OWNERSHIP_MODES = frozenset({"whole", "partial", "shared"})
CORE_MANIFEST_KEY = "core"


def _validate_ownership_mode(mode: str) -> None:
    if not isinstance(mode, str) or mode not in OWNERSHIP_MODES:
        raise ValueError(f"Invalid manifest ownership mode: {mode!r}")


def _validate_rel_path(rel: Path, root: Path) -> Path:
    """Reject absolute or escaping relative manifest paths."""
    if rel.is_absolute():
        raise ValueError(f"Absolute paths are not allowed in manifests: {rel}")
    if ".." in rel.parts:
        raise ValueError(
            f"Manifest paths must be canonical; '..' segments are not allowed (got {rel})"
        )
    return rel


def _sha256_via_helper(files: FileHelper, rel: Path) -> str:
    with files.open_read(rel) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class CoreManifest:
    """Hash-tracked manifest of Core-managed files at ``.sdd/core.manifest.json``."""

    def __init__(
        self,
        package: str,
        project_root: Path,
        version: str = "",
        *,
        resolve_project_root: bool = True,
    ) -> None:
        self.package = package
        if resolve_project_root:
            try:
                with FileHelper(project_root) as files:
                    self.project_root = files.canonical_root
            except (FileNotFoundError, NotADirectoryError, FileHelperError):
                self.project_root = Path(project_root).absolute()
        else:
            self.project_root = Path(project_root).absolute()
        self.version = version
        self._files: dict[str, str] = {}
        self._ownership_modes: dict[str, str] = {}
        self._recovered_files: set[str] = set()
        self._installed_at: str = ""
        self.retired_hashes: dict[str, str] = {}
        self.previous_hashes: dict[str, list[str]] = {}

    @property
    def manifest_path(self) -> Path:
        """Path to the on-disk Core manifest JSON."""
        return self.project_root / ".sdd" / "core.manifest.json"

    def _manifest_rel(self) -> Path:
        return Path(".sdd/core.manifest.json")

    def record_file(
        self,
        rel_path: str | Path,
        content: bytes | str,
        *,
        ownership: str = "whole",
        mode: int | None = None,
    ) -> Path:
        """Write *content* to *rel_path* via FileHelper and record its SHA-256."""
        _validate_ownership_mode(ownership)
        rel = _validate_rel_path(Path(rel_path), self.project_root)
        data = content.encode("utf-8") if isinstance(content, str) else content
        normalized = rel.as_posix()
        with FileHelper(self.project_root) as files:
            target = files.canonical_root / rel
            before_file_change(target)
            files.mkdir(rel.parent, parents=True, exist_ok=True)
            if mode is None:
                files.write_bytes(rel, data, mode=0o666, respect_umask=True)
            else:
                files.write_bytes(rel, data, mode=mode)
            after_file_change(target)
            abs_path = files.canonical_root / rel
        self._files[normalized] = hashlib.sha256(data).hexdigest()
        self._ownership_modes[normalized] = ownership
        self._recovered_files.discard(normalized)
        return abs_path

    def record_installed_file(self, relative: str, digest: str, *, written: bool) -> None:
        """Track a file already validated and read or written by the project FileHelper."""
        self._files[relative] = digest
        if written:
            self._ownership_modes[relative] = "whole"
        else:
            # Matching bytes prove content, not that Core created the file.
            self._ownership_modes.setdefault(relative, "shared")
        self._recovered_files.discard(relative)

    def record_existing(
        self,
        rel_path: str | Path,
        *,
        recovered: bool = False,
        ownership: str | None = None,
    ) -> None:
        """Record the hash of an already-existing regular file at *rel_path*."""
        if ownership is not None:
            _validate_ownership_mode(ownership)
        rel = _validate_rel_path(Path(rel_path), self.project_root)
        with FileHelper(self.project_root) as files:
            try:
                info = files.stat(rel)
            except FileNotFoundError as exc:
                raise ValueError(f"Manifest path is not a regular file: {rel}") from exc
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"Manifest path is not a regular file: {rel}")
            digest = _sha256_via_helper(files, rel)
            abs_path = files.canonical_root / rel
        normalized = rel.as_posix()
        self._files[normalized] = digest
        if ownership is not None:
            self._ownership_modes[normalized] = ownership
        if recovered:
            self._recovered_files.add(normalized)
        else:
            self._recovered_files.discard(normalized)
            after_file_change(abs_path)

    def record_retired_hash(self, relative: str, digest: str) -> None:
        """Record the SHA-256 of a Core-managed file removed during upgrade."""
        if isinstance(relative, str) and isinstance(digest, str) and digest:
            self.retired_hashes[relative] = digest

    def record_previous_hash(self, relative: str, digest: str) -> None:
        """Append a superseded SHA-256 for a refreshed Core-managed file."""
        if not (isinstance(relative, str) and isinstance(digest, str) and digest):
            return
        history = self.previous_hashes.setdefault(relative, [])
        if digest not in history:
            history.append(digest)

    def remove(self, rel_path: str | Path) -> bool:
        """Drop *rel_path* from the tracked file set without touching disk."""
        rel = Path(rel_path)
        if rel.is_absolute() or ".." in rel.parts:
            return False
        normalized = rel.as_posix()
        self._recovered_files.discard(normalized)
        self._ownership_modes.pop(normalized, None)
        return self._files.pop(normalized, None) is not None

    @property
    def files(self) -> dict[str, str]:
        """Return a copy of the ``{rel_path: sha256}`` mapping."""
        return dict(self._files)

    @property
    def ownership_modes(self) -> dict[str, str]:
        return {path: self._ownership_modes.get(path, "whole") for path in self._files}

    def set_ownership(self, rel_path: str | Path, mode: str) -> None:
        _validate_ownership_mode(mode)
        relative = Path(rel_path).as_posix()
        if relative in self._files:
            self._ownership_modes[relative] = mode

    def owns_file(self, relative: str) -> bool:
        return self._ownership_modes.get(relative) == "whole" and not self.is_recovered(relative)

    @property
    def recovered_files(self) -> set[str]:
        return set(self._recovered_files)

    def is_recovered(self, rel_path: str | Path) -> bool:
        rel = Path(rel_path)
        if rel.is_absolute() or ".." in rel.parts:
            return False
        return rel.as_posix() in self._recovered_files

    def check_modified(self) -> list[str]:
        """Return relative paths of tracked files whose content changed on disk."""
        modified: list[str] = []
        with FileHelper(self.project_root) as files:
            for rel_str, expected_hash in self._files.items():
                rel = Path(rel_str)
                if rel.is_absolute() or ".." in rel.parts:
                    continue
                try:
                    info = files.stat(rel)
                except FileNotFoundError:
                    continue
                except (OSError, FileHelperError):
                    modified.append(rel_str)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    modified.append(rel_str)
                    continue
                try:
                    changed = _sha256_via_helper(files, rel) != expected_hash
                except (OSError, FileHelperError):
                    changed = True
                if changed:
                    modified.append(rel_str)
        return modified

    def uninstall(
        self,
        project_root: Path | None = None,
        *,
        force: bool = False,
        remove_manifest: bool = True,
        stop_dirs: Iterable[Path] = (),
    ) -> tuple[list[Path], list[Path]]:
        """Remove tracked files whose hash still matches via FileHelper."""
        target_root = project_root or self.project_root
        removed: list[Path] = []
        skipped: list[Path] = []
        with FileHelper(target_root) as files:
            root = files.canonical_root
            stop_set = {Path(d).absolute() for d in stop_dirs}
            stop_set.add(root)
            stop_rels = set()
            for sd in stop_set:
                try:
                    stop_rels.add(sd.relative_to(root))
                except ValueError:
                    pass

            for rel_str, expected_hash in self._files.items():
                rel = Path(rel_str)
                abs_path = root / rel
                if rel.is_absolute() or ".." in rel.parts:
                    skipped.append(abs_path)
                    continue
                try:
                    info = files.stat(rel)
                except FileNotFoundError:
                    continue
                except (OSError, FileHelperError):
                    skipped.append(abs_path)
                    continue
                if self._ownership_modes.get(rel_str, "whole") != "whole":
                    skipped.append(abs_path)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    skipped.append(abs_path)
                    continue
                if not force:
                    try:
                        matches = _sha256_via_helper(files, rel) == expected_hash
                    except (OSError, FileHelperError):
                        skipped.append(abs_path)
                        continue
                    if not matches:
                        skipped.append(abs_path)
                        continue
                try:
                    before_file_change(abs_path, removal=True)
                    files.delete(rel, directory=False)
                    after_file_change(abs_path)
                except (OSError, FileHelperError, ValueError):
                    skipped.append(abs_path)
                    continue
                removed.append(abs_path)
                parent = rel.parent
                while parent != Path(".") and parent not in stop_rels:
                    try:
                        files.delete(parent, directory=True)
                    except (OSError, FileHelperError):
                        break
                    parent = parent.parent

            if remove_manifest:
                mrel = self._manifest_rel()
                mabs = root / mrel
                try:
                    files.stat(mrel)
                except FileNotFoundError:
                    pass
                except (OSError, FileHelperError):
                    skipped.append(mabs)
                else:
                    try:
                        before_file_change(mabs, removal=True)
                        files.delete(mrel, directory=False)
                        after_file_change(mabs)
                    except (OSError, FileHelperError, ValueError):
                        skipped.append(mabs)
                    else:
                        parent = mrel.parent
                        while parent != Path(".") and parent not in stop_rels:
                            try:
                                files.delete(parent, directory=True)
                            except (OSError, FileHelperError):
                                break
                            parent = parent.parent

        return removed, skipped

    def save(self) -> Path:
        """Write Core manifest JSON with ``package: "core"``."""
        self._installed_at = self._installed_at or datetime.now(timezone.utc).isoformat()
        data: dict[str, Any] = {
            "package": self.package,
            "version": self.version,
            "installed_at": self._installed_at,
            "files": self._files,
            **(
                {"ownership_modes": self._ownership_modes}
                if self._ownership_modes
                else {}
            ),
            **(
                {"recovered_files": sorted(self._recovered_files)}
                if self._recovered_files
                else {}
            ),
            **(
                {"retired_hashes": dict(sorted(self.retired_hashes.items()))}
                if self.retired_hashes
                else {}
            ),
            **(
                {"previous_hashes": dict(sorted(self.previous_hashes.items()))}
                if self.previous_hashes
                else {}
            ),
        }
        rel_path = self._manifest_rel()
        content = json.dumps(data, indent=2) + "\n"
        with FileHelper(self.project_root) as files:
            abs_path = files.canonical_root / rel_path
            before_file_change(abs_path)
            files.mkdir(rel_path.parent, parents=True, exist_ok=True)
            files.write_text(rel_path, content, mode=0o644)
            after_file_change(abs_path)
            return abs_path

    @classmethod
    def for_project(cls, project_root: Path, version: str = "") -> CoreManifest:
        return cls(CORE_MANIFEST_KEY, project_root, version)

    @classmethod
    def load_project(cls, project_root: Path) -> CoreManifest:
        """Load the Core manifest; raise ``FileNotFoundError`` when absent."""
        inst = cls(CORE_MANIFEST_KEY, project_root)
        mrel = inst._manifest_rel()
        with FileHelper(inst.project_root) as files:
            try:
                raw_text = files.read_text(mrel)
            except UnicodeDecodeError as exc:
                raise ValueError(f"Core manifest at {mrel} is not valid UTF-8") from exc
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Core manifest at {mrel} contains invalid JSON") from exc
        if not isinstance(data, dict):
            raise ValueError(
                f"Core manifest at {mrel} must be a JSON object, got {type(data).__name__}"
            )
        files_map = data.get("files", {})
        if not isinstance(files_map, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in files_map.items()
        ):
            raise ValueError(
                f"Core manifest 'files' at {mrel} must be a mapping of string paths to string hashes"
            )
        stored_pkg = data.get("package", "")
        if stored_pkg and stored_pkg != CORE_MANIFEST_KEY:
            raise ValueError(
                f"Manifest at {mrel} belongs to package {stored_pkg!r}, not {CORE_MANIFEST_KEY!r}"
            )

        inst.version = data.get("version", "")
        inst._installed_at = data.get("installed_at", "")
        inst._files = files_map
        ownership = data.get("ownership_modes", {})
        if (
            not isinstance(ownership, dict)
            or not set(ownership) <= set(files_map)
            or any(
                not isinstance(mode, str) or mode not in OWNERSHIP_MODES
                for mode in ownership.values()
            )
        ):
            raise ValueError(f"Invalid Core manifest ownership modes at {mrel}")
        inst._ownership_modes = dict(ownership)
        recovered = data.get("recovered_files", [])
        if not isinstance(recovered, list) or not all(isinstance(p, str) for p in recovered):
            raise ValueError(
                f"Core manifest 'recovered_files' at {mrel} must be a list of string paths"
            )
        inst._recovered_files = set(recovered) & set(inst._files.keys())
        for relative in inst._files:
            if inst.is_recovered(relative):
                inst._ownership_modes[relative] = "shared"
            else:
                inst._ownership_modes.setdefault(relative, "shared")
        rh = data.get("retired_hashes")
        if isinstance(rh, dict):
            inst.retired_hashes = {
                k: v for k, v in rh.items() if isinstance(k, str) and isinstance(v, str)
            }
        ph = data.get("previous_hashes")
        if isinstance(ph, dict):
            inst.previous_hashes = {
                k: [item for item in v if isinstance(item, str)]
                for k, v in ph.items()
                if isinstance(k, str) and isinstance(v, list)
            }
        return inst
