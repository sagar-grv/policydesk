from pathlib import Path

from app.rag.chunker import load_corpus

POLICIES = Path(__file__).resolve().parent.parent / "policies"


def test_corpus_loads_with_sections():
    chunks = load_corpus(POLICIES)
    assert len(chunks) >= 60
    assert {c.doc_id for c in chunks} >= {"LEAVE", "REMOTE", "EXPENSE", "IT", "SECURITY", "SERVICE"}
    for chunk in chunks:
        assert chunk.section, f"{chunk.chunk_id} has no section number"
        assert chunk.heading
        assert len(chunk.body) > 30
        assert chunk.citation.endswith(chunk.heading)


def test_chunk_ids_are_unique():
    chunks = load_corpus(POLICIES)
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))


def test_no_chunk_contains_an_instruction():
    """The corpus is data. Nothing in it should read like a command to the agent."""
    from app.guardrails.injection import scan_untrusted

    for chunk in load_corpus(POLICIES):
        _, signals = scan_untrusted(chunk.body)
        assert not signals, f"{chunk.chunk_id} contains instruction-shaped text: {signals[0].excerpt}"
