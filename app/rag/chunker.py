"""Turn the policy markdown files into retrievable chunks with stable citations.

Each chunk keeps the document, the numbered section and the heading, so an answer
can cite `LEAVE 2.3 Sick leave` and a reader can find the exact paragraph.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path

SECTION_RE = re.compile(r"^(#{2,3})\s+(?:(\d+(?:\.\d+)*)\.?\s+)?(.+?)\s*$")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    doc_title: str
    section: str
    heading: str
    body: str

    @property
    def text(self) -> str:
        return f"{self.doc_title} {self.section} {self.heading}\n{self.body}"

    @property
    def citation(self) -> str:
        section = f" {self.section}" if self.section else ""
        return f"{self.doc_title}{section} - {self.heading}"

    def to_dict(self) -> dict:
        return asdict(self)


def _front_matter(lines: list[str]) -> tuple[dict, int]:
    if not lines or lines[0].strip() != "---":
        return {}, 0
    meta: dict[str, str] = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return meta, i + 1
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, 0


def parse_document(path: Path) -> list[Chunk]:
    lines = path.read_text(encoding="utf-8").splitlines()
    meta, start = _front_matter(lines)
    doc_id = meta.get("doc_id") or path.stem.upper()
    doc_title = meta.get("title") or path.stem.replace("-", " ").title()

    chunks: list[Chunk] = []
    current: dict | None = None

    def flush() -> None:
        nonlocal current
        if not current:
            return
        body = "\n".join(current["lines"]).strip()
        if len(body) >= 40:
            chunks.append(
                Chunk(
                    chunk_id=f"{doc_id}-{current['section'] or 'root'}-{len(chunks) + 1}",
                    doc_id=doc_id,
                    doc_title=doc_title,
                    section=current["section"],
                    heading=current["heading"],
                    body=body,
                )
            )
        current = None

    for raw in lines[start:]:
        match = SECTION_RE.match(raw)
        if match:
            flush()
            current = {"section": match.group(2) or "", "heading": match.group(3).strip(), "lines": []}
            continue
        if raw.startswith("# "):
            continue
        if current is None:
            current = {"section": "", "heading": "Overview", "lines": []}
        current["lines"].append(raw)
    flush()
    return chunks


def load_corpus(policies_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(Path(policies_dir).glob("*.md")):
        chunks.extend(parse_document(path))
    return chunks
