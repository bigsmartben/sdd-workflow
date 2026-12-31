"""Professional prompt identities shared by repository lint and the review UI."""

from dataclasses import dataclass
import re

CATALOG = "templates/command-templates.json"
PROMPTS = "templates/prompts"
HEADINGS = {
    "role": ("Core value", "Professional responsibilities", "Judgment principles", "Boundaries"),
    "command": ("Input", "What", "Output", "Constraints", "How to Verify"),
    "guide": ("Practice",),
}


@dataclass(frozen=True)
class PromptSource:
    key: str
    name: str
    kind: str
    owner: str
    path: str
    templates: tuple[str, ...] = ()
    attachments: tuple[str, ...] = ()

    @property
    def parent(self):
        return self.key.rpartition(".")[0]


def _identifier(value):
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", value):
        raise ValueError(f"Invalid professional prompt identifier: {value!r}")
    return value


def sources(index):
    """Only catalog keys select source files. Guide IDs are local to their Command."""
    for owner, commands in index.items():
        role = _identifier(owner.lower())
        directory = f"{PROMPTS}/{role}"
        yield PromptSource(role, owner, "role", owner, f"{directory}/role.md")
        for command, spec in commands.items():
            key = f"{role}.{_identifier(command)}"
            path = f"{directory}/{command}"
            yield PromptSource(
                key, command, "command", owner, f"{path}/command.md",
                tuple(spec["templates"]), tuple(spec.get("attachments", ())),
            )
            for guide, templates in spec.get("guides", {}).items():
                yield PromptSource(
                    f"{key}.{_identifier(guide)}", guide, "guide", owner,
                    f"{path}/guides/{guide}.md", tuple(templates),
                )
