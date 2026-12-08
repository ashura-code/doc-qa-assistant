import uuid

from app.rag.citations import cited_numbers, format_sources, resolve_citations
from app.rag.retrieval import Passage, reciprocal_rank_fusion


def _p(i: int) -> Passage:
    return Passage(
        chunk_id=i,
        document_id=uuid.uuid4(),
        filename=f"doc{i}.pdf",
        page_number=i,
        page_label=f"Page {i}",
        content=f"content of passage {i}",
        score=0.5,
    )


def test_cited_numbers_handles_lists_ranges_and_duplicates():
    assert cited_numbers("A [3]. B [1, 2]. C [3][4-5].") == [3, 1, 2, 4, 5]


def test_resolve_renumbers_in_order_of_appearance_and_drops_uncited():
    passages = [_p(i) for i in range(1, 6)]
    answer, cites = resolve_citations("Revenue grew [4]. Staff rose [2][4].", passages)
    assert answer == "Revenue grew [1]. Staff rose [1][2]."
    assert [c["index"] for c in cites] == [1, 2]
    assert cites[0]["filename"] == "doc4.pdf" and cites[0]["page_number"] == 4
    assert cites[1]["filename"] == "doc2.pdf"


def test_resolve_removes_invalid_markers():
    answer, cites = resolve_citations("Claim [9]. Real [1].", [_p(1)])
    assert answer == "Claim. Real [1]."
    assert len(cites) == 1


def test_format_sources_numbers_from_one():
    out = format_sources([_p(1), _p(2)])
    assert '<source id="1" document="doc1.pdf" location="Page 1">' in out
    assert '<source id="2"' in out


def test_rrf_rewards_items_ranked_by_both_lists():
    fused = reciprocal_rank_fusion([[1, 2, 3], [3, 4, 1]], k=60)
    order = [cid for cid, _ in fused]
    assert order[:2] == [1, 3]  # appear in both lists
    assert set(order) == {1, 2, 3, 4}
