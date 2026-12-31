"""Stable rule families for local and hosted review."""

from dataclasses import dataclass


HINTS = {
    "SDD101": "Resolve the reference against authorized sources and restore the scope binding.",
    "SDD201": "Provide a complete criterion and matching rule for each obligation.",
    "SDD301": "Restore the evidence contract and bind results to the current verification step.",
    "SDD401": "Restore independent review and the single authorized writer.",
    "SDD501": "Route the success path through its validated exit and required guards.",
    "SDD601": "Bind the current version and snapshot, then reassess affected proof.",
    "ARCH101": "Remove the prohibited dependency or move repository checks outside Core.",
    "ARCH102": "Migrate the operation to FileHelper within the trusted root.",
    "ARCH103": "Restore the documented Core package map and Python scripts.",
    "ARCH104": "Use the current package and Role names.",
    "PROMPT101": "Restore the required prompt sections, script and registered guide references.",
    "PROMPT102": "Leave dispatch to the workflow and Harness and remove retired references.",
    "ROLE101": "Restore the Role's domain and nonempty professional principles at their source.",
    "ROLE201": "Match Command fields, Guides and templates to the professional tree. Check runtime links against the registry.",
    "ROLE202": "Use the shared artifact contract in place of another Command's instructions.",
    "ROLE301": "Bind the Guide to its one registered Command and inherit its limits.",
    "ROLE401": "Reconcile the logical artifact and field operation with their authorized writers.",
    "ROLE501": "Resolve the permission against its declared target, authorized mode and decision.",
    "CI101": "Pin external actions to a full commit and retain read-only check permissions.",
    "CI102": "Restore the PR lint job, base and head, audit and independent prerequisites.",
    "CI103": "Restore the supported matrix, release inputs and scheduled checks.",
    "CI104": "Use unquoted repository globs that match documentation files.",
}


@dataclass(frozen=True)
class Finding:
    code: str
    path: str
    reason: str

    def __str__(self):
        return f"{self.code} {self.path}: {self.reason}. {HINTS[self.code]}"
