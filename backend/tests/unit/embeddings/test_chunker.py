import pytest

from incident_assistant.embeddings.chunker import Chunker

pytestmark = pytest.mark.req("FR-028", "RA-03")

MAX_CHARS = 100
OVERLAP = 20


@pytest.fixture
def chunker() -> Chunker:
    return Chunker(max_chars=MAX_CHARS, overlap_chars=OVERLAP)


def test_version_is_v1() -> None:
    assert Chunker().version == "v1"


def test_defaults_follow_the_approved_sizes() -> None:
    chunks = Chunker().split("palabra " * 600)

    assert len(chunks) > 1
    assert all(len(chunk) <= 2000 for chunk in chunks)


@pytest.mark.parametrize("length", [1, 50, MAX_CHARS])
def test_text_up_to_the_limit_is_a_single_unit(chunker: Chunker, length: int) -> None:
    text = "a" * length

    assert chunker.split(text) == [text]


@pytest.mark.parametrize("text", ["", "   ", "\n\n \t"])
def test_blank_text_produces_no_fragments(chunker: Chunker, text: str) -> None:
    assert chunker.split(text) == []


def test_prefers_paragraph_breaks(chunker: Chunker) -> None:
    text = "A" * 40 + "\n\n" + "B" * 40 + "\n\n" + "C" * 40

    chunks = chunker.split(text)

    assert chunks[0] == "A" * 40 + "\n\n" + "B" * 40
    assert chunks[1].endswith("\n\n" + "C" * 40)


def test_prefers_line_breaks_over_sentences_and_spaces(chunker: Chunker) -> None:
    text = "a" * 30 + " " + "b" * 30 + "\n" + "c" * 20 + ". " + "d" * 30 + " " + "e" * 30

    assert chunker.split(text)[0] == "a" * 30 + " " + "b" * 30


def test_prefers_sentence_ends_over_spaces(chunker: Chunker) -> None:
    text = "a" * 60 + ". " + "b" * 20 + " " + "c" * 40

    assert chunker.split(text)[0] == "a" * 60 + "."


def test_cuts_at_the_last_space_when_there_is_no_other_boundary(chunker: Chunker) -> None:
    words = [f"palabra{n:03d}" for n in range(40)]

    chunks = chunker.split(" ".join(words))

    assert chunks[0] == " ".join(words[:9])


def test_hard_cuts_overlap_exactly(chunker: Chunker) -> None:
    text = "".join(chr(ord("a") + index % 26) for index in range(250))

    chunks = chunker.split(text)

    assert [len(chunk) for chunk in chunks] == [100, 100, 90]
    assert chunks[0][-OVERLAP:] == chunks[1][:OVERLAP]
    assert chunks[1][-OVERLAP:] == chunks[2][:OVERLAP]


def test_every_fragment_respects_the_limit_and_is_not_empty(chunker: Chunker) -> None:
    text = "Linea de ejemplo con varias palabras.\n\n" * 30 + "\n" * 5 + "z" * 300

    chunks = chunker.split(text)

    assert chunks
    assert all(chunk.strip() and len(chunk) <= MAX_CHARS for chunk in chunks)


def test_no_content_is_lost(chunker: Chunker) -> None:
    words = [f"w{n:04d}" for n in range(200)]

    chunks = chunker.split(" ".join(words))

    assert set(words) <= {word for chunk in chunks for word in chunk.split()}


def test_splitting_is_deterministic(chunker: Chunker) -> None:
    text = "Texto largo con frases. Y mas frases.\n" * 40

    assert chunker.split(text) == chunker.split(text)


def test_overlap_must_be_smaller_than_the_limit() -> None:
    with pytest.raises(ValueError, match="solapamiento"):
        Chunker(max_chars=100, overlap_chars=100)
