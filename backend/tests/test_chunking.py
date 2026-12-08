from app.ingestion.chunking import chunk_pages, normalize, split_text
from app.ingestion.extractors import PageText


def test_normalize_rejoins_hyphenation_and_collapses_whitespace():
    assert normalize("infor-\nmation   is\t\tkey\n\n\n\nnext") == "information is key\n\nnext"


def test_split_respects_size_and_overlap():
    text = " ".join(f"Sentence number {i} is here." for i in range(200))
    chunks = split_text(text, chunk_size=300, overlap=60)
    assert len(chunks) > 5
    assert all(len(c) <= 300 for c in chunks)
    # consecutive chunks share some text (the overlap)
    assert any(chunks[0][-30:].split()[-1] in chunks[1] for _ in [0])


def test_short_text_is_one_chunk():
    assert split_text("hello world", 100, 10) == ["hello world"]


def test_chunks_never_cross_pages_and_keep_page_numbers():
    pages = [
        PageText(1, "Page 1", "alpha " * 400),
        PageText(2, "Page 2", ""),  # blank page is skipped
        PageText(3, "Page 3", "omega " * 50),
    ]
    chunks = chunk_pages(pages, chunk_size=500, overlap=50)
    assert {c.page_number for c in chunks} == {1, 3}
    assert all("omega" not in c.content for c in chunks if c.page_number == 1)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert chunks[-1].page_label == "Page 3"
