"""Choosing the words a full-text search runs on."""

from app.data_access.chunks import MAX_TERMS, _search_terms


def test_only_letters_and_digits_survive():
    # the terms are written into the query itself, so nothing else may get through
    assert _search_terms("What's the notice period; DROP TABLE--") == [
        "notice",
        "period",
        "table",
        "drop",
    ]


def test_no_more_terms_than_the_search_allows():
    question = "termination indemnification confidentiality governing jurisdiction assignment"

    assert len(_search_terms(question)) == MAX_TERMS


def test_the_words_that_single_a_passage_out_come_first():
    assert _search_terms("what is the indemnification cap")[0] == "indemnification"


def test_words_every_contract_question_has_are_dropped():
    assert _search_terms("what does this agreement say") == ["say"]


def test_a_question_of_nothing_but_filler_has_no_terms():
    assert _search_terms("what is this about?") == []


def test_a_repeated_word_is_only_searched_once():
    assert _search_terms("notice notice notice period") == ["notice", "period"]
