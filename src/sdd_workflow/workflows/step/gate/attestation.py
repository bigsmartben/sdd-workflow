"""Cryptographic human-selection attestation and external trust-anchor verification.

Mandatory provenance gates never trust self-asserted inline tokens, unsigned
workspace JSON files, environment-variable overrides, or raw TTY stdin. Every
verified human selection must be backed by an OpenSSH ``sshsig`` signature
bound to the pending gate occurrence, prompt digest, structured binding digest,
and choice, verified against an external OS-home ``gate-allowed-signers`` file
located outside ``project_root``.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
from typing import Any
from uuid import uuid4

from sdd_workflow.file_helper import FileHelper, FileHelperError, SymlinkDeniedError

ATTESTATION_SCHEMA_VERSION = "1.0"
ATTESTATION_KIND = "sdd_gate_attestation"
ATTESTATION_NAMESPACE = "sdd-workflow-gate-v1"
VERIFICATION_METHOD = "sshsig_allowed_signers"
VERIFIED_HARNESS_GATE_CHANNELS = frozenset({"human_cli", "native_select", "text_code"})

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")
_PRINCIPAL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@+-]{0,127}$")
_HARNESS_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_INTERACTION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,127}$")
_RFC3339_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)
_SSH_KEY_FP_RE = re.compile(r"\b(SHA256:[A-Za-z0-9+/=]+)\b")
_MAX_ATTESTATION_BYTES = 256 * 1024
_MAX_SIG_CHARS = 32 * 1024
_SSH_KEYGEN_TIMEOUT_SECONDS = 30
_TOP_LEVEL_KEYS = frozenset({"schema_version", "kind", "payload", "signature"})


class GateTrustAnchorError(ValueError):
    """External human-selection trust anchor is missing, misconfigured, or unsafe."""


class GateAttestationError(ValueError):
    """Gate attestation is missing, malformed, unbound, or fails signature verification."""


def canonical_json_bytes(value: Any) -> bytes:
    """Encode *value* into deterministic compact UTF-8 JSON bytes."""
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def compute_gate_binding_digest(binding: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 digest over a gate's structured binding."""
    return "sha256:" + hashlib.sha256(canonical_json_bytes(binding)).hexdigest()


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Invalid JSON numeric constant: {value}")


def _windows_local_appdata() -> Path:
    """Resolve the OS-configured Windows LocalAppData directory without trusting env vars."""
    import ctypes
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    # FOLDERID_LocalAppData = {F1B32785-6FBA-4FCF-9D55-7B8E7F157091}
    folder_id = _GUID(
        0xF1B32785,
        0x6FBA,
        0x4FCF,
        (ctypes.c_ubyte * 8)(0x9D, 0x55, 0x7B, 0x8E, 0x7F, 0x15, 0x70, 0x91),
    )
    out_ptr = ctypes.c_wchar_p()
    shell32 = ctypes.windll.shell32  # type: ignore[attr-defined]
    ole32 = ctypes.windll.ole32  # type: ignore[attr-defined]
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(out_ptr))
    if hr != 0 or not out_ptr.value:
        return Path.home() / "AppData" / "Local"
    try:
        return Path(out_ptr.value)
    finally:
        ole32.CoTaskMemFree(out_ptr)


def default_gate_trust_anchor() -> Path:
    """Return the fixed OS-user path for trusted gate signers outside any repository.

    On POSIX, resolves the real OS account home via ``pwd.getpwuid(os.getuid())``
    so environment overrides such as ``HOME=/tmp/fake`` cannot redirect the trust
    anchor. On Windows, queries ``SHGetKnownFolderPath(FOLDERID_LocalAppData)``.
    """
    if os.name == "nt":
        return _windows_local_appdata() / "sdd-workflow" / "gate-allowed-signers"
    import pwd

    os_home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return os_home / ".config" / "sdd-workflow" / "gate-allowed-signers"


def _has_signer_entry(raw: bytes) -> bool:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if len(stripped.split()) >= 3:
            return True
    return False


def _capability_boundary_message(anchor: Path, reason: str) -> str:
    return (
        f"Cannot verify human gate selection: {reason} "
        f"Expected trusted external signer allowlist at '{anchor}' (outside the project root). "
        "Mandatory strict-choice gates remain PAUSED rather than accepting self-asserted tokens, "
        "unsigned workspace receipts, or terminal TTY input. Configure trusted human or Harness "
        "public keys in the external allowlist (chmod 600 on POSIX) and attest the choice "
        "out-of-band with `sdd workflow attest` or a trusted Harness signer."
    )


def resolve_verified_trust_anchor(
    project_root: Path,
    *,
    trust_anchor: Path | None = None,
) -> Path:
    """Validate and return the canonical path to the external ``gate-allowed-signers`` file."""
    anchor = Path(trust_anchor) if trust_anchor is not None else default_gate_trust_anchor()
    if not anchor.is_absolute():
        raise GateTrustAnchorError(
            _capability_boundary_message(anchor, f"trust anchor path {str(anchor)!r} must be absolute.")
        )
    if not anchor.name or anchor.name in (".", ".."):
        raise GateTrustAnchorError(
            _capability_boundary_message(anchor, "trust anchor must reference a regular file.")
        )
    try:
        with FileHelper(project_root) as project_files:
            canonical_project = project_files.canonical_root
    except (FileNotFoundError, NotADirectoryError, FileHelperError, OSError) as exc:
        raise GateTrustAnchorError(
            f"Cannot resolve project root for gate trust anchor check: {exc}"
        ) from exc

    try:
        with FileHelper(anchor.parent, allow_symlinks=False) as anchor_files:
            st = anchor_files.stat(anchor.name)
            if not stat.S_ISREG(st.st_mode):
                raise GateTrustAnchorError(
                    _capability_boundary_message(anchor, "trust anchor is not a regular file.")
                )
            canonical_anchor = anchor_files.canonical_root / anchor.name
            if canonical_anchor == canonical_project or canonical_project in canonical_anchor.parents:
                raise GateTrustAnchorError(
                    f"Gate trust anchor '{canonical_anchor}' must live outside the project root "
                    f"'{canonical_project}' so workspace-scoped agents cannot modify it."
                )
            if os.name != "nt":
                uid = os.getuid()
                if st.st_uid not in (uid, 0):
                    raise GateTrustAnchorError(
                        f"Gate trust anchor '{canonical_anchor}' must be owned by current OS user "
                        f"(uid {uid}) or root, got uid {st.st_uid}."
                    )
                if stat.S_IMODE(st.st_mode) & 0o022 != 0:
                    raise GateTrustAnchorError(
                        f"Gate trust anchor '{canonical_anchor}' must not be group- or world-writable "
                        "(set mode 0600 or 0644)."
                    )
            raw = anchor_files.read_bytes(anchor.name)
            if not _has_signer_entry(raw):
                raise GateTrustAnchorError(
                    _capability_boundary_message(
                        canonical_anchor,
                        "trust anchor contains no valid OpenSSH allowed_signers entries.",
                    )
                )
            return canonical_anchor
    except GateTrustAnchorError:
        raise
    except SymlinkDeniedError as exc:
        raise GateTrustAnchorError(
            f"Gate trust anchor '{anchor}' must not be a symlink: {exc}"
        ) from exc
    except (FileNotFoundError, NotADirectoryError):
        raise GateTrustAnchorError(
            _capability_boundary_message(anchor, "no external human-selection trust anchor is configured.")
        ) from None
    except (FileHelperError, OSError) as exc:
        raise GateTrustAnchorError(
            _capability_boundary_message(anchor, f"trust anchor could not be read safely ({exc}).")
        ) from exc


def is_gate_trust_anchor_configured(
    project_root: Path,
    *,
    trust_anchor: Path | None = None,
) -> bool:
    """Return True iff a valid, secure external gate trust anchor is currently configured."""
    try:
        resolve_verified_trust_anchor(project_root, trust_anchor=trust_anchor)
    except (GateTrustAnchorError, FileHelperError, OSError):
        return False
    return True


def _find_ssh_keygen() -> str:
    exe = shutil.which("ssh-keygen")
    if not exe:
        raise GateTrustAnchorError(
            "OpenSSH 'ssh-keygen' is required to verify or create cryptographic gate attestations "
            "but was not found on PATH."
        )
    return exe


def _validate_rfc3339(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _RFC3339_RE.fullmatch(value.strip()):
        raise GateAttestationError(f"Gate attestation {field!r} must be a valid RFC 3339 timestamp.")
    text = value.strip()
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GateAttestationError(f"Gate attestation {field!r} is not a valid timestamp: {exc}") from exc
    return text


def _validate_attestation_rel_path(token: str) -> Path:
    if not isinstance(token, str) or not token.strip() or _CONTROL_CHARS.search(token):
        raise GateAttestationError(
            "Invalid --gate-source: must be a canonical project-relative path to a signed "
            "sdd_gate_attestation JSON file."
        )
    cleaned = token.strip()
    if cleaned.startswith("harness:") or not cleaned.endswith(".json"):
        raise GateAttestationError(
            "Self-asserted inline --gate-source tokens are not accepted. Provide a canonical "
            "project-relative path to a cryptographically signed sdd_gate_attestation JSON file "
            "created out-of-band (for example via `sdd workflow attest`) and verified against the "
            "external trust anchor."
        )
    rel = Path(cleaned)
    if rel.is_absolute() or ".." in rel.parts:
        raise GateAttestationError(
            f"Gate attestation path {cleaned!r} must be a canonical project-relative path."
        )
    return rel


def verify_gate_attestation(
    source: str,
    *,
    run_id: str,
    gate_id: str,
    step_id: str,
    choice: str,
    expected_prompt_digest: str | None,
    expected_binding: dict[str, Any] | None = None,
    expected_binding_digest: str | None = None,
    project_root: Path | None = None,
    trust_anchor: Path | None = None,
) -> dict[str, Any]:
    """Cryptographically verify a signed ``sdd_gate_attestation`` JSON file."""
    rel = _validate_attestation_rel_path(source)
    token = source.strip()
    if project_root is None:
        raise GateAttestationError(
            f"Cannot verify gate attestation {token!r} without a project root."
        )
    if not isinstance(expected_prompt_digest, str) or not DIGEST_RE.fullmatch(expected_prompt_digest):
        raise GateAttestationError(
            f"Pending gate {gate_id!r} lacks a valid prompt_digest; cannot verify cryptographic attestation."
        )

    try:
        with FileHelper(project_root, allow_symlinks=False) as files:
            st = files.stat(rel)
            if not stat.S_ISREG(st.st_mode):
                raise GateAttestationError(f"Gate attestation {token!r} is not a regular file.")
            if st.st_size > _MAX_ATTESTATION_BYTES:
                raise GateAttestationError(
                    f"Gate attestation {token!r} exceeds maximum allowed size ({_MAX_ATTESTATION_BYTES} bytes)."
                )
            raw_bytes = files.read_bytes(rel)
    except GateAttestationError:
        raise
    except (FileNotFoundError, FileHelperError, OSError) as exc:
        raise GateAttestationError(f"Cannot read gate attestation {token!r}: {exc}") from exc

    attestation_sha256 = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()
    try:
        doc = json.loads(raw_bytes.decode("utf-8"), parse_constant=_reject_json_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise GateAttestationError(f"Gate attestation {token!r} is not valid UTF-8 JSON: {exc}") from exc

    if not isinstance(doc, dict):
        raise GateAttestationError(f"Gate attestation {token!r} must be a JSON object.")
    if doc.get("kind") != ATTESTATION_KIND:
        raise GateAttestationError(
            f"Gate source {token!r} is not a signed {ATTESTATION_KIND!r} envelope; "
            "unsigned workspace JSON receipts are not accepted as verified human provenance."
        )
    if doc.get("schema_version") != ATTESTATION_SCHEMA_VERSION:
        raise GateAttestationError(
            f"Gate attestation {token!r} schema_version must be {ATTESTATION_SCHEMA_VERSION!r}, "
            f"got {doc.get('schema_version')!r}."
        )
    extra_top = sorted(set(doc) - _TOP_LEVEL_KEYS)
    if extra_top:
        raise GateAttestationError(
            f"Gate attestation {token!r} contains unexpected top-level keys: {extra_top}."
        )

    payload = doc.get("payload")
    signature = doc.get("signature")
    if not isinstance(payload, dict):
        raise GateAttestationError(f"Gate attestation {token!r} must contain a JSON object 'payload'.")
    if not isinstance(signature, dict):
        raise GateAttestationError(f"Gate attestation {token!r} must contain a JSON object 'signature'.")

    if payload.get("run_id") != run_id:
        raise GateAttestationError(
            f"Gate attestation {token!r} run_id mismatch: got {payload.get('run_id')!r}, expected {run_id!r}."
        )
    if payload.get("gate_id") != gate_id:
        raise GateAttestationError(
            f"Gate attestation {token!r} gate_id mismatch: got {payload.get('gate_id')!r}, expected {gate_id!r}."
        )
    if payload.get("step_id") != step_id:
        raise GateAttestationError(
            f"Gate attestation {token!r} step_id mismatch: got {payload.get('step_id')!r}, expected {step_id!r}."
        )
    if payload.get("choice") != choice:
        raise GateAttestationError(
            f"Gate attestation {token!r} choice mismatch: got {payload.get('choice')!r}, expected {choice!r}."
        )

    att_prompt_digest = payload.get("prompt_digest")
    if not isinstance(att_prompt_digest, str) or not DIGEST_RE.fullmatch(att_prompt_digest):
        raise GateAttestationError(
            f"Gate attestation {token!r} must include a valid 'prompt_digest' (sha256:...)."
        )
    if att_prompt_digest != expected_prompt_digest:
        raise GateAttestationError(
            f"Gate attestation {token!r} prompt_digest mismatch: got {att_prompt_digest!r}, "
            f"expected {expected_prompt_digest!r}."
        )

    computed_binding_digest: str | None = None
    if expected_binding is not None:
        computed_binding_digest = compute_gate_binding_digest(expected_binding)
        if expected_binding_digest is not None and expected_binding_digest != computed_binding_digest:
            raise GateAttestationError(
                f"Pending gate {gate_id!r} binding_digest does not match its persisted binding."
            )
    elif expected_binding_digest is not None:
        computed_binding_digest = expected_binding_digest

    if computed_binding_digest is not None:
        att_binding_digest = payload.get("binding_digest")
        if not isinstance(att_binding_digest, str) or not DIGEST_RE.fullmatch(att_binding_digest):
            raise GateAttestationError(
                f"Gate attestation {token!r} must include a valid 'binding_digest' matching the gate binding."
            )
        if att_binding_digest != computed_binding_digest:
            raise GateAttestationError(
                f"Gate attestation {token!r} binding_digest mismatch: got {att_binding_digest!r}, "
                f"expected {computed_binding_digest!r}."
            )
    elif payload.get("binding_digest") is not None:
        raise GateAttestationError(
            f"Gate attestation {token!r} specifies unexpected 'binding_digest' for an unbound gate."
        )

    if expected_binding is not None:
        att_binding = payload.get("binding")
        if not isinstance(att_binding, dict):
            raise GateAttestationError(
                f"Gate attestation {token!r} must include the full 'binding' object for this gate."
            )
        if canonical_json_bytes(att_binding) != canonical_json_bytes(expected_binding):
            raise GateAttestationError(
                f"Gate attestation {token!r} binding payload does not match the pending gate's version/scope binding."
            )
    elif payload.get("binding") is not None:
        raise GateAttestationError(
            f"Gate attestation {token!r} specifies unexpected 'binding' for an unbound gate."
        )

    channel = payload.get("channel")
    if channel not in VERIFIED_HARNESS_GATE_CHANNELS:
        raise GateAttestationError(
            f"Gate attestation {token!r} channel {channel!r} is not a verified human selection channel "
            f"({', '.join(sorted(VERIFIED_HARNESS_GATE_CHANNELS))})."
        )
    harness = payload.get("harness")
    if not isinstance(harness, str) or not _HARNESS_RE.fullmatch(harness):
        raise GateAttestationError(
            f"Gate attestation {token!r} must declare a valid 'harness' identifier (lowercase alphanumeric/hyphen/underscore)."
        )
    signer = payload.get("signer")
    if not isinstance(signer, str) or not _PRINCIPAL_RE.fullmatch(signer):
        raise GateAttestationError(
            f"Gate attestation {token!r} must declare a valid 'signer' principal identifier."
        )
    interaction_id = payload.get("interaction_id")
    if not isinstance(interaction_id, str) or not _INTERACTION_RE.fullmatch(interaction_id):
        raise GateAttestationError(
            f"Gate attestation {token!r} must declare a valid 'interaction_id'."
        )
    decided_at = _validate_rfc3339(payload.get("decided_at"), "payload.decided_at")

    if signature.get("format") != "sshsig":
        raise GateAttestationError(
            f"Gate attestation {token!r} signature.format must be 'sshsig', got {signature.get('format')!r}."
        )
    if signature.get("namespace") != ATTESTATION_NAMESPACE:
        raise GateAttestationError(
            f"Gate attestation {token!r} signature.namespace must be {ATTESTATION_NAMESPACE!r}, "
            f"got {signature.get('namespace')!r}."
        )
    sig_principal = signature.get("principal")
    if sig_principal != signer:
        raise GateAttestationError(
            f"Gate attestation {token!r} signature.principal {sig_principal!r} does not match payload.signer {signer!r}."
        )
    sig_text = signature.get("sig")
    if (
        not isinstance(sig_text, str)
        or not sig_text.strip()
        or len(sig_text) > _MAX_SIG_CHARS
        or "-----BEGIN SSH SIGNATURE-----" not in sig_text
        or "-----END SSH SIGNATURE-----" not in sig_text
    ):
        raise GateAttestationError(
            f"Gate attestation {token!r} signature.sig must be an armored SSH signature block."
        )

    # Validate the external trust anchor strictly before accepting any signature.
    canonical_anchor = resolve_verified_trust_anchor(project_root, trust_anchor=trust_anchor)
    ssh_keygen = _find_ssh_keygen()
    payload_bytes = canonical_json_bytes(payload)

    with FileHelper(Path(tempfile.gettempdir())) as tmp_files:
        with tmp_files.temporary_directory(".", prefix="sdd-gate-verify-") as staging:
            sig_rel = staging / "attestation.sig"
            tmp_files.write_bytes(sig_rel, sig_text.encode("utf-8"), mode=0o600)

            find_proc = subprocess.run(
                [
                    ssh_keygen,
                    "-Y",
                    "find-principals",
                    "-f",
                    str(canonical_anchor),
                    "-s",
                    str(sig_rel),
                ],
                capture_output=True,
                check=False,
                timeout=_SSH_KEYGEN_TIMEOUT_SECONDS,
            )
            found_principals = {
                principal.strip()
                for line in find_proc.stdout.decode("utf-8", errors="replace").splitlines()
                for principal in line.split(",")
                if principal.strip()
            }
            if find_proc.returncode != 0 or signer not in found_principals:
                detail = find_proc.stderr.decode("utf-8", errors="replace").strip()
                raise GateAttestationError(
                    f"Gate attestation {token!r} signer {signer!r} is not authorized by external trust "
                    f"anchor '{canonical_anchor}'"
                    + (f": {detail}" if detail else ".")
                )

            verify_proc = subprocess.run(
                [
                    ssh_keygen,
                    "-Y",
                    "verify",
                    "-f",
                    str(canonical_anchor),
                    "-I",
                    signer,
                    "-n",
                    ATTESTATION_NAMESPACE,
                    "-s",
                    str(sig_rel),
                ],
                input=payload_bytes,
                capture_output=True,
                check=False,
                timeout=_SSH_KEYGEN_TIMEOUT_SECONDS,
            )
            if verify_proc.returncode != 0:
                stderr_msg = verify_proc.stderr.decode("utf-8", errors="replace").strip()
                stdout_msg = verify_proc.stdout.decode("utf-8", errors="replace").strip()
                detail = stderr_msg or stdout_msg or "signature verification failed"
                raise GateAttestationError(
                    f"Gate attestation {token!r} failed cryptographic verification for signer "
                    f"{signer!r} in namespace {ATTESTATION_NAMESPACE!r}: {detail}"
                )

    verify_stdout = verify_proc.stdout.decode("utf-8", errors="replace")
    fp_match = _SSH_KEY_FP_RE.search(verify_stdout)
    provenance: dict[str, Any] = {
        "channel": channel,
        "trust_level": "verified_human",
        "verification_method": VERIFICATION_METHOD,
        "namespace": ATTESTATION_NAMESPACE,
        "harness": harness,
        "signer": signer,
        "gate_id": gate_id,
        "interaction_id": interaction_id,
        "reference": f"sshsig:{gate_id}:{token}",
        "attestation_path": token,
        "prompt_digest": att_prompt_digest,
        "attestation_sha256": attestation_sha256,
        "decided_at": decided_at,
    }
    if computed_binding_digest is not None:
        provenance["binding_digest"] = computed_binding_digest
    if fp_match is not None:
        provenance["key_fingerprint"] = fp_match.group(1)
    return provenance


def _resolve_external_signing_key(project_root: Path, key_path: Path) -> Path:
    """Ensure the signing key file exists as a regular file outside *project_root*."""
    key = Path(key_path).expanduser()
    if not key.is_absolute():
        key = Path.cwd() / key
    if not key.name or key.name in (".", ".."):
        raise GateAttestationError(f"Signing key path {str(key_path)!r} must reference a regular file.")
    with FileHelper(project_root) as project_files:
        canonical_project = project_files.canonical_root
    try:
        with FileHelper(key.parent, allow_symlinks=False) as key_files:
            st = key_files.stat(key.name)
            if not stat.S_ISREG(st.st_mode):
                raise GateAttestationError(f"Signing key {str(key_path)!r} is not a regular file.")
            canonical_key = key_files.canonical_root / key.name
    except GateAttestationError:
        raise
    except (FileNotFoundError, NotADirectoryError, FileHelperError, OSError) as exc:
        raise GateAttestationError(f"Cannot access signing key {str(key_path)!r}: {exc}") from exc
    if canonical_key == canonical_project or canonical_project in canonical_key.parents:
        raise GateAttestationError(
            f"Signing key '{canonical_key}' must live outside the project root '{canonical_project}'."
        )
    return canonical_key


def create_gate_attestation(
    *,
    project_root: Path,
    run_id: str,
    gate_id: str,
    choice: str,
    signer: str,
    key_path: Path,
    output_rel_path: str,
    channel: str = "human_cli",
    harness: str = "human-cli",
    interaction_id: str | None = None,
    trust_anchor: Path | None = None,
) -> dict[str, Any]:
    """Create and persist a signed ``sdd_gate_attestation`` JSON file for a pending gate.

    Reads the paused workflow run state strictly read-only, signs the canonical
    attestation payload with OpenSSH ``ssh-keygen -Y sign`` in namespace
    ``sdd-workflow-gate-v1``, and writes the JSON envelope inside *project_root*.
    """
    from sdd_workflow.workflows._execution import active_step
    from sdd_workflow.workflows.engine import RunState, assert_resumable_checkpoint
    from sdd_workflow.workflows.step.gate import resolve_choice

    rel_out = _validate_attestation_rel_path(output_rel_path)
    out_str = output_rel_path.strip()
    if channel not in VERIFIED_HARNESS_GATE_CHANNELS:
        raise GateAttestationError(
            f"Invalid --channel {channel!r}; expected one of {sorted(VERIFIED_HARNESS_GATE_CHANNELS)}."
        )
    if not isinstance(harness, str) or not _HARNESS_RE.fullmatch(harness):
        raise GateAttestationError(
            f"Invalid --harness {harness!r}; expected lowercase alphanumeric, hyphen, or underscore."
        )
    if not isinstance(signer, str) or not _PRINCIPAL_RE.fullmatch(signer):
        raise GateAttestationError(
            f"Invalid --signer {signer!r}; expected principal identifier without spaces or leading '-'."
        )
    resolved_interaction = interaction_id or f"attest-{uuid4().hex[:12]}"
    if not _INTERACTION_RE.fullmatch(resolved_interaction):
        raise GateAttestationError(f"Invalid --interaction-id {resolved_interaction!r}.")

    try:
        state = RunState.load(run_id, project_root)
    except FileNotFoundError as exc:
        raise GateAttestationError(f"Run not found: {run_id}") from exc
    assert_resumable_checkpoint(state)

    active = active_step(state.execution) if state.execution is not None else None
    record = (active[1].get("result") or {}) if active is not None else {}
    output = record.get("output", {})
    if (
        active is None
        or record.get("type") != "gate"
        or record.get("status") != "paused"
        or output.get("gate_id") != gate_id
    ):
        raise GateAttestationError(
            f"Run {run_id!r} has no pending gate matching gate_id {gate_id!r}."
        )
    step_id = active[2]
    strict_choice = bool(output.get("strict_choice", False))
    allow_text = False if strict_choice else bool(output.get("allow_text", False))
    resolved_choice = resolve_choice(
        choice,
        list(output.get("options") or []),
        allow_text,
        strict_choice=strict_choice,
    )
    if resolved_choice is None:
        raise GateAttestationError(
            f"Choice {choice!r} does not match the pending gate's options: {output.get('options')}."
        )
    prompt_digest = output.get("prompt_digest")
    if not isinstance(prompt_digest, str) or not DIGEST_RE.fullmatch(prompt_digest):
        raise GateAttestationError(
            f"Pending gate {gate_id!r} does not expose a valid prompt_digest for attestation."
        )

    binding = output.get("binding") if isinstance(output.get("binding"), dict) else None
    binding_digest = (
        compute_gate_binding_digest(binding)
        if binding is not None
        else (output.get("binding_digest") if isinstance(output.get("binding_digest"), str) else None)
    )

    canonical_key = _resolve_external_signing_key(project_root, key_path)
    ssh_keygen = _find_ssh_keygen()

    decided_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    payload: dict[str, Any] = {
        "run_id": run_id,
        "gate_id": gate_id,
        "step_id": step_id,
        "choice": resolved_choice,
        "prompt_digest": prompt_digest,
        "channel": channel,
        "harness": harness,
        "signer": signer,
        "interaction_id": resolved_interaction,
        "decided_at": decided_at,
    }
    if binding is not None:
        payload["binding"] = binding
    if binding_digest is not None:
        payload["binding_digest"] = binding_digest

    payload_bytes = canonical_json_bytes(payload)
    with FileHelper(Path(tempfile.gettempdir())) as tmp_files:
        with tmp_files.temporary_directory(".", prefix="sdd-gate-sign-") as staging:
            payload_rel = staging / "payload.bin"
            sig_rel = staging / "payload.bin.sig"
            tmp_files.write_bytes(payload_rel, payload_bytes, mode=0o600)
            proc = subprocess.run(
                [
                    ssh_keygen,
                    "-Y",
                    "sign",
                    "-f",
                    str(canonical_key),
                    "-n",
                    ATTESTATION_NAMESPACE,
                    str(payload_rel),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                timeout=_SSH_KEYGEN_TIMEOUT_SECONDS,
            )
            if proc.returncode != 0:
                detail = proc.stderr.decode("utf-8", errors="replace").strip() or proc.stdout.decode(
                    "utf-8", errors="replace"
                ).strip()
                raise GateAttestationError(
                    f"ssh-keygen failed to sign gate attestation with key '{canonical_key}': {detail}"
                )
            sig_text = tmp_files.read_bytes(sig_rel).decode("utf-8")

    envelope = {
        "schema_version": ATTESTATION_SCHEMA_VERSION,
        "kind": ATTESTATION_KIND,
        "payload": payload,
        "signature": {
            "format": "sshsig",
            "namespace": ATTESTATION_NAMESPACE,
            "principal": signer,
            "sig": sig_text,
        },
    }
    encoded = json.dumps(envelope, indent=2, ensure_ascii=False) + "\n"
    encoded_bytes = encoded.encode("utf-8")
    with FileHelper(project_root) as project_files:
        if rel_out.parent != Path("."):
            project_files.mkdir(rel_out.parent, parents=True, exist_ok=True)
        project_files.write_bytes(rel_out, encoded_bytes)

    verified_against_anchor = False
    try:
        verify_gate_attestation(
            out_str,
            run_id=run_id,
            gate_id=gate_id,
            step_id=step_id,
            choice=resolved_choice,
            expected_prompt_digest=prompt_digest,
            expected_binding=binding,
            expected_binding_digest=binding_digest,
            project_root=project_root,
            trust_anchor=trust_anchor,
        )
        verified_against_anchor = True
    except (GateTrustAnchorError, GateAttestationError):
        verified_against_anchor = False

    summary: dict[str, Any] = {
        "run_id": run_id,
        "gate_id": gate_id,
        "step_id": step_id,
        "choice": resolved_choice,
        "signer": signer,
        "channel": channel,
        "harness": harness,
        "interaction_id": resolved_interaction,
        "namespace": ATTESTATION_NAMESPACE,
        "prompt_digest": prompt_digest,
        "attestation_path": out_str,
        "attestation_sha256": "sha256:" + hashlib.sha256(encoded_bytes).hexdigest(),
        "verified_against_trust_anchor": verified_against_anchor,
        "decided_at": decided_at,
    }
    if binding_digest is not None:
        summary["binding_digest"] = binding_digest
    return summary
