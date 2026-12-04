from app.chunking import CHUNK_SIZE, chunk_pages, split_text


def test_empty_text_gives_no_chunks():
    assert split_text("") == []
    assert split_text("   \n  ") == []


def test_short_text_is_one_chunk():
    assert split_text("Total assets grew.") == ["Total assets grew."]


def test_long_text_is_split_with_overlap():
    text = "word " * 1000
    pieces = split_text(text)
    assert len(pieces) > 1
    assert all(len(p) <= CHUNK_SIZE for p in pieces)
    # the start of each chunk repeats the end of the previous one
    assert pieces[1][:50] in pieces[0]


def test_chunks_keep_page_numbers_and_running_index():
    chunks = chunk_pages(["alpha beta", "", "gamma delta"])
    assert [c["page_number"] for c in chunks] == [1, 3]
    assert [c["chunk_index"] for c in chunks] == [0, 1]
