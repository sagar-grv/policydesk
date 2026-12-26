import pytest

from app.agent.compose import policy_answer

CASES = [
    ("What's the notice period for earned leave of more than five days?", "LEAVE", "3.1"),
    ("Can I carry forward unused earned leave?", "LEAVE", "2.3"),
    ("How many casual days can I take in a row?", "LEAVE", "2.1"),
    ("What's the SLA for a P2 ticket?", "SERVICE", "3"),
    ("How do I get VPN access?", "IT", "8"),
    ("What is the hotel limit in Mumbai?", "EXPENSE", "6"),
    ("How do I report a phishing email?", "SECURITY", "4"),
    ("How many days can I work from outside India?", "REMOTE", "3"),
]


@pytest.mark.parametrize("question,doc,section", CASES)
def test_expected_section_is_retrieved(index, question, doc, section):
    hits = index.search(question, k=3)
    assert hits, "no hits"
    assert hits[0].chunk.doc_id == doc, f"top hit was {hits[0].chunk.citation}"
    assert hits[0].chunk.section.startswith(section), f"top hit was {hits[0].chunk.citation}"


def test_uncovered_question_is_not_answered_with_a_guess(index):
    from app.config import settings

    hits = index.search("What is the company's sabbatical policy?", k=3)
    composed = policy_answer("What is the company's sabbatical policy?", hits, settings.min_relevance)
    assert composed.citations == []
    assert "couldn't find" in composed.answer
