"""Portable, strictly sanitized, read-only cognitive memory pack for offline/containerized ActorII runs.

Allows `ActorMemoryGraph` and `ActorGrammarGraph` to hydrate verified public `:ActorEngram`
modules, recall task-relevant curated `:ActorEpisode` lessons, and look up `:ActorLearnedFix`
hints in stateless containers (e.g. AgentBeats / Docker) with zero Neo4j network calls,
0 MB GPU VRAM, and strict privacy/PII isolation.
"""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

PORTABLE_PACK_SCHEMA_VERSION = "1.0"

_STOP_WORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "into", "that", "this", "are", "was", "were",
        "what", "when", "where", "which", "who", "how", "many", "much", "did", "does", "have",
        "has", "had", "can", "you", "your", "our", "all", "not", "but", "use", "using", "only",
        "file", "files", "path", "data", "run", "task", "goal", "step", "steps", "output",
        "write", "read", "check", "verify", "valid", "make", "sure", "clean", "best", "first",
        "then", "also", "must", "should", "will", "about", "after", "before", "each", "more",
        "most", "than", "into", "onto", "over", "under", "very", "just", "like", "need",
        "competition", "benchmark", "submission", "working", "directory", "container", "offline",
    }
)

# Patterns that MUST NEVER appear anywhere in a public portable memory pack.
FORBIDDEN_PRIVACY_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("private_ipv4_192", re.compile(r"\b192\.168\.\d{1,3}\.\d{1,3}\b")),
    ("tailscale_ipv4_100", re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b")),
    ("private_ipv4_10", re.compile(r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")),
    ("host_home_path", re.compile(r"/home/skippy\b", re.IGNORECASE)),
    ("host_name_valkyrie", re.compile(r"\bvalkyrie\b", re.IGNORECASE)),
    ("host_name_jetson", re.compile(r"\bjetson\b", re.IGNORECASE)),
    ("personal_user_skippy", re.compile(r"\bskippy\b", re.IGNORECASE)),
    ("personal_handle_kvandixon", re.compile(r"\bkvandixon\b", re.IGNORECASE)),
    ("personal_telegram", re.compile(r"\btelegram\b", re.IGNORECASE)),
    ("tunnel_domain", re.compile(r"trycloudflare\.com", re.IGNORECASE)),
    ("personal_food_domain", re.compile(r"\b(?:food_plan|pantry|h2hservice|h2hitem|recipescorer)\b", re.IGNORECASE)),
    ("kaggle_token", re.compile(r"\b(?:KGAT_[A-Za-z0-9_-]{8,}|0b16e4ad[0-9a-f]{24})\b", re.IGNORECASE)),
    ("github_token", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("openai_secret_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("bearer_tunnel_token", re.compile(r"\bbilby[A-Za-z0-9]{24,}\b")),
    ("live_chat_session", re.compile(r"\blive_bilby\b", re.IGNORECASE)),
)


def validate_portable_memory_pack_privacy(pack_data: Dict[str, Any]) -> List[str]:
    """Return a list of privacy violations found in `pack_data` (empty list == strictly clean)."""
    serialized = json.dumps(pack_data, ensure_ascii=False)
    violations: List[str] = []
    for label, pat in FORBIDDEN_PRIVACY_PATTERNS:
        m = pat.search(serialized)
        if m:
            violations.append(f"{label}: matched {m.group(0)!r}")
    return violations


def _tokenize(text: str) -> List[str]:
    raw = re.findall(r"[A-Za-z0-9_]+", str(text or "").lower())
    out: List[str] = []
    for w in raw:
        if len(w) >= 3 and w not in _STOP_WORDS:
            out.append(w)
    return out


def _stem_set(tokens: Sequence[str]) -> set[str]:
    stems: set[str] = set()
    for w in tokens:
        stems.add(w)
        if len(w) >= 6:
            stems.add(w[:5])
    return stems


class PortableMemoryPack:
    """In-memory read-only retriever over a sanitized JSON cognitive memory snapshot."""

    def __init__(self, data: Dict[str, Any], source_path: str = "") -> None:
        self.source_path = str(source_path or "")
        self.schema_version = str(data.get("schema_version") or PORTABLE_PACK_SCHEMA_VERSION)
        self.generated_at = str(data.get("generated_at") or "")
        self.engrams: List[Dict[str, Any]] = [
            dict(e) for e in (data.get("engrams") or []) if isinstance(e, dict) and e.get("name")
        ]
        self.episodes: List[Dict[str, Any]] = [
            dict(e) for e in (data.get("episodes") or []) if isinstance(e, dict) and e.get("content")
        ]
        self.learned_fixes: List[Dict[str, Any]] = [
            dict(f) for f in (data.get("learned_fixes") or []) if isinstance(f, dict) and f.get("fixed_code")
        ]

        # Precompute IDF weights across episodes for sharp, low-noise lexical retrieval
        self._ep_docs: List[Tuple[set[str], set[str], Dict[str, Any]]] = []
        df: Dict[str, int] = {}
        for ep in self.episodes:
            tag_toks = _stem_set(_tokenize(" ".join(ep.get("tags") or []) + " " + str(ep.get("session_id") or "")))
            body_toks = _stem_set(_tokenize(str(ep.get("content") or "")))
            combined = tag_toks | body_toks
            for tok in combined:
                df[tok] = df.get(tok, 0) + 1
            self._ep_docs.append((tag_toks, body_toks, ep))
        n_docs = max(1, len(self._ep_docs))
        self._idf: Dict[str, float] = {
            tok: math.log((n_docs + 1.0) / (cnt + 0.5)) + 1.0 for tok, cnt in df.items()
        }

        self._engram_by_name: Dict[str, Dict[str, Any]] = {
            str(e["name"]): e for e in self.engrams
        }

    def summary(self) -> str:
        eng_names = ", ".join(sorted(self._engram_by_name.keys())[:10]) or "none"
        return (
            f"PortableMemoryPack (read-only, v{self.schema_version}): "
            f"{len(self.engrams)} engrams [{eng_names}], "
            f"{len(self.episodes)} curated lessons, "
            f"{len(self.learned_fixes)} learned fixes"
        )

    def get_engram(self, name: str) -> Optional[Dict[str, Any]]:
        return self._engram_by_name.get(str(name or "").strip())

    def search_engrams(self, goal_text: str = "", top_k: int = 3) -> List[Dict[str, Any]]:
        if not self.engrams:
            return []
        q_stems = _stem_set(_tokenize(goal_text))
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for e in self.engrams:
            if not q_stems:
                scored.append((1.0, e))
                continue
            hay = " ".join(
                [
                    str(e.get("name") or ""),
                    str(e.get("description") or ""),
                    " ".join(str(t) for t in (e.get("tags") or [])),
                    " ".join(str(s) for s in (e.get("signatures") or [])),
                ]
            )
            e_stems = _stem_set(_tokenize(hay))
            overlap = len(q_stems & e_stems)
            score = overlap / max(1.0, math.sqrt(len(q_stems) * max(1, len(e_stems))))
            # Always keep universally applicable playbooks with a modest baseline score
            if e.get("always_hydrate"):
                score = max(score, 0.25)
            if score > 0.0:
                scored.append((score, e))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [e for _, e in scored[: max(1, int(top_k))]]

    def search_episodes(
        self,
        query_text: str,
        *,
        top_k: int = 4,
        min_score: float = 0.12,
    ) -> List[Tuple[float, Dict[str, Any]]]:
        q_tokens = _tokenize(query_text)
        if not q_tokens or not self._ep_docs:
            return []
        q_stems = _stem_set(q_tokens)
        # Normalize against the top-24 highest-IDF query stems so very long goal prompts
        # don't dilute genuine domain matches.
        q_weighted = sorted(
            ((self._idf.get(tok, 1.0), tok) for tok in q_stems),
            key=lambda x: x[0],
            reverse=True,
        )[:28]
        max_possible = sum(w for w, _ in q_weighted) or 1.0

        hits: List[Tuple[float, Dict[str, Any]]] = []
        for tag_stems, body_stems, ep in self._ep_docs:
            tag_num = sum(w for w, tok in q_weighted if tok in tag_stems)
            body_num = sum(w for w, tok in q_weighted if tok in body_stems and tok not in tag_stems)
            raw_score = (1.65 * tag_num + 1.0 * body_num) / (1.65 * max_possible)
            score = min(1.0, raw_score)
            if score >= float(min_score):
                hits.append((score, ep))
        hits.sort(key=lambda item: item[0], reverse=True)
        return hits[: max(1, int(top_k))]

    def search_learned_fixes(self, error_text: str, *, top_k: int = 2) -> List[Dict[str, Any]]:
        err_low = str(error_text or "").strip().lower()
        if not err_low or not self.learned_fixes:
            return []
        err_stems = _stem_set(_tokenize(err_low))
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for lf in self.learned_fixes:
            summary = str(lf.get("error_summary") or "").lower()
            if not summary:
                continue
            if summary in err_low or err_low in summary:
                score = 1.0
            else:
                s_stems = _stem_set(_tokenize(summary))
                overlap = len(err_stems & s_stems)
                if overlap < 2:
                    continue
                score = overlap / max(1.0, math.sqrt(len(err_stems) * max(1, len(s_stems))))
            if score >= 0.30:
                scored.append((score, lf))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [lf for _, lf in scored[: max(1, int(top_k))]]


_PACK_CACHE: Dict[Tuple[str, float], PortableMemoryPack] = {}


def load_portable_memory_pack(path: Optional[str] = None) -> Optional[PortableMemoryPack]:
    """Load and cache a validated read-only `PortableMemoryPack` from disk, or return None."""
    raw = str(path if path is not None else os.environ.get("ACTORII_MEMORY_PACK", "")).strip()
    if not raw or raw.lower() in ("none", "off", "0", "false", "disabled"):
        return None
    p = Path(raw)
    if not p.is_file():
        return None
    try:
        resolved = str(p.resolve())
        mtime = p.stat().st_mtime
        cache_key = (resolved, mtime)
        cached = _PACK_CACHE.get(cache_key)
        if cached is not None:
            return cached
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        pack = PortableMemoryPack(data, source_path=resolved)
        if len(_PACK_CACHE) > 8:
            _PACK_CACHE.clear()
        _PACK_CACHE[cache_key] = pack
        return pack
    except Exception:
        return None
