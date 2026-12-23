import pytest

from voicee.text import StreamChunker, apply_dictionary, chunk_text, normalize, split_sentences


def texts(chunks):
    return [c.text for c in chunks]


@pytest.mark.parametrize(
    "text",
    [
        "Dr. Smith paid 3.50 dollars at example.com today.",
        "She arrived at 5 p.m. with Mr. Jones.",
        "Use tools, e.g. a hammer, for this.",
        "Version 2.0.1 is out.",
    ],
)
def test_does_not_split_inside_a_sentence(text):
    assert split_sentences(text + " ")[0] == [text]


def test_splits_sentences():
    found, rest = split_sentences('He said "Stop!" Then he left. Why? Because')
    assert found == ['He said "Stop!"', "Then he left.", "Why?"]
    assert rest.strip() == "Because"


def test_splits_languages_without_spaces():
    assert split_sentences("你好。这是测试！好吗？")[0] == ["你好。", "这是测试！", "好吗？"]


def test_groups_sentences_and_sets_pauses():
    chunks = chunk_text("One is here. Two is here.\n\nNew paragraph.", 200, 300, 0.8)
    assert texts(chunks) == ["One is here. Two is here.", "New paragraph."]
    assert [c.pause for c in chunks] == [0.8, 0.0]


def test_no_text_is_lost_and_limits_hold():
    words = " ".join(f"word{i}" for i in range(900))
    chunks = chunk_text(words, 200, 320, 0.5)
    assert " ".join(texts(chunks)) == words
    assert max(map(len, texts(chunks))) <= 320


def test_very_long_word_is_split():
    chunks = chunk_text("x" * 1000, 200, 320, 0.5)
    assert "".join(texts(chunks)) == "x" * 1000


def test_skips_parts_with_nothing_to_say():
    assert texts(chunk_text("***\n\nHello.\n\n---\n\n", 200, 300, 0.5)) == ["Hello."]


def test_normalize_removes_markdown():
    assert normalize("## Title\r\nSee **[the docs](https://a.b/c)** \u201cnow\u201d") == (
        'Title\nSee the docs "now"'
    )


def test_dictionary():
    words = {"SQL": "sequel", "Voicee": "/vˈYsi/"}
    assert apply_dictionary("sql and MySQL by Voicee", words, True) == (
        "sequel and MySQL by [Voicee](/vˈYsi/)"
    )
    assert apply_dictionary("Voicee", words, False) == "Voicee"


def test_stream_chunker_matches_words_sent_one_letter_at_a_time():
    chunker = StreamChunker(320)
    text = "Hello there, how can I help you today? It costs 3.50 at Dr. Lee. Bye"
    out = [c.text for letter in text for c in chunker.feed(letter)]
    out += texts(chunker.flush())
    assert out == [
        "Hello there, how can I help you today?", "It costs 3.50 at Dr. Lee.", "Bye",
    ]  # fmt: skip


def test_stream_chunker_starts_early_at_a_comma():
    chunker = StreamChunker(320)
    out = chunker.feed("Thanks for calling the support line, my name is")
    assert texts(out) == ["Thanks for calling the support line,"]
    assert chunker.feed(" Heart, and I am here to help you with it, so") == []


def test_stream_chunker_does_not_wait_forever():
    chunker = StreamChunker(320)
    out = chunker.feed("word " * 100)
    assert out and len(out[0].text) <= 90
    assert " ".join(texts(out) + texts(chunker.flush())) == ("word " * 100).strip()
