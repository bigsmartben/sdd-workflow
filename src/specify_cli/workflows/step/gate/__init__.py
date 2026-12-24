"""Gate step — human review gate."""

from __future__ import annotations

import hashlib
import json
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from specify_cli.file_helper import FileHelper, FileHelperError
from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

#: Control characters except tab: C0 (incl. LF, so an embedded newline cannot
#: break the boxed layout), DEL, and C1 (incl. ``\x9b`` CSI). Stripped from
#: anything derived from a ``show_file`` before it is printed — the file's
#: contents and the path itself — so neither can inject ANSI/terminal escapes.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")
_REJECT_CHOICES = {"reject", "abort"}
GATE_STATE_KEY = "__gate_state__"

#: Structured inline provenance token for Harness-verified human gate selections.
GATE_SOURCE_TOKEN_RE = re.compile(
    r"^harness:(?P<harness>[a-z0-9][a-z0-9_-]*):(?P<channel>native_select|text_code):(?P<gate_id>[^:\s]+):(?P<interaction_id>[^:\s]+)$"
)
VERIFIED_HARNESS_GATE_CHANNELS = frozenset({"native_select", "text_code"})
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


@dataclass(frozen=True)
class GateResponse:
    gate_id: str
    choice: str
    source: str | None = None
    provenance: dict[str, Any] | None = None


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return str(value)


def _resolve_binding(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return _json_safe(evaluate_expression(value, context))
    if isinstance(value, dict):
        return {str(k): _resolve_binding(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_binding(item, context) for item in value]
    return _json_safe(value)


def compute_gate_prompt_digest(
    *,
    step_id: str,
    message: Any,
    options: list[str],
    show_file: str | None = None,
    binding: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 digest of the displayed gate prompt and binding."""
    payload: dict[str, Any] = {
        "step_id": step_id,
        "message": message,
        "options": list(options),
    }
    if show_file is not None:
        payload["show_file"] = show_file
    if binding is not None:
        payload["binding"] = binding
    encoded = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def validate_gate_source(
    source: str,
    *,
    run_id: str,
    gate_id: str,
    step_id: str,
    choice: str,
    expected_prompt_digest: str | None = None,
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Validate structured Harness human-selection provenance for a gate response."""
    if not isinstance(source, str) or not source.strip() or _CONTROL_CHARS.search(source):
        raise ValueError("Invalid --gate-source: must be a non-empty single-line provenance token or JSON receipt path.")
    token = source.strip()
    if token.endswith(".json"):
        if project_root is None:
            raise ValueError(
                f"Cannot verify JSON --gate-source receipt {token!r} without a project root."
            )
        rel = Path(token)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(
                f"Gate source receipt path {token!r} must be a canonical project-relative path."
            )
        try:
            with FileHelper(project_root) as files:
                st = files.stat(rel)
                if not stat.S_ISREG(st.st_mode):
                    raise ValueError(f"Gate source receipt {token!r} is not a regular file.")
                receipt_raw = files.read_bytes(rel).decode("utf-8")
        except ValueError:
            raise
        except (FileNotFoundError, FileHelperError, OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"Cannot read gate source receipt {token!r}: {exc}") from exc
        try:
            receipt = json.loads(receipt_raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Gate source receipt {token!r} is not valid JSON: {exc}") from exc
        if not isinstance(receipt, dict):
            raise ValueError(f"Gate source receipt {token!r} must be a JSON object.")
        if receipt.get("run_id") != run_id:
            raise ValueError(
                f"Gate source receipt {token!r} run_id mismatch: got {receipt.get('run_id')!r}, expected {run_id!r}."
            )
        if receipt.get("gate_id") != gate_id:
            raise ValueError(
                f"Gate source receipt {token!r} gate_id mismatch: got {receipt.get('gate_id')!r}, expected {gate_id!r}."
            )
        receipt_step = receipt.get("step_id")
        if receipt_step != step_id:
            raise ValueError(
                f"Gate source receipt {token!r} step_id mismatch: got {receipt_step!r}, expected {step_id!r}."
            )
        if receipt.get("choice") != choice:
            raise ValueError(
                f"Gate source receipt {token!r} choice mismatch: got {receipt.get('choice')!r}, expected {choice!r}."
            )
        channel = receipt.get("channel")
        if channel not in VERIFIED_HARNESS_GATE_CHANNELS:
            raise ValueError(
                f"Gate source receipt {token!r} channel {channel!r} is not a verified human selection channel "
                f"({', '.join(sorted(VERIFIED_HARNESS_GATE_CHANNELS))})."
            )
        harness = receipt.get("harness")
        if not isinstance(harness, str) or not harness.strip():
            raise ValueError(f"Gate source receipt {token!r} must declare a non-empty 'harness' string.")
        interaction_id = receipt.get("interaction_id")
        if not isinstance(interaction_id, str) or not interaction_id.strip():
            raise ValueError(
                f"Gate source receipt {token!r} must declare a non-empty 'interaction_id' string."
            )
        receipt_digest = receipt.get("prompt_digest")
        if receipt_digest is not None:
            if not isinstance(receipt_digest, str) or not DIGEST_RE.fullmatch(receipt_digest):
                raise ValueError(f"Gate source receipt {token!r} has invalid 'prompt_digest': {receipt_digest!r}.")
            if expected_prompt_digest is not None and receipt_digest != expected_prompt_digest:
                raise ValueError(
                    f"Gate source receipt {token!r} prompt_digest mismatch: got {receipt_digest!r}, "
                    f"expected {expected_prompt_digest!r}."
                )
        provenance: dict[str, Any] = {
            "channel": channel,
            "trust_level": "verified_human",
            "harness": harness.strip(),
            "gate_id": gate_id,
            "interaction_id": interaction_id.strip(),
            "reference": token,
        }
        if isinstance(receipt.get("actor_id"), str) and receipt["actor_id"].strip():
            provenance["actor_id"] = receipt["actor_id"].strip()
        if isinstance(receipt.get("decided_at"), str) and receipt["decided_at"].strip():
            provenance["decided_at"] = receipt["decided_at"].strip()
        return provenance

    match = GATE_SOURCE_TOKEN_RE.fullmatch(token)
    if match is None:
        raise ValueError(
            f"Invalid --gate-source {token!r}: expected "
            "'harness:<client>:<native_select|text_code>:<gate_id>:<interaction_id>' "
            "or a project-relative JSON receipt path."
        )
    if match.group("gate_id") != gate_id:
        raise ValueError(
            f"--gate-source {token!r} is bound to gate_id {match.group('gate_id')!r}, expected {gate_id!r}."
        )
    return {
        "channel": match.group("channel"),
        "trust_level": "verified_human",
        "harness": match.group("harness"),
        "gate_id": gate_id,
        "interaction_id": match.group("interaction_id"),
        "reference": token,
    }


def resolve_choice(
    value: str,
    options: list[str],
    allow_text: bool,
    *,
    strict_choice: bool = False,
) -> str | None:
    if strict_choice:
        if not isinstance(value, str) or _CONTROL_CHARS.search(value):
            return None
        return value if value in options else None
    for option in options:
        if option.lower() == value.lower():
            return option
    if allow_text and not _CONTROL_CHARS.search(value):
        return value.strip() or None
    return None


class GateStep(StepBase):
    """Interactive review gate.

    When running in an interactive terminal, prompts the user to choose
    an option (e.g. approve / reject). JSON and non-terminal invocations
    return ``PAUSED`` so the run can be resumed with a verdict.

    The user's choice is stored in ``output.choice``.  ``on_reject``
    controls abort / skip / retry behaviour.  ``verdict_input`` can name a
    workflow input to use as the choice when resuming non-interactively.
    A recording gate instead accepts an answer addressed to its occurrence ID.
    """

    type_key = "gate"

    #: Maximum number of ``show_file`` lines rendered at the prompt, so a
    #: large file cannot flood the terminal before the choice.
    MAX_SHOW_FILE_LINES = 200

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        record_decisions = config.get("record_decisions", False)
        if not isinstance(record_decisions, bool):
            return StepResult(StepStatus.FAILED, error="Gate 'record_decisions' must be a boolean.")
        if record_decisions and ("verdict_input" in config or context.inside_fan_out):
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'record_decisions' cannot be used with 'verdict_input' or inside fan-out.",
            )
        strict_choice = config.get("strict_choice", False)
        if not isinstance(strict_choice, bool):
            return StepResult(StepStatus.FAILED, error="Gate 'strict_choice' must be a boolean.")
        require_provenance = config.get("require_provenance", False)
        if not isinstance(require_provenance, bool):
            return StepResult(StepStatus.FAILED, error="Gate 'require_provenance' must be a boolean.")
        if require_provenance and not record_decisions:
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'require_provenance' requires 'record_decisions: true'.",
            )
        if strict_choice and ("verdict_input" in config or context.inside_fan_out):
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'strict_choice' cannot be used with 'verdict_input' or inside fan-out.",
            )
        if "binding" in config and not isinstance(config["binding"], dict):
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'binding' must be a mapping.",
            )

        state = config.get(GATE_STATE_KEY, {}) if record_decisions else {}
        previous = state.get("output", {})

        pending = record_decisions and "gate_id" in previous
        message = previous["message"] if pending else config.get("message", "Review required.")
        if not pending and isinstance(message, str) and "{{" in message:
            message = evaluate_expression(message, context)
        # Keep JSON values typed; only values the JSON checkpoint cannot
        # persist (e.g. native YAML dates) are stored as text.
        try:
            json.dumps(message)
        except (TypeError, ValueError):
            message = str(message)

        options = previous["options"] if pending else config.get("options", ["approve", "reject"])
        allow_text = previous.get("allow_text", False) if pending else config.get("allow_text", False)
        resolved_options = not pending and isinstance(options, str) and "{{" in options
        if resolved_options:
            options = evaluate_expression(options, context)
        on_reject = config.get("on_reject", "abort")
        has_verdict_input = "verdict_input" in config
        verdict_input = config.get("verdict_input")

        # ``validate`` rejects a non-list (or empty) ``options``, and requires
        # every option to be a string, but the engine does not auto-validate
        # before ``execute``. An unvalidated run with a scalar/dict/None
        # ``options`` would otherwise reach ``_prompt`` and crash the whole run
        # with a raw ``TypeError`` (``enumerate``/``len`` on a non-iterable) or
        # ``KeyError`` (indexing a dict); a non-string option would crash at the
        # ``choice.lower()`` reject check with ``AttributeError``. Fail this step
        # loudly instead — mirroring the switch 'cases' and command 'input'
        # guards. Checked before the non-TTY short-circuit so the error surfaces
        # in CI too, rather than PAUSING and crashing later on interactive resume.
        if (
            not isinstance(options, list)
            or not options
            or not all(isinstance(o, str) for o in options)
        ):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'options' must be a "
                    f"non-empty list of strings, got {type(options).__name__}."
                ),
                output={
                    "message": message,
                    "options": options,
                    "on_reject": on_reject,
                    "choice": None,
                },
            )

        # ``validate`` rejects an ``on_reject`` outside abort/skip/retry, but the
        # engine does not auto-validate before ``execute``. The reject branch
        # below handles only "abort" and "retry" and then falls through to its
        # ``on_reject == "skip"`` case, so on an unvalidated run any other value
        # makes a REJECTED gate report COMPLETED and the run walks straight past
        # the review the gate exists to enforce. Reachable by a capitalisation
        # slip ("Abort"), a guessed verb ("fail", "stop"), a non-string, or the
        # ``None`` that a bare ``on_reject:`` yields -- note ``config.get(k,
        # default)`` does NOT substitute the default for an explicit null. Fail
        # loudly instead, mirroring the ``options``/``verdict_input`` guards here.
        if on_reject not in ("abort", "skip", "retry"):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'on_reject' must be "
                    f"'abort', 'skip', or 'retry', got {on_reject!r}."
                ),
                output={
                    "message": message,
                    "options": options,
                    "on_reject": on_reject,
                    "choice": None,
                },
            )

        if has_verdict_input and (
            not isinstance(verdict_input, str) or not verdict_input
        ):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'verdict_input' must be "
                    "a non-empty string."
                ),
            )

        if has_verdict_input and context.inside_fan_out:
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'verdict_input' is "
                    "not supported inside fan-out templates."
                ),
            )

        if not isinstance(allow_text, bool):
            return StepResult(
                StepStatus.FAILED, error="Gate 'allow_text' must be a boolean."
            )
        if strict_choice and allow_text:
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'strict_choice' cannot be combined with 'allow_text: true'.",
            )
        if strict_choice:
            if len(set(options)) != len(options) or any(
                not option or option != option.strip() or _CONTROL_CHARS.search(option)
                for option in options
            ):
                return StepResult(
                    StepStatus.FAILED,
                    error="Strict gate choices must be distinct non-empty single-line strings without leading or trailing whitespace.",
                )
        if resolved_options or allow_text:
            normalized = {option.casefold() for option in options}
            if len(normalized) != len(options) or any(
                not option.strip() or _CONTROL_CHARS.search(option) for option in options
            ):
                return StepResult(
                    StepStatus.FAILED,
                    error="Gate choices must be distinct non-empty single-line strings.",
                )
            if not normalized.intersection(_REJECT_CHOICES):
                return StepResult(
                    StepStatus.FAILED,
                    error="Gate requires a 'reject' or 'abort' option for dynamic choices or text input.",
                )

        show_file = previous["show_file"] if pending else config.get("show_file")
        if not pending and isinstance(show_file, str) and "{{" in show_file:
            show_file = evaluate_expression(show_file, context)
        # ``evaluate_expression`` can return a non-string for a single
        # expression (e.g. a number from a prior step), and a literal
        # non-string is also possible; coerce so it is rendered rather
        # than silently skipped at the prompt.
        if show_file is not None:
            show_file = str(show_file)

        binding: dict[str, Any] | None = None
        if pending and "binding" in previous:
            binding = previous["binding"]
        elif not pending and "binding" in config:
            binding = _resolve_binding(config["binding"], context)

        output: dict[str, Any] = {
            "message": message,
            "options": options,
            "on_reject": on_reject,
            "show_file": show_file,
            "choice": None,
        }

        if allow_text:
            output["allow_text"] = True
        if strict_choice:
            output["strict_choice"] = True
        if require_provenance:
            output["require_provenance"] = True
        if binding is not None:
            output["binding"] = binding

        use_enhanced_record = strict_choice or require_provenance or binding is not None
        if record_decisions and use_enhanced_record:
            prompt_digest = (
                previous["prompt_digest"]
                if pending and isinstance(previous.get("prompt_digest"), str)
                else compute_gate_prompt_digest(
                    step_id=str(config.get("id", "")),
                    message=message,
                    options=options,
                    show_file=show_file,
                    binding=binding,
                )
            )
            output["prompt_digest"] = prompt_digest

        choice: str | None = None
        provenance: dict[str, Any] | None = None
        if record_decisions:
            if pending:
                output.update(gate_id=previous["gate_id"], decisions=previous["decisions"])
            else:
                history = context.steps.get(config["id"], {}).get("output", {}).get("decisions", [])
                output.update(gate_id=uuid4().hex, decisions=history)
            choice = state.get("choice")
            provenance = state.get("provenance")

        bound_verdict_input: str | None = None
        if verdict_input is not None:
            value = context.inputs.get(verdict_input)
            if value is not None and value != "":
                if not isinstance(value, str):
                    return StepResult(
                        status=StepStatus.FAILED,
                        output=output,
                        error=(
                            f"Gate step {config.get('id', '?')!r}: verdict input "
                            f"{verdict_input!r} must be a string, got "
                            f"{type(value).__name__}."
                        ),
                    )
                choice = resolve_choice(value, options, allow_text, strict_choice=strict_choice)
                if choice is None:
                    if allow_text:
                        reason = "must contain non-empty single-line text."
                    else:
                        reason = f"value {value!r} does not match any configured option."
                    return StepResult(
                        status=StepStatus.FAILED,
                        output=output,
                        error=f"Gate step {config.get('id', '?')!r}: verdict input {verdict_input!r} {reason}",
                    )
                bound_verdict_input = verdict_input

        if choice is None:
            # Non-interactive: pause for later resume (the file is not read here)
            if not context.allow_gate_prompt or sys.stdin is None or not sys.stdin.isatty():
                return StepResult(status=StepStatus.PAUSED, output=output)

            # Interactive: prompt the user. ``show_file`` contents are folded
            # into the displayed message so the operator can review the
            # referenced material before choosing. Composing the prompt text
            # here keeps file handling out of the interactive input loop.
            prompt = self._compose_prompt(message, show_file)
            if strict_choice:
                choice = self._prompt(prompt, options, strict_choice=True)
            elif allow_text:
                choice = self._prompt(prompt, options, allow_text=True)
            else:
                choice = self._prompt(prompt, options)
            if record_decisions and use_enhanced_record:
                gid = output["gate_id"]
                provenance = {
                    "channel": "terminal_tty",
                    "trust_level": "verified_human",
                    "harness": "terminal",
                    "gate_id": gid,
                    "interaction_id": f"tty:{gid}",
                    "reference": f"terminal:tty:{gid}",
                }
        output["choice"] = choice
        if provenance is not None:
            output["provenance"] = provenance

        # Match rejection case-insensitively. ``_prompt`` echoes the option's
        # original casing, and ``validate`` accepts a reject option
        # case-insensitively (``o.lower() in {"reject", "abort"}``), so a gate
        # authored as ``options: [Approve, Reject]`` passes validation. Comparing
        # ``choice`` case-sensitively here would then treat a ``Reject`` pick as
        # approval and silently skip the abort — the reject path must agree with
        # the check that let the option through.
        if choice.lower() in _REJECT_CHOICES:
            if on_reject == "abort":
                output["aborted"] = True
                return StepResult(
                    status=StepStatus.FAILED,
                    output=output,
                    error=f"Gate rejected by user at step {config.get('id', '?')!r}",
                )
            if on_reject == "retry":
                # Pause so the next resume re-executes this gate
                if bound_verdict_input is not None:
                    context.inputs[bound_verdict_input] = ""
                if record_decisions:
                    output["gate_id"] = uuid4().hex
                    output["choice"] = None
                    output.pop("provenance", None)
                return StepResult(status=StepStatus.PAUSED, output=output)
            # on_reject == "skip" → completed, downstream steps decide
            return StepResult(status=StepStatus.COMPLETED, output=output)

        if record_decisions:
            if use_enhanced_record or provenance is not None:
                decision_entry: dict[str, Any] = {
                    "gate_id": output["gate_id"],
                    "step_id": str(config.get("id", "")),
                    "question": message,
                    "choice": choice,
                }
                if "prompt_digest" in output:
                    decision_entry["prompt_digest"] = output["prompt_digest"]
                if "binding" in output:
                    decision_entry["binding"] = output["binding"]
                if provenance is not None:
                    decision_entry["provenance"] = provenance
            else:
                decision_entry = {
                    "gate_id": output["gate_id"],
                    "question": message,
                    "choice": choice,
                }
            output["decisions"] = [*output["decisions"], decision_entry]
            output["last_decision"] = decision_entry
        return StepResult(status=StepStatus.COMPLETED, output=output)

    @classmethod
    def _compose_prompt(cls, message: object, show_file: str | None) -> str:
        """Build the gate's display text.

        ``message`` may be a non-string (e.g. a YAML numeric literal that
        ``execute`` does not coerce), so it is rendered through ``str``.
        When ``show_file`` names a file, its contents (read safely, see
        ``_read_show_file``) are appended below the message so the operator
        can review the referenced material before choosing. Always returns a
        ``str`` — possibly multi-line — for ``_prompt`` to render in the box.
        """
        text = str(message)
        if not show_file:
            return text
        # The path is opened with the original value but displayed stripped,
        # so a path that itself contains escapes cannot spoof the terminal.
        header = f"{_CONTROL_CHARS.sub('', show_file)}:"
        body = "\n".join(
            [header, *(f"  {line}" for line in cls._read_show_file(show_file))]
        )
        return f"{text}\n\n{body}"

    @staticmethod
    def _prompt(
        message: str,
        options: list[str],
        *,
        allow_text: bool = False,
        strict_choice: bool = False,
    ) -> str:
        """Display the gate message and prompt for a choice.

        ``message`` may span multiple lines (e.g. when review material has
        been folded in); each line is rendered inside the gate box.
        """
        print("\n  ┌─ Gate ─────────────────────────────────────")
        for line in message.split("\n"):
            print(f"  │ {line}" if line else "  │")
        print("  │")
        for i, opt in enumerate(options, 1):
            label = opt if (allow_text or strict_choice) else f"[{i}] {opt}"
            print(f"  │  {label}")
        print("  └────────────────────────────────────────────")

        if strict_choice:
            prompt = "  Enter exact option value: "
        elif allow_text:
            prompt = "  Enter your response or a named option: "
        else:
            prompt = f"  Choose [1-{len(options)}]: "
        while True:
            try:
                raw_input = input(prompt)
            except KeyboardInterrupt:
                # Ctrl+C is not a gate verdict at all. ``WorkflowEngine.execute``
                # and ``WorkflowEngine.resume`` turn a propagated
                # KeyboardInterrupt into ``RunStatus.PAUSED`` plus a
                # ``workflow_interrupted`` log event, so the operator can pick
                # the run back up with ``sdd workflow resume``. Swallowing it here produced a
                # *decision* instead -- ``on_reject`` then fired, usually
                # aborting the whole run -- which is the one outcome an
                # interrupted reviewer did not choose. Re-raise so the gate
                # behaves like every other step under Ctrl+C.
                print()
                raise
            except EOFError:
                # EOF is different: stdin is closed, so there is no operator to
                # resume and pausing would strand the run. Fall back to a
                # rejection, which is the safe verdict for an unanswered review.
                #
                # ``options[-1]`` assumed the reject option is last, but
                # ``validate`` only requires that *some* option is
                # 'reject'/'abort' -- never that it is last. So
                # ``options: [approve, reject, request-changes]`` validated
                # clean and EOF resolved to 'request-changes', which
                # ``execute`` does not classify as a rejection: the gate
                # reported COMPLETED and the run walked past the human review.
                # Prefer the declared reject/abort option; for the documented
                # default ``[approve, reject]`` this is the previous behaviour.
                print()
                return next(
                    (o for o in options if o.lower() in _REJECT_CHOICES),
                    options[-1],
                )
            if strict_choice:
                resolved = resolve_choice(raw_input, options, False, strict_choice=True)
                if resolved is not None:
                    return resolved
                print("  Invalid choice. Enter one exact displayed option value.")
                continue
            raw = raw_input.strip()
            # isdecimal() (not isdigit()): int() accepts exactly the decimal-digit
            # set, whereas isdigit() also returns True for superscripts/subscripts
            # (e.g. "²") that int() then rejects with ValueError — crashing
            # this interactive loop.
            if not allow_text and raw.isdecimal() and 1 <= int(raw) <= len(options):
                return options[int(raw) - 1]
            # Also accept the option name directly
            if raw.lower() in [o.lower() for o in options]:
                return next(o for o in options if o.lower() == raw.lower())
            if allow_text:
                if raw and not _CONTROL_CHARS.search(raw):
                    return raw
                print("  Enter a non-empty single-line response.")
            else:
                print(f"  Invalid choice. Enter 1-{len(options)} or an option name.")

    @staticmethod
    def _read_show_file(show_file: str) -> list[str]:
        """Return the lines of ``show_file`` for display.

        Reads at most ``MAX_SHOW_FILE_LINES`` lines so a large file cannot
        flood the prompt, and returns a short notice instead of raising
        when the file is missing, undecodable, or names an invalid path,
        so a misconfigured ``show_file`` never breaks the interactive
        prompt. ``ValueError`` covers paths the OS rejects outright (e.g.
        an embedded NUL byte), which ``Path.open`` raises before any I/O.

        Control characters are stripped from each line so file content
        cannot inject ANSI escape sequences into the terminal.
        """
        lines: list[str] = []
        truncated = False
        try:
            with Path(show_file).open(encoding="utf-8") as handle:
                for line in handle:
                    if len(lines) >= GateStep.MAX_SHOW_FILE_LINES:
                        truncated = True
                        break
                    lines.append(_CONTROL_CHARS.sub("", line.rstrip("\n")))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            # ``exc`` echoes the (possibly hostile) path, so strip it too.
            return [_CONTROL_CHARS.sub("", f"(could not read file: {exc})")]
        if not lines and not truncated:
            return ["(file is empty)"]
        if truncated:
            lines.append(
                f"… (output truncated at {GateStep.MAX_SHOW_FILE_LINES} lines)"
            )
        return lines

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        record_decisions = config.get("record_decisions", False)
        if not isinstance(record_decisions, bool):
            errors.append("Gate 'record_decisions' must be a boolean.")
        if record_decisions is True and "verdict_input" in config:
            errors.append("Gate 'record_decisions' cannot be used with 'verdict_input'.")
        strict_choice = config.get("strict_choice", False)
        if not isinstance(strict_choice, bool):
            errors.append("Gate 'strict_choice' must be a boolean.")
        require_provenance = config.get("require_provenance", False)
        if not isinstance(require_provenance, bool):
            errors.append("Gate 'require_provenance' must be a boolean.")
        if require_provenance is True and record_decisions is not True:
            errors.append("Gate 'require_provenance' requires 'record_decisions: true'.")
        if strict_choice is True and "verdict_input" in config:
            errors.append("Gate 'strict_choice' cannot be used with 'verdict_input'.")
        if "binding" in config:
            binding = config["binding"]
            if not isinstance(binding, dict) or not all(
                isinstance(k, str) and k.strip() for k in binding
            ):
                errors.append("Gate 'binding' must be a mapping with non-empty string keys.")
        if "message" not in config:
            errors.append(
                f"Gate step {config.get('id', '?')!r} is missing 'message' field."
            )
        options = config.get("options", ["approve", "reject"])
        allow_text = config.get("allow_text", False)
        if not isinstance(allow_text, bool):
            errors.append("Gate 'allow_text' must be a boolean.")
        if strict_choice is True and allow_text is True:
            errors.append("Gate 'strict_choice' cannot be combined with 'allow_text: true'.")
        # Expressions are checked after resolution, before pausing or settling.
        if not (isinstance(options, str) and "{{" in options):
            if not isinstance(options, list) or not options:
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: 'options' must be a non-empty list."
                )
            elif not all(isinstance(o, str) for o in options):
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: all options must be strings."
                )
            elif strict_choice is True and (
                len(set(options)) != len(options)
                or any(not o or o != o.strip() or _CONTROL_CHARS.search(o) for o in options)
            ):
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: strict_choice options must be distinct non-empty single-line strings without leading or trailing whitespace."
                )
        on_reject = config.get("on_reject", "abort")
        if on_reject not in ("abort", "skip", "retry"):
            errors.append(
                f"Gate step {config.get('id', '?')!r}: 'on_reject' must be "
                f"'abort', 'skip', or 'retry'."
            )
        if "verdict_input" in config and (
            not isinstance(config["verdict_input"], str) or not config["verdict_input"]
        ):
            errors.append(
                f"Gate step {config.get('id', '?')!r}: 'verdict_input' must be "
                "a non-empty string."
            )
        # Only inspect option text when every option is a string; otherwise the
        # `o.lower()` below would raise AttributeError on a non-string option
        # (already reported above) and break validate_workflow's never-raise contract.
        if (
            (on_reject in ("abort", "retry") or allow_text is True)
            and isinstance(options, list)
            and all(isinstance(o, str) for o in options)
        ):
            if not any(o.lower() in _REJECT_CHOICES for o in options):
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: on_reject={on_reject!r} "
                    f"but options has no 'reject' or 'abort' choice."
                )
        return errors
