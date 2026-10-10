# SPDX-License-Identifier: MIT
"""Human argparse prose only; no locale I/O or wire-message translation."""
from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

@dataclass(frozen=True)
class Definition:
    context: str
    english: str
    parameters: tuple[str, ...] = ()

DEFINITIONS = MappingProxyType({
    "rclone.help.description": Definition(
        "Top-level description. Preserve the authored/UNTESTED and no-admission meaning.",
        "Authored, runtime-UNTESTED local staged-archive companion. No implicit admission.",
    ),
    "rclone.help.admission": Definition(
        "--admission help. Source does not supply qualified runtime admission.",
        "canonical explicit qualified runtime admission; not supplied by source",
    ),
})

def render(message_id: str, *, catalog: Mapping[str, str] | None = None) -> str:
    """Known IDs fall back wholly to English; this fragment has no parameters."""
    definition = DEFINITIONS[message_id]
    value = None if catalog is None else catalog.get(message_id)
    if type(value) is not str or not value.strip():
        return definition.english
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return definition.english
    return value

def argparse_description(message_id: str, *, catalog=None) -> str:
    value = render(message_id, catalog=catalog)
    return value.replace("%", "%%") if "%(prog)" in value else value

def argparse_help(message_id: str, *, catalog=None) -> str:
    return render(message_id, catalog=catalog).replace("%", "%%")
