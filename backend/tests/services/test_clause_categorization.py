import json

import pytest

from app.documents.enums import CategorizationStatus, ClauseCategory
from app.services import clause_categorization
from app.services.clause_categorization import (
    _CATEGORY_ALIAS,
    _DETERMINISTIC,
    _TEXT_EXCERPT_CHARS,
    categorize_clauses,
    deterministic_category,
    normalize_label,
)
from app.services.clause_extraction import ExtractedClause


def _model_returns(monkeypatch, answer):
    calls = []

    def fake_completion(prompt, system_prompt=None):
        calls.append({"prompt": prompt, "system_prompt": system_prompt})
        return answer

    monkeypatch.setattr(clause_categorization, "get_completion", fake_completion)
    return calls


def _model_returns_in_sequence(monkeypatch, *answers):
    """Return ``answers`` on successive calls; the last one repeats if exhausted.

    Each answer may be a string to return or an ``Exception`` instance to raise.
    """
    calls = []

    def fake_completion(prompt, system_prompt=None):
        calls.append({"prompt": prompt, "system_prompt": system_prompt})
        answer = answers[min(len(calls) - 1, len(answers) - 1)]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(clause_categorization, "get_completion", fake_completion)
    return calls


def _model_unavailable(monkeypatch):
    def boom(prompt, system_prompt=None):
        raise AssertionError("the model must not be called")

    monkeypatch.setattr(clause_categorization, "get_completion", boom)


def clause(raw_type, text="some clause text"):
    return ExtractedClause(raw_type=raw_type, text=text)


# --- normalization / deterministic table -------------------------------------


@pytest.mark.parametrize(
    "raw_type, expected",
    [
        ("Termination", "termination"),
        ("Termination Clause", "termination"),
        ("  GOVERNING LAW  ", "governing law"),
        ("Confidentiality provisions", "confidentiality"),
        ("Limitation of Liability", "limitation liability"),
    ],
)
def test_normalize_label_drops_noise_and_case(raw_type, expected):
    assert normalize_label(raw_type) == expected


@pytest.mark.parametrize(
    "raw_type, expected",
    [
        ("Termination", ClauseCategory.TERMINATION),
        ("Confidentiality Clause", ClauseCategory.CONFIDENTIALITY),
        ("Indemnity", ClauseCategory.INDEMNIFICATION),
        ("GOVERNING LAW", ClauseCategory.GOVERNING_LAW),
        ("Payment Terms", ClauseCategory.PAYMENT_TERMS),
        ("Data Protection", ClauseCategory.DATA_PROTECTION),
        ("Limitation of Liability", ClauseCategory.LIABILITY),
        ("Probation Period", ClauseCategory.EMPLOYMENT_TERMS),
        ("Working Hours", ClauseCategory.EMPLOYMENT_TERMS),
        ("Rest Days", ClauseCategory.EMPLOYMENT_TERMS),
        ("Wages", ClauseCategory.COMPENSATION),
        ("Provident Fund", ClauseCategory.COMPENSATION),
        ("Annual Leave", ClauseCategory.LEAVE),
        ("Maternity Leave", ClauseCategory.LEAVE),
        ("Holidays", ClauseCategory.LEAVE),
    ],
)
def test_deterministic_category_resolves_canonical_labels(raw_type, expected):
    assert deterministic_category(raw_type) is expected


def test_deterministic_category_returns_none_for_an_unusual_label():
    assert deterministic_category("Ending the Agreement") is None


def test_no_deterministic_key_is_dead():
    # every key must equal its own normalized form, otherwise normalize_label
    # can never produce it and the entry is unreachable
    assert all(normalize_label(key) == key for key in _DETERMINISTIC)


#  categorize_clauses


def test_empty_input_returns_empty_and_never_calls_the_model(monkeypatch):
    _model_unavailable(monkeypatch)

    result = categorize_clauses([])
    assert result.categories == []
    assert result.status is CategorizationStatus.SUCCESS


def test_deterministic_hits_skip_the_model(monkeypatch):
    _model_unavailable(monkeypatch)

    result = categorize_clauses([clause("Termination"), clause("Confidentiality")])

    assert result.categories == [
        ClauseCategory.TERMINATION,
        ClauseCategory.CONFIDENTIALITY,
    ]
    # no model call was needed, so the run succeeded
    assert result.status is CategorizationStatus.SUCCESS


def test_only_unresolved_clauses_are_sent_to_the_model(monkeypatch):
    # the model sees the one unresolved clause at contiguous position 0, not at
    # its real clause index 1 (Problem 4b)
    calls = _model_returns(
        monkeypatch, json.dumps({"assignments": [{"index": 0, "category": "Renewal"}]})
    )

    result = categorize_clauses(
        [clause("Termination"), clause("Evergreen Extension", text="auto-renews yearly")]
    )

    assert result.categories == [ClauseCategory.TERMINATION, ClauseCategory.RENEWAL]
    assert result.status is CategorizationStatus.SUCCESS
    # exactly one call, and it carried only the unresolved clause
    assert len(calls) == 1
    prompt = calls[0]["prompt"]
    assert "Evergreen Extension" in prompt
    assert "auto-renews yearly" in prompt
    assert "[0] heading:" in prompt
    assert "Termination" not in prompt


def test_model_categories_are_applied_in_input_order(monkeypatch):
    _model_returns(
        monkeypatch,
        json.dumps(
            {
                "assignments": [
                    {"index": 1, "category": "Governing Law"},
                    {"index": 0, "category": "Dispute Resolution"},
                ]
            }
        ),
    )

    result = categorize_clauses(
        [clause("Where disputes are heard"), clause("Which law applies")]
    )

    assert result.categories == [
        ClauseCategory.DISPUTE_RESOLUTION,
        ClauseCategory.GOVERNING_LAW,
    ]


def test_an_invalid_category_from_the_model_becomes_other(monkeypatch):
    _model_returns(
        monkeypatch,
        json.dumps(
            {
                "assignments": [
                    {"index": 0, "category": "Made Up Category"},
                    {"index": 1, "category": "Confidentiality"},
                ]
            }
        ),
    )

    result = categorize_clauses([clause("Odd one"), clause("Secrecy obligations")])

    assert result.categories == [ClauseCategory.OTHER, ClauseCategory.CONFIDENTIALITY]
    # the response was valid, one label just wasn't on the list -> still SUCCESS
    assert result.status is CategorizationStatus.SUCCESS


# --- Problem 5: conservative alias normalization of the model's category ------


@pytest.mark.parametrize(
    "returned, expected",
    [
        ("Choice of Law", ClauseCategory.GOVERNING_LAW),
        ("Law and Jurisdiction", ClauseCategory.GOVERNING_LAW),
        ("Governing Law and Jurisdiction", ClauseCategory.GOVERNING_LAW),
        ("Confidential Information", ClauseCategory.CONFIDENTIALITY),
        # already-exact values are untouched
        ("Governing Law", ClauseCategory.GOVERNING_LAW),
        ("Termination", ClauseCategory.TERMINATION),
    ],
)
def test_an_equivalent_category_label_is_normalized_not_dropped(
    monkeypatch, returned, expected
):
    _model_returns(
        monkeypatch,
        json.dumps({"assignments": [{"index": 0, "category": returned}]}),
    )

    result = categorize_clauses([clause("Which law applies")])

    assert result.categories == [expected]
    assert result.status is CategorizationStatus.SUCCESS


def test_a_label_that_is_not_an_exact_value_or_a_known_alias_still_becomes_other(
    monkeypatch,
):
    # "Applicable Law" is a plausible synonym but is deliberately NOT an alias --
    # normalization never guesses, it only rewrites known-equivalent wording
    _model_returns(
        monkeypatch,
        json.dumps({"assignments": [{"index": 0, "category": "Applicable Law"}]}),
    )

    result = categorize_clauses([clause("Which law applies")])

    assert result.categories == [ClauseCategory.OTHER]
    assert result.status is CategorizationStatus.SUCCESS


def test_every_alias_key_is_reachable_through_normalize_label():
    # a key that isn't its own normalized form can never be matched
    assert all(normalize_label(key) == key for key in _CATEGORY_ALIAS)


def test_no_alias_maps_a_label_onto_a_different_existing_category():
    # every alias target is a real ClauseCategory, and no alias key is itself
    # already an exact category value (that would be a redundant entry)
    exact_values = {normalize_label(c.value) for c in ClauseCategory}
    for key, target in _CATEGORY_ALIAS.items():
        assert isinstance(target, ClauseCategory)
        assert key not in exact_values


def test_a_clause_the_model_omitted_is_a_coverage_failure(monkeypatch):
    # index 1 never comes back, on the first response or the retry
    _model_returns(
        monkeypatch, json.dumps({"assignments": [{"index": 0, "category": "Warranty"}]})
    )

    result = categorize_clauses([clause("Quality promise"), clause("Mystery clause")])

    # a batch that never covered every clause is not trusted -- all fall back
    assert result.categories == [ClauseCategory.OTHER, ClauseCategory.OTHER]
    assert result.status is CategorizationStatus.FAILED


def test_a_model_error_resolves_every_unresolved_clause_to_other(monkeypatch):
    def boom(prompt, system_prompt=None):
        raise RuntimeError("OpenAI request failed")

    monkeypatch.setattr(clause_categorization, "get_completion", boom)

    result = categorize_clauses([clause("Termination"), clause("Strange clause")])

    # the deterministic hit still stands; only the unresolved one falls back
    assert result.categories == [ClauseCategory.TERMINATION, ClauseCategory.OTHER]
    # a model error is a real failure, not a genuine "Other"
    assert result.status is CategorizationStatus.FAILED


def test_a_non_json_answer_resolves_to_other(monkeypatch):
    _model_returns(monkeypatch, "Sorry, I cannot help with that.")

    result = categorize_clauses([clause("Strange clause")])
    assert result.categories == [ClauseCategory.OTHER]
    assert result.status is CategorizationStatus.FAILED


def test_an_answer_without_an_assignments_list_resolves_to_other(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"result": "Termination"}))

    result = categorize_clauses([clause("Strange clause")])
    assert result.categories == [ClauseCategory.OTHER]
    assert result.status is CategorizationStatus.FAILED


# --- Problem 3: an unusable batch response is retried once -------------------


def test_an_unusable_response_is_retried_and_the_retry_can_succeed(monkeypatch):
    calls = _model_returns_in_sequence(
        monkeypatch,
        "not json at all",
        json.dumps({"assignments": [{"index": 0, "category": "Confidentiality"}]}),
    )

    result = categorize_clauses([clause("Secrecy obligations")])

    assert result.categories == [ClauseCategory.CONFIDENTIALITY]
    assert result.status is CategorizationStatus.SUCCESS
    assert len(calls) == 2


def test_the_retry_prompt_carries_a_strict_instruction(monkeypatch):
    calls = _model_returns_in_sequence(
        monkeypatch,
        "[]",  # top-level array -> no assignments list -> unusable
        json.dumps({"assignments": [{"index": 0, "category": "Warranty"}]}),
    )

    categorize_clauses([clause("Quality promise")])

    assert len(calls) == 2
    # the retry re-sends the original prompt plus a stricter instruction
    assert calls[1]["prompt"].startswith(calls[0]["prompt"])
    assert "EXACTLY one JSON object" in calls[1]["prompt"]
    assert "EXACTLY one JSON object" not in calls[0]["prompt"]


def test_a_model_error_is_retried_once_before_the_batch_fails(monkeypatch):
    calls = _model_returns_in_sequence(
        monkeypatch,
        RuntimeError("OpenAI request failed"),
        RuntimeError("OpenAI request failed again"),
    )

    result = categorize_clauses([clause("Strange clause")])

    assert result.categories == [ClauseCategory.OTHER]
    assert result.status is CategorizationStatus.FAILED
    assert len(calls) == 2


def test_the_retry_path_is_logged(monkeypatch, caplog):
    _model_returns_in_sequence(monkeypatch, "nope", "still nope")

    with caplog.at_level("WARNING"):
        categorize_clauses([clause("Strange clause")])

    messages = [record.message for record in caplog.records]
    assert any("retrying batch" in message for message in messages)
    assert any("marking batch FAILED" in message for message in messages)


# --- Problem 4: the batch must cover every sent index exactly once -----------


def test_a_missing_index_is_retried_then_fails_the_batch(monkeypatch):
    calls = _model_returns(
        monkeypatch, json.dumps({"assignments": [{"index": 0, "category": "Warranty"}]})
    )

    result = categorize_clauses([clause("Quality promise"), clause("Mystery clause")])

    assert result.categories == [ClauseCategory.OTHER, ClauseCategory.OTHER]
    assert result.status is CategorizationStatus.FAILED
    assert len(calls) == 2  # one retry, sharing Problem 3's budget


def test_a_duplicate_index_is_rejected(monkeypatch):
    calls = _model_returns(
        monkeypatch,
        json.dumps(
            {
                "assignments": [
                    {"index": 0, "category": "Warranty"},
                    {"index": 0, "category": "Liability"},
                ]
            }
        ),
    )

    result = categorize_clauses([clause("A"), clause("B")])

    # a duplicate must not silently "last wins"
    assert result.status is CategorizationStatus.FAILED
    assert len(calls) == 2


def test_an_unexpected_index_is_rejected(monkeypatch):
    _model_returns(
        monkeypatch,
        json.dumps(
            {
                "assignments": [
                    {"index": 0, "category": "Warranty"},
                    {"index": 9, "category": "Liability"},
                ]
            }
        ),
    )

    result = categorize_clauses([clause("A"), clause("B")])

    assert result.status is CategorizationStatus.FAILED


def test_a_coverage_gap_on_the_first_response_can_be_fixed_by_the_retry(monkeypatch):
    calls = _model_returns_in_sequence(
        monkeypatch,
        json.dumps({"assignments": [{"index": 0, "category": "Warranty"}]}),
        json.dumps(
            {
                "assignments": [
                    {"index": 0, "category": "Warranty"},
                    {"index": 1, "category": "Confidentiality"},
                ]
            }
        ),
    )

    result = categorize_clauses([clause("Quality promise"), clause("Secrecy")])

    assert result.categories == [
        ClauseCategory.WARRANTY,
        ClauseCategory.CONFIDENTIALITY,
    ]
    assert result.status is CategorizationStatus.SUCCESS
    assert len(calls) == 2


def test_coverage_failures_name_the_offending_indices_in_the_log(monkeypatch, caplog):
    _model_returns(
        monkeypatch,
        json.dumps(
            {
                "assignments": [
                    {"index": 0, "category": "Warranty"},
                    {"index": 0, "category": "Liability"},
                ]
            }
        ),
    )

    with caplog.at_level("WARNING"):
        categorize_clauses([clause("A"), clause("B"), clause("C")])

    log = " ".join(record.message for record in caplog.records)
    assert "missing indices [1, 2]" in log
    assert "duplicate indices [0]" in log


def test_only_the_clauses_actually_sent_to_the_model_must_be_covered(monkeypatch):
    # clause 0 resolves deterministically; the one unresolved clause is sent at
    # position 0 and must be the only position the model covers
    calls = _model_returns(
        monkeypatch, json.dumps({"assignments": [{"index": 0, "category": "Renewal"}]})
    )

    result = categorize_clauses(
        [clause("Termination"), clause("Evergreen Extension", text="auto-renews")]
    )

    assert result.categories == [ClauseCategory.TERMINATION, ClauseCategory.RENEWAL]
    assert result.status is CategorizationStatus.SUCCESS
    assert len(calls) == 1


def test_a_deterministic_hit_between_unresolved_clauses_does_not_fail_the_batch(
    monkeypatch,
):
    # Problem 4b: clause 1 ("Termination") resolves deterministically, so the
    # model is sent clauses 0 and 2 as contiguous positions 0 and 1. It must not
    # see a gap it pattern-completes, and its answer maps back to 0 and 2.
    calls = _model_returns(
        monkeypatch,
        json.dumps(
            {
                "assignments": [
                    {"index": 0, "category": "Confidentiality"},
                    {"index": 1, "category": "Warranty"},
                ]
            }
        ),
    )

    result = categorize_clauses(
        [
            clause("Secrecy obligations"),
            clause("Termination"),
            clause("Quality promise"),
        ]
    )

    assert result.categories == [
        ClauseCategory.CONFIDENTIALITY,
        ClauseCategory.TERMINATION,
        ClauseCategory.WARRANTY,
    ]
    assert result.status is CategorizationStatus.SUCCESS
    assert len(calls) == 1  # no retry -- coverage was satisfied
    prompt = calls[0]["prompt"]
    assert "[0] heading: Secrecy obligations" in prompt
    assert "[1] heading: Quality promise" in prompt
    assert "Termination" not in prompt


def test_a_numbered_heading_does_not_leak_its_number_into_the_prompt(monkeypatch):
    # Problem 4b v2: source-faithful headings start with the clause number
    # ("6 General"); left in, the model confuses it with the position index and
    # returns an assignment for that number. Strip it for the prompt only.
    calls = _model_returns(
        monkeypatch, json.dumps({"assignments": [{"index": 0, "category": "Other"}]})
    )

    result = categorize_clauses([clause("6 General", text="miscellaneous terms")])

    assert result.categories == [ClauseCategory.OTHER]
    assert result.status is CategorizationStatus.SUCCESS
    prompt = calls[0]["prompt"]
    assert "[0] heading: General" in prompt
    assert "6 General" not in prompt
    assert "[0] to [0]" in prompt
    assert "Ignore any numbers inside the headings" in prompt


@pytest.mark.parametrize(
    "raw_type, expected",
    [
        ("6 General", "General"),
        ("8.29 Confidentiality", "Confidentiality"),
        ("1. Creation and Use of Digital Materials.", "Creation and Use of Digital Materials."),
        ("(3) Permitted Disclosures", "Permitted Disclosures"),
        ("Recitals", "Recitals"),  # no leading number -> untouched
        ("Governing Law", "Governing Law"),
    ],
)
def test_heading_for_prompt_strips_only_a_leading_clause_number(raw_type, expected):
    from app.services.clause_categorization import _heading_for_prompt

    assert _heading_for_prompt(raw_type) == expected


def test_a_fenced_json_answer_is_still_read(monkeypatch):
    _model_returns(
        monkeypatch,
        '```json\n{"assignments": [{"index": 0, "category": "Insurance"}]}\n```',
    )

    result = categorize_clauses([clause("Cover to be maintained")])
    assert result.categories == [ClauseCategory.INSURANCE]
    assert result.status is CategorizationStatus.SUCCESS


def test_the_result_always_matches_the_input_length(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"assignments": []}))

    clauses = [clause("A"), clause("B"), clause("C")]

    assert len(categorize_clauses(clauses).categories) == 3


def test_the_clause_text_is_truncated_at_the_excerpt_length(monkeypatch):
    calls = _model_returns(monkeypatch, json.dumps({"assignments": []}))
    long_text = "x" * 5000

    categorize_clauses([clause("Long clause", text=long_text)])

    prompt = calls[0]["prompt"]
    # the excerpt is capped, but the whole 5000-char clause is not sent
    assert "x" * _TEXT_EXCERPT_CHARS in prompt
    assert "x" * (_TEXT_EXCERPT_CHARS + 1) not in prompt


def test_clause_content_past_the_first_600_chars_reaches_the_model(monkeypatch):
    # a merged "General" clause: its opening is IP-flavoured, its tail is not.
    # the old 600-char excerpt hid the tail; the longer excerpt keeps it.
    calls = _model_returns(monkeypatch, json.dumps({"assignments": []}))
    head = "intellectual property rights vest in the discloser. " * 12  # > 600 chars
    tail = "COUNTERPARTS AND EACH PARTY BEARS ITS OWN COSTS"

    categorize_clauses([clause("General", text=head + tail)])

    assert tail in calls[0]["prompt"]


def test_the_model_is_told_the_canonical_list(monkeypatch):
    calls = _model_returns(monkeypatch, json.dumps({"assignments": []}))

    categorize_clauses([clause("Strange clause")])

    system_prompt = calls[0]["system_prompt"]
    assert "Termination" in system_prompt
    assert "Other" in system_prompt
    # the taxonomy additions are offered to the model
    assert "Employment Terms" in system_prompt
    assert "Compensation" in system_prompt
    assert "Leave" in system_prompt


def test_the_model_gets_the_tie_break_guidance(monkeypatch):
    calls = _model_returns(monkeypatch, json.dumps({"assignments": []}))

    categorize_clauses([clause("Strange clause")])

    system_prompt = calls[0]["system_prompt"].lower()
    # guidance for the classifications that were previously getting confused
    assert "branding" in system_prompt          # marks/branding -> Intellectual Property
    assert "capping" in system_prompt            # damage caps -> Liability
    assert "relationship of" in system_prompt    # relationship of the parties -> Other
    assert "prefer other over a weak" in system_prompt
