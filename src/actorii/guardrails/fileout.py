"""Automatic `.act` Source File-Out Manager (`actorii.guardrails.fileout`).

Solves the classic Smalltalk/Actor "Image Rot" problem where dynamically
evaluated or JIT-synthesized methods live only inside the binary/JSON `.img`
snapshot and become invisible to Git version control.

Whenever a class or method is admitted into the live `ActorVM`, `ActorFileOutManager`
exports a clean, deterministic, Git-diffable `.act` source file for that class.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
from typing import Any, List, Optional, Union

from actorii.core import ActorClass, ActorObject, Symbol
from actorii.vm import CompiledMethod


def _escape_actor_string(val: str) -> str:
    """Escape a Python string for safe single-line 1993 Actor double-quoted string emission."""
    return (
        val.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


_BARE_SYMBOL_RE = re.compile(r"^[A-Za-z_?][A-Za-z0-9_?]*$")


def _format_symbol_literal(sym_name: str) -> str:
    clean = str(sym_name).lstrip("#")
    if _BARE_SYMBOL_RE.match(clean):
        return f"#{clean}"
    escaped_sq = clean.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "\\r")
    return f"#'{escaped_sq}'"


def _format_actor_literal(val: Any, depth: int = 0) -> Optional[str]:
    """Recursively serialize scalar and collection ivar values into valid Actor literal expressions."""
    if depth > 6 or val is None:
        return None
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, Symbol):
        return _format_symbol_literal(val.name)
    if isinstance(val, (int, float)):
        return repr(val)
    if isinstance(val, str):
        return f'"{_escape_actor_string(val)}"'
    if hasattr(val, "_entries") and isinstance(getattr(val, "_entries"), dict):
        key_map = getattr(val, "_key_map", {}) or {}
        pairs: List[str] = []
        for k, v in val._entries.items():
            orig_k = key_map.get(k, k)
            if isinstance(orig_k, Symbol):
                kl: Optional[str] = _format_symbol_literal(orig_k.name)
            elif isinstance(orig_k, str):
                kl = f'"{_escape_actor_string(orig_k)}"'
            else:
                kl = _format_actor_literal(orig_k, depth + 1)
            vl = _format_actor_literal(v, depth + 1)
            if kl is not None and vl is not None:
                pairs.append(f"{kl}: {vl}")
        return "#{" + ", ".join(pairs) + "}"
    if isinstance(val, (list, tuple)):
        items: List[str] = []
        for x in val:
            xl = _format_actor_literal(x, depth + 1)
            if xl is None:
                return None
            items.append(xl)
        if getattr(val, "class_name", "") == "OrderedCollection":
            return "[" + ", ".join(items) + "]"
        return "#(" + ", ".join(items) + ")"
    return None


class ActorFileOutManager:
    """Exports live `ActorClass` definitions and `CompiledMethod` sources to `.act` files."""

    def __init__(self, output_dir: Optional[Union[str, Path]] = None) -> None:
        self.output_dir = Path(output_dir) if output_dir is not None else Path("/tmp/actorii_engram_fileout")

    def format_class_source(self, vm: Any, class_name: str) -> str:
        """Generate a complete, standalone 1993 `.act` source file for `class_name`."""
        cls = vm.hierarchy.get(class_name)
        if cls is None:
            raise KeyError(f"Class '{class_name}' not found in ActorVM hierarchy")

        super_name = cls._bases[0] if getattr(cls, "_bases", None) else "Object"
        ivars: List[str] = list(getattr(cls, "ivars", []))
        ivar_literals = " ".join(f"#{iv}" for iv in ivars)

        lines: List[str] = [
            f"/* =========================================================================",
            f" * FILE-OUT: {class_name}.act",
            f" * Auto-exported from live ActorII Image Hierarchy",
            f" * Superclass: {super_name} | Instance Variables ({len(ivars)}): {ivars}",
            f" * ========================================================================= */",
            "",
            f"inherit({super_name}, #{class_name}, #({ivar_literals}), {len(ivars)}, nil)!!",
            f"now({class_name})!!",
            "",
        ]

        methods_dict = getattr(cls, "_class_methods", {})
        for sel in sorted(methods_dict.keys()):
            if sel == "new":
                continue
            m = methods_dict[sel]
            if isinstance(m, CompiledMethod) and getattr(m, "source", None):
                src = m.source.strip()
                if not src.endswith("!!"):
                    src = src.rstrip("!") + "!!"
                tag = "Synthesized (JIT)" if getattr(m, "synthesized", False) else "Compiled"
                tier = getattr(m, "risk_tier", None)
                tier_str = f" | RiskTier={int(tier)}" if tier is not None else ""
                lines.append(f"/* Method: {class_name}>>{sel} [{tag}{tier_str}] */")
                lines.append(src)
                lines.append("")

        actor_pool = vm.global_vars.get("Actor", {})
        inst = actor_pool.get(class_name) or actor_pool.get(Symbol(class_name))
        if (
            inst is not None
            and not isinstance(inst, ActorClass)
            and hasattr(inst, "_fields")
            and isinstance(inst._fields, dict)
        ):
            lines.append(f"Actor[#{class_name}] := new({class_name})!!")
            for fk, fv in inst._fields.items():
                val_lit = _format_actor_literal(fv)
                if val_lit is not None:
                    lines.append(f"Actor[#{class_name}].{fk} := {val_lit}!!")

        return "\n".join(lines).rstrip() + "\n"

    def file_out_class(self, vm: Any, class_name: str) -> Path:
        """Write `<output_dir>/<class_name>.act` atomically and return its path."""
        raw_name = str(class_name or "")
        if not raw_name or "/" in raw_name or "\\" in raw_name or ".." in raw_name:
            raise ValueError(f"Unsafe class name for file-out: {class_name!r}")
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", raw_name).lstrip(".")
        if not safe_name:
            raise ValueError(f"Unsafe class name for file-out: {class_name!r}")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        target_path = self.output_dir / f"{safe_name}.act"
        content = self.format_class_source(vm, class_name)
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.output_dir,
                prefix=f".{safe_name}.",
                suffix=".act.tmp",
                delete=False,
            ) as tmp_f:
                tmp_f.write(content)
                tmp_path = Path(tmp_f.name)
            os.replace(tmp_path, target_path)
            tmp_path = None
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        return target_path
