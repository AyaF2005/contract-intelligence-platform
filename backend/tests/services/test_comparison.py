import pytest

from app.documents.enums import ClauseCategory
from app.documents.shapes import ClauseDocument
from app.services import comparison
from app.services.comparison import ClauseChange, ClausePair, match_key, pair_clauses

ORG = "00000000-0000-0000-0000-000000000001"


def clause(raw_type, text="some clause text", version_id="version-1", order=0, category=None):
    return ClauseDocument(
        id=f"{version_id}-clause-{order}",
        organization_id=ORG,
        version_id=version_id,
        run_id=f"{version_id}-run",
        clause_order=order,
        raw_type=raw_type,
        category=category,
        text=text,
    )


def side(version_id, *raw_types):
    return [clause(raw_type, version_id=version_id, order=order)
            for order, raw_type in enumerate(raw_types)]


def labels(pairs):
    return [(pair.left.raw_type if pair.left else None,
             pair.right.raw_type if pair.right else None) for pair in pairs]


def test_the_same_clause_on_both_sides_is_one_pair():
    pairs = pair_clauses(side("v1", "Termination"), side("v2", "Termination"))

    assert len(pairs) == 1
    assert pairs[0].left.version_id == "v1"
    assert pairs[0].right.version_id == "v2"


def test_a_clause_only_the_first_contract_has_stands_alone():
    pairs = pair_clauses(side("v1", "Indemnification"), side("v2"))

    assert labels(pairs) == [("Indemnification", None)]


def test_a_clause_only_the_second_contract_has_stands_alone():
    pairs = pair_clauses(side("v1"), side("v2", "Indemnification"))

    assert labels(pairs) == [(None, "Indemnification")]


def test_two_contracts_with_nothing_extracted_compare_to_nothing():
    assert pair_clauses([], []) == []


def test_the_first_contract_sets_the_order():
    pairs = pair_clauses(side("v1", "Termination", "Confidentiality"), side("v2", "Confidentiality"))

    assert [pair.label for pair in pairs] == ["Termination", "Confidentiality"]


def test_what_only_the_second_contract_has_comes_after():
    pairs = pair_clauses(side("v1", "Termination"), side("v2", "Governing Law"))

    assert labels(pairs) == [("Termination", None), (None, "Governing Law")]


def test_the_models_wording_does_not_stop_a_match():
    # the label is whatever the model called it, never a validated category
    pairs = pair_clauses(side("v1", "Termination"), side("v2", "Termination Clause"))

    assert len(pairs) == 1
    assert pairs[0].right is not None


def test_the_order_of_the_words_does_not_stop_a_match():
    pairs = pair_clauses(side("v1", "Term and Termination"), side("v2", "Termination and Term"))

    assert len(pairs) == 1
    assert pairs[0].right is not None


def test_case_and_punctuation_do_not_stop_a_match():
    pairs = pair_clauses(side("v1", "GOVERNING LAW."), side("v2", "Governing law"))

    assert len(pairs) == 1
    assert pairs[0].right is not None


def test_different_clauses_are_not_forced_together():
    pairs = pair_clauses(side("v1", "Termination"), side("v2", "Confidentiality"))

    assert labels(pairs) == [("Termination", None), (None, "Confidentiality")]


def test_a_clause_type_appearing_twice_is_matched_once_each():
    pairs = pair_clauses(side("v1", "Payment", "Payment"), side("v2", "Payment"))

    # the second payment clause has nothing left to pair with
    assert [pair.right is not None for pair in pairs] == [True, False]


def test_a_spare_clause_on_the_second_side_is_still_reported():
    pairs = pair_clauses(side("v1", "Payment"), side("v2", "Payment", "Payment"))

    assert len(pairs) == 2
    assert labels(pairs)[1] == (None, "Payment")


def test_both_texts_are_kept_so_they_can_be_read_side_by_side():
    left = [clause("Termination", text="Thirty days notice.", version_id="v1")]
    right = [clause("Termination", text="Seven days notice.", version_id="v2")]

    pair = pair_clauses(left, right)[0]

    assert pair.left.text == "Thirty days notice."
    assert pair.right.text == "Seven days notice."


def test_a_label_that_is_all_filler_still_matches_itself():
    pairs = pair_clauses(side("v1", "Clause"), side("v2", "Clause"))

    assert len(pairs) == 1
    assert pairs[0].right is not None


@pytest.mark.parametrize(
    "first, second",
    [
        ("Confidentiality", "CONFIDENTIALITY"),
        ("Limitation of Liability", "Liability Limitation"),
        ("Governing Law Clause", "Governing Law"),
    ],
)
def test_labels_that_mean_the_same_thing_share_a_key(first, second):
    assert match_key(first) == match_key(second)


def test_labels_that_mean_different_things_do_not():
    assert match_key("Termination") != match_key("Confidentiality")


# --- category is the primary alignment key (US 200 / Task 1747) --------------


def test_same_category_different_labels_align():
    # raw labels that match_key would keep apart -- category pulls them together
    pairs = pair_clauses(
        [clause("Early Termination", version_id="v1", category=ClauseCategory.TERMINATION)],
        [clause("Contract Termination", version_id="v2", category=ClauseCategory.TERMINATION)],
    )

    assert len(pairs) == 1
    assert pairs[0].left is not None and pairs[0].right is not None


def test_different_categories_do_not_align_even_with_similar_labels():
    pairs = pair_clauses(
        [clause("Termination of Data Processing", version_id="v1", category=ClauseCategory.DATA_PROTECTION)],
        [clause("Termination", version_id="v2", category=ClauseCategory.TERMINATION)],
    )

    assert [(p.left is not None, p.right is not None) for p in pairs] == [(True, False), (False, True)]


def test_two_clauses_in_one_category_match_by_raw_label_not_position():
    pay = ClauseCategory.PAYMENT_TERMS
    left = [
        clause("Payment Schedule", text="invoices are due in 30 days", version_id="v1", order=0, category=pay),
        clause("Late Payment Interest", text="overdue sums carry 8% interest", version_id="v1", order=1, category=pay),
    ]
    # same two, opposite order
    right = [
        clause("Late Payment Interest", text="overdue sums carry 5% interest", version_id="v2", order=0, category=pay),
        clause("Payment Schedule", text="invoices are due in 45 days", version_id="v2", order=1, category=pay),
    ]

    pairs = pair_clauses(left, right)

    by_left = {p.left.raw_type: p.right.raw_type for p in pairs}
    assert by_left == {
        "Payment Schedule": "Payment Schedule",
        "Late Payment Interest": "Late Payment Interest",
    }


def test_two_clauses_in_one_category_fall_back_to_wording_when_labels_match():
    pay = ClauseCategory.PAYMENT_TERMS
    # identical raw labels, so pick_opposite cannot lean on the label and must
    # use wording similarity to decide which clause sits opposite which
    left = [
        clause("Payment", text="the widget must be painted red", version_id="v1", order=0, category=pay),
        clause("Payment", text="either party may walk away on notice", version_id="v1", order=1, category=pay),
    ]
    right = [
        clause("Payment", text="either party may walk away with notice", version_id="v2", order=0, category=pay),
        clause("Payment", text="the widget must be painted blue", version_id="v2", order=1, category=pay),
    ]

    pairs = pair_clauses(left, right)

    matched = {p.left.text: p.right.text for p in pairs}
    assert matched == {
        "the widget must be painted red": "the widget must be painted blue",
        "either party may walk away on notice": "either party may walk away with notice",
    }


def test_other_clauses_do_not_all_collapse_together():
    pairs = pair_clauses(
        [
            clause("Weird A", text="aaa", version_id="v1", order=0, category=ClauseCategory.OTHER),
            clause("Weird B", text="bbb", version_id="v1", order=1, category=ClauseCategory.OTHER),
        ],
        [clause("Weird A", text="aaa", version_id="v2", order=0, category=ClauseCategory.OTHER)],
    )

    # "Weird A" pairs with "Weird A"; "Weird B" is not aligned just for being OTHER
    outcomes = {p.left.raw_type: (p.right.raw_type if p.right else None) for p in pairs}
    assert outcomes == {"Weird A": "Weird A", "Weird B": None}


def test_a_missing_category_still_matches_on_raw_type():
    pairs = pair_clauses(
        [clause("Termination", version_id="v1")],
        [clause("Termination Clause", version_id="v2")],
    )

    assert len(pairs) == 1
    assert pairs[0].right is not None


# --- weak-match protection within a category --------------------------------


def test_same_category_weak_match_with_different_labels_is_not_paired():
    pay = ClauseCategory.PAYMENT_TERMS
    left = [
        clause(
            "Payment Schedule",
            text="invoices are due within thirty days of receipt",
            version_id="v1",
            category=pay,
        )
    ]
    right = [
        clause(
            "Late Payment Interest",
            text="overdue amounts accrue interest at eight percent per annum",
            version_id="v2",
            category=pay,
        )
    ]

    pairs = pair_clauses(left, right)

    # they share only a category -- each stands alone rather than being
    # reported as one clause that "changed"
    assert labels(pairs) == [("Payment Schedule", None), (None, "Late Payment Interest")]
    assert comparison.compare_pair(pairs[0]).change is ClauseChange.REMOVED
    assert comparison.compare_pair(pairs[1]).change is ClauseChange.ADDED


def test_same_category_matching_raw_labels_pair_even_when_reworded():
    pay = ClauseCategory.PAYMENT_TERMS
    left = [
        clause(
            "Payment Terms",
            text="the buyer pays within thirty days",
            version_id="v1",
            category=pay,
        )
    ]
    right = [
        clause(
            "Payment Terms",
            text="settlement falls due on completion of the works",
            version_id="v2",
            category=pay,
        )
    ]

    pairs = pair_clauses(left, right)

    # matching normalised raw label -> paired regardless of wording distance
    assert len(pairs) == 1
    assert pairs[0].left is not None and pairs[0].right is not None


def test_same_category_meaningful_text_match_still_pairs_across_labels():
    pay = ClauseCategory.PAYMENT_TERMS
    left = [
        clause(
            "Fees",
            text="the supplier shall invoice monthly and the client shall pay within thirty days",
            version_id="v1",
            category=pay,
        )
    ]
    right = [
        clause(
            "Charges",
            text="the supplier shall invoice monthly and the client shall pay within sixty days",
            version_id="v2",
            category=pay,
        )
    ]

    pairs = pair_clauses(left, right)

    # different raw labels, but the wording clearly corresponds -> paired
    assert len(pairs) == 1
    assert pairs[0].left is not None and pairs[0].right is not None
    assert comparison.compare_pair(pairs[0]).change is ClauseChange.CHANGED


def test_align_groups_by_category_across_contracts():
    rows = comparison.align_clauses(
        [
            [clause("Early Termination", version_id="v1", category=ClauseCategory.TERMINATION)],
            [clause("Contract Termination", version_id="v2", category=ClauseCategory.TERMINATION)],
        ]
    )

    assert len(rows) == 1
    assert rows[0].present_in == 2


def test_align_keeps_other_clauses_in_separate_rows():
    rows = comparison.align_clauses(
        [
            [
                clause("Weird A", version_id="v1", order=0, category=ClauseCategory.OTHER),
                clause("Weird B", version_id="v1", order=1, category=ClauseCategory.OTHER),
            ],
        ]
    )

    assert {row.label for row in rows} == {"Weird A", "Weird B"}


def a_version(version_id, run_id="run-1"):
    return {"id": version_id, "currentClauseRunId": run_id}


def stub_runs(monkeypatch, clauses_by_version):
    def fake_read(organization_id, version_id, run_id):
        return [clause.to_item() for clause in clauses_by_version.get(version_id, [])]

    monkeypatch.setattr(comparison, "get_clauses_for_run", fake_read)


def test_both_versions_are_read_from_the_callers_organization(monkeypatch):
    asked = []

    def fake_read(organization_id, version_id, run_id):
        asked.append((organization_id, version_id, run_id))
        return [clause.to_item() for clause in side(version_id, "Termination")]

    monkeypatch.setattr(comparison, "get_clauses_for_run", fake_read)

    pairs = comparison.compare_versions(ORG, a_version("v1", "run-a"), a_version("v2", "run-b"))

    assert asked == [(ORG, "v1", "run-a"), (ORG, "v2", "run-b")]
    assert len(pairs) == 1


def test_only_the_committed_run_is_compared(monkeypatch):
    # a re-run halfway through writing must never be read as this version's clauses
    runs = []

    def fake_read(organization_id, version_id, run_id):
        runs.append(run_id)
        return [clause.to_item() for clause in side(version_id, "Termination")]

    monkeypatch.setattr(comparison, "get_clauses_for_run", fake_read)

    comparison.compare_versions(ORG, a_version("v1", "committed"), a_version("v2", "committed"))

    assert runs == ["committed", "committed"]


def test_a_version_with_no_extraction_run_is_refused(monkeypatch):
    stub_runs(monkeypatch, {})

    with pytest.raises(comparison.ClausesNotExtractedError):
        comparison.compare_versions(ORG, a_version("v1"), {"id": "v2"})


def test_a_run_that_found_nothing_is_still_compared(monkeypatch):
    # extraction ran and found no clauses, which is not the same as never running
    stub_runs(monkeypatch, {"v1": side("v1", "Termination")})

    results = comparison.compare_versions(ORG, a_version("v1"), a_version("v2"))

    assert [result.change for result in results] == [ClauseChange.REMOVED]


def compared(left_text=None, right_text=None, label="Termination"):
    left = clause(label, text=left_text, version_id="v1") if left_text is not None else None
    right = clause(label, text=right_text, version_id="v2") if right_text is not None else None
    return comparison.compare_pair(ClausePair(label=label, left=left, right=right))


def test_the_same_wording_on_both_sides_is_unchanged():
    result = compared("Either party may terminate on thirty days notice.",
                      "Either party may terminate on thirty days notice.")

    assert result.change is ClauseChange.UNCHANGED
    assert result.similarity == 1.0


def test_different_wording_is_changed():
    result = compared("Either party may terminate on thirty days notice.",
                      "Either party may terminate on seven days notice.")

    assert result.change is ClauseChange.CHANGED
    assert 0.0 < result.similarity < 1.0


def test_a_clause_the_second_contract_dropped_is_removed():
    result = compared(left_text="Either party may terminate.")

    assert result.change is ClauseChange.REMOVED
    assert result.right is None
    assert result.similarity == 0.0


def test_a_clause_the_second_contract_introduced_is_added():
    result = compared(right_text="Either party may terminate.")

    assert result.change is ClauseChange.ADDED
    assert result.left is None


def test_spacing_and_case_alone_are_not_a_change():
    result = compared("Either party may terminate.", "either  party   MAY terminate.")

    assert result.change is ClauseChange.UNCHANGED


def test_punctuation_counts_as_a_change():
    # a comma can decide who owes what, so it is not normalised away
    result = compared("The vendor shall pay costs, fees and interest.",
                      "The vendor shall pay costs fees and interest.")

    assert result.change is ClauseChange.CHANGED


def test_a_small_edit_scores_closer_than_a_rewrite():
    edit = compared("Either party may terminate on thirty days notice.",
                    "Either party may terminate on sixty days notice.")
    rewrite = compared("Either party may terminate on thirty days notice.",
                       "Confidential information must be returned on request.")

    assert edit.similarity > rewrite.similarity


def test_both_clauses_are_kept_so_the_wording_can_be_shown():
    result = compared("Thirty days notice.", "Seven days notice.")

    assert result.left.text == "Thirty days notice."
    assert result.right.text == "Seven days notice."


def test_the_outcomes_are_counted_for_a_summary():
    counts = comparison.count_changes([
        compared("same wording", "same wording"),
        compared("thirty days", "seven days"),
        compared("thirty days", "seven days"),
        compared(left_text="only the first has this"),
        compared(right_text="only the second has this"),
    ])

    assert counts[ClauseChange.UNCHANGED] == 1
    assert counts[ClauseChange.CHANGED] == 2
    assert counts[ClauseChange.REMOVED] == 1
    assert counts[ClauseChange.ADDED] == 1


def test_every_outcome_is_counted_even_at_zero():
    counts = comparison.count_changes([])

    assert set(counts) == set(ClauseChange)
    assert sum(counts.values()) == 0


def test_comparing_two_versions_reports_every_clause(monkeypatch):
    stub_runs(monkeypatch, {
        "v1": side("v1", "Termination", "Confidentiality"),
        "v2": side("v2", "Termination", "Governing Law"),
    })

    results = comparison.compare_versions(ORG, a_version("v1"), a_version("v2"))

    assert [(result.label, result.change) for result in results] == [
        ("Termination", ClauseChange.UNCHANGED),
        ("Confidentiality", ClauseChange.REMOVED),
        ("Governing Law", ClauseChange.ADDED),
    ]


def a_difference(label="Termination", left_text="Thirty days notice.", right_text="Seven days notice."):
    return compared(left_text, right_text, label=label)


def summarised(monkeypatch, differences, completion=lambda prompt, system=None: "A summary."):
    seen = {}

    def record(prompt, system=None):
        seen["prompt"] = prompt
        seen["system"] = system
        return completion(prompt, system)

    monkeypatch.setattr(comparison, "get_completion", record)
    seen["result"] = comparison.summarise_changes("Nexa", "Orion", differences)
    return seen


def test_the_model_writes_up_what_changed(monkeypatch):
    seen = summarised(monkeypatch, [a_difference()])

    assert seen["result"] == "A summary."


def test_the_summary_is_trimmed(monkeypatch):
    seen = summarised(monkeypatch, [a_difference()], completion=lambda p, s=None: "  padded  ")

    assert seen["result"] == "padded"


def test_both_sides_of_a_difference_reach_the_model(monkeypatch):
    seen = summarised(monkeypatch, [a_difference()])

    assert "Thirty days notice." in seen["prompt"]
    assert "Seven days notice." in seen["prompt"]
    assert "Termination" in seen["prompt"]


def test_the_contracts_are_named_so_the_summary_can_name_them(monkeypatch):
    seen = summarised(monkeypatch, [a_difference()])

    assert "Nexa" in seen["prompt"]
    assert "Orion" in seen["prompt"]


def test_a_clause_only_one_contract_has_is_described_as_missing(monkeypatch):
    seen = summarised(monkeypatch, [compared(left_text="Only the first has this.")])

    assert "no such clause" in seen["prompt"]


def test_clauses_that_did_not_change_are_left_out(monkeypatch):
    seen = summarised(
        monkeypatch,
        [a_difference(), compared("identical wording", "identical wording", label="Confidentiality")],
    )

    assert "Confidentiality" not in seen["prompt"]


def test_nothing_differing_means_the_model_is_never_asked(monkeypatch):
    called = []
    monkeypatch.setattr(comparison, "get_completion", lambda p, s=None: called.append(p))

    unchanged = [compared("identical wording", "identical wording")]

    assert comparison.summarise_changes("Nexa", "Orion", unchanged) is None
    assert called == []


def test_an_empty_comparison_means_the_model_is_never_asked(monkeypatch):
    called = []
    monkeypatch.setattr(comparison, "get_completion", lambda p, s=None: called.append(p))

    assert comparison.summarise_changes("Nexa", "Orion", []) is None
    assert called == []


def test_an_unreachable_model_leaves_the_comparison_standing(monkeypatch):
    def explode(prompt, system=None):
        raise RuntimeError("OpenAI request failed")

    monkeypatch.setattr(comparison, "get_completion", explode)

    assert comparison.summarise_changes("Nexa", "Orion", [a_difference()]) is None


def test_the_model_is_told_to_use_only_the_clauses_it_is_given():
    system = comparison.SUMMARY_SYSTEM_PROMPT.lower()

    assert "only describe what the clauses below show" in system
    assert "do not guess" in system


def test_a_long_clause_is_trimmed_before_it_is_sent(monkeypatch):
    long_text = "word " * 500
    seen = summarised(monkeypatch, [a_difference(left_text=long_text)])

    assert len(seen["prompt"]) < 4000
    assert "..." in seen["prompt"]


def test_only_so_many_clauses_are_sent(monkeypatch):
    many = [a_difference(label=f"Clause {number}") for number in range(40)]
    seen = summarised(monkeypatch, many)

    assert "Clause 0" in seen["prompt"]
    assert f"Clause {comparison.SUMMARY_CLAUSE_LIMIT + 5}" not in seen["prompt"]


def across(*sides):
    return comparison.align_clauses([list(side) for side in sides])


def test_a_clause_every_contract_has_lines_up_in_one_row():
    rows = across(side("v1", "Termination"), side("v2", "Termination"), side("v3", "Termination"))

    assert len(rows) == 1
    assert rows[0].present_in == 3


def test_a_contract_missing_a_clause_leaves_a_gap_in_its_column():
    rows = across(side("v1", "Termination"), side("v2"), side("v3", "Termination"))

    assert rows[0].clauses[1] is None
    assert rows[0].present_in == 2


def test_a_clause_only_the_last_contract_has_still_gets_a_row():
    rows = across(side("v1", "Termination"), side("v2", "Governing Law"))

    assert [row.label for row in rows] == ["Termination", "Governing Law"]
    assert rows[1].clauses[0] is None
    assert rows[1].clauses[1] is not None


def test_the_first_contract_sets_the_row_order_across_contracts():
    rows = across(side("v1", "Payment", "Termination"), side("v2", "Termination", "Payment"))

    assert [row.label for row in rows] == ["Payment", "Termination"]


def test_the_columns_follow_the_order_the_contracts_were_asked_for():
    rows = across(side("v1", "Termination"), side("v2", "Termination"), side("v3"))

    assert [c.version_id if c else None for c in rows[0].clauses] == ["v1", "v2", None]


def test_the_models_wording_does_not_split_a_row():
    left = [clause("Termination", version_id="v1")]
    right = [clause("Termination Clause", version_id="v2")]

    rows = comparison.align_clauses([left, right])

    assert len(rows) == 1
    assert rows[0].present_in == 2


def test_the_same_wording_everywhere_is_consistent():
    left = [clause("Termination", text="Thirty days notice.", version_id="v1")]
    right = [clause("Termination", text="Thirty days notice.", version_id="v2")]

    assert comparison.align_clauses([left, right])[0].consistent


def test_wording_that_differs_anywhere_is_not_consistent():
    left = [clause("Termination", text="Thirty days notice.", version_id="v1")]
    right = [clause("Termination", text="Seven days notice.", version_id="v2")]

    assert not comparison.align_clauses([left, right])[0].consistent


def test_a_clause_only_one_contract_has_is_consistent_with_itself():
    rows = across(side("v1", "Termination"), side("v2"))

    assert rows[0].consistent


def test_spacing_and_case_alone_do_not_break_consistency():
    left = [clause("Termination", text="Thirty days notice.", version_id="v1")]
    right = [clause("Termination", text="thirty  DAYS notice.", version_id="v2")]

    assert comparison.align_clauses([left, right])[0].consistent


def test_a_contract_repeating_a_clause_type_fills_its_column_once():
    left = [clause("Payment", text="first", version_id="v1", order=0),
            clause("Payment", text="second", version_id="v1", order=1)]

    rows = comparison.align_clauses([left, side("v2", "Payment")])

    assert len(rows) == 1
    assert rows[0].clauses[0].text == "first"


def test_contracts_with_nothing_extracted_line_up_to_nothing():
    assert across(side("v1"), side("v2")) == []


def test_comparing_clause_types_reads_every_contracts_committed_run(monkeypatch):
    stub_runs(monkeypatch, {
        "v1": side("v1", "Termination", "Payment"),
        "v2": side("v2", "Termination"),
        "v3": side("v3", "Governing Law"),
    })

    rows = comparison.compare_clause_types(
        ORG, [a_version("v1"), a_version("v2"), a_version("v3")]
    )

    assert [(row.label, row.present_in) for row in rows] == [
        ("Termination", 2), ("Payment", 1), ("Governing Law", 1)
    ]


def segments(left_text, right_text):
    left = clause("Termination", text=left_text, version_id="v1") if left_text is not None else None
    right = clause("Termination", text=right_text, version_id="v2") if right_text is not None else None
    return comparison.segments_for(ClausePair(label="Termination", left=left, right=right))


def texts(side, change):
    return [segment.text for segment in side if segment.change is change]


def test_wording_both_contracts_share_is_marked_as_kept():
    kept, incoming = segments("Either party may terminate.", "Either party may terminate.")

    assert texts(kept, comparison.SegmentChange.SAME) == ["Either party may terminate."]
    assert texts(incoming, comparison.SegmentChange.SAME) == ["Either party may terminate."]


def test_words_only_the_first_contract_has_are_marked_as_dropped():
    kept, _ = segments("Either party may terminate on thirty days notice.",
                       "Either party may terminate on notice.")

    assert texts(kept, comparison.SegmentChange.REMOVED) == ["thirty days"]


def test_words_only_the_second_contract_has_are_marked_as_new():
    _, incoming = segments("Either party may terminate on notice.",
                           "Either party may terminate on thirty days notice.")

    assert texts(incoming, comparison.SegmentChange.ADDED) == ["thirty days"]


def test_replaced_wording_is_dropped_on_one_side_and_new_on_the_other():
    kept, incoming = segments("terminate on thirty days notice",
                              "terminate on seven days notice")

    assert texts(kept, comparison.SegmentChange.REMOVED) == ["thirty"]
    assert texts(incoming, comparison.SegmentChange.ADDED) == ["seven"]


def test_the_unchanged_wording_around_a_change_is_still_shown():
    kept, _ = segments("terminate on thirty days notice", "terminate on seven days notice")

    assert texts(kept, comparison.SegmentChange.SAME) == ["terminate on", "days notice"]


def test_the_segments_rebuild_each_contracts_own_wording():
    # every word comes back in order; runs of whitespace collapse, which is all
    # the page would render anyway
    left_text = "Either party may terminate on\n  thirty days notice."
    right_text = "Either party may terminate on seven days written notice."
    kept, incoming = segments(left_text, right_text)

    assert " ".join(segment.text for segment in kept).split() == left_text.split()
    assert " ".join(segment.text for segment in incoming).split() == right_text.split()


def test_the_case_a_reader_sees_is_left_alone():
    kept, _ = segments("The Supplier SHALL pay.", "The Supplier shall pay.")

    assert "SHALL" in " ".join(segment.text for segment in kept)


def test_a_clause_only_the_first_contract_has_is_all_dropped():
    kept, incoming = segments("Only the first has this.", None)

    assert texts(kept, comparison.SegmentChange.REMOVED) == ["Only the first has this."]
    assert incoming == []


def test_a_clause_only_the_second_contract_has_is_all_new():
    kept, incoming = segments(None, "Only the second has this.")

    assert kept == []
    assert texts(incoming, comparison.SegmentChange.ADDED) == ["Only the second has this."]


def test_a_compared_clause_carries_its_segments():
    result = compared("terminate on thirty days notice", "terminate on seven days notice")

    assert texts(result.left_segments, comparison.SegmentChange.REMOVED) == ["thirty"]
    assert texts(result.right_segments, comparison.SegmentChange.ADDED) == ["seven"]


def test_an_unchanged_clause_has_nothing_marked():
    result = compared("identical wording", "identical wording")

    assert texts(result.left_segments, comparison.SegmentChange.REMOVED) == []
    assert texts(result.right_segments, comparison.SegmentChange.ADDED) == []


def test_a_difference_in_case_alone_is_never_marked_up():
    # the clause counts as unchanged, so nothing may be shown as dropped or added
    result = compared("The Supplier SHALL pay.", "The Supplier shall pay.")

    assert result.change is ClauseChange.UNCHANGED
    assert texts(result.left_segments, comparison.SegmentChange.REMOVED) == []
    assert texts(result.right_segments, comparison.SegmentChange.ADDED) == []


def test_each_side_still_reads_in_its_own_case():
    result = compared("The Supplier SHALL pay.", "The Supplier shall pay.")

    assert "SHALL" in " ".join(s.text for s in result.left_segments)
    assert "shall" in " ".join(s.text for s in result.right_segments)


def test_what_counts_as_changed_and_what_gets_marked_up_agree():
    # every clause the badge calls unchanged has nothing marked, and every clause
    # it calls changed has something marked
    cases = [
        ("thirty days notice", "thirty days notice"),
        ("thirty days notice", "THIRTY DAYS NOTICE"),
        ("thirty  days   notice", "thirty days notice"),
        ("thirty days notice", "seven days notice"),
        ("thirty days notice", "thirty days written notice"),
    ]

    for left_text, right_text in cases:
        result = compared(left_text, right_text)
        marked = (
            texts(result.left_segments, comparison.SegmentChange.REMOVED)
            + texts(result.right_segments, comparison.SegmentChange.ADDED)
        )
        if result.change is ClauseChange.UNCHANGED:
            assert marked == [], f"{left_text!r} vs {right_text!r} is unchanged but marked {marked}"
        else:
            assert marked, f"{left_text!r} vs {right_text!r} is changed but nothing was marked"


# --- matching clauses by meaning (Task 2193 follow-up) -------------------------


def a_meaning(*values):
    """A unit vector standing in for an embedding, so cosines are predictable."""
    length = sum(v * v for v in values) ** 0.5
    return [v / length for v in values]


def test_a_clause_pairs_with_the_one_it_means_not_the_one_it_echoes(monkeypatch):
    # the wording overlap points the other way: "widget" appears in both of the
    # first pair, while the true counterparts share almost no words
    pay = ClauseCategory.PAYMENT_TERMS
    left = [clause("A", text="the widget ships in March", version_id="v1", order=0, category=pay)]
    right = [
        clause("B", text="the widget is painted red", version_id="v2", order=0, category=pay),
        clause("C", text="delivery occurs during spring", version_id="v2", order=1, category=pay),
    ]
    meanings = {
        "v1-clause-0": a_meaning(1.0, 0.0),
        "v2-clause-0": a_meaning(0.2, 1.0),
        "v2-clause-1": a_meaning(1.0, 0.1),
    }
    monkeypatch.setattr(comparison, "clause_meanings", lambda clauses: meanings)

    pairs = pair_clauses(left, right)

    assert pairs[0].right.raw_type == "C"


def test_the_strongest_correspondence_is_settled_first(monkeypatch):
    # walking the left contract in order would give "1" the shared counterpart
    # and leave "2" with nothing, though "2" matches it far better
    pay = ClauseCategory.PAYMENT_TERMS
    left = [
        clause("1", text="first", version_id="v1", order=0, category=pay),
        clause("2", text="second", version_id="v1", order=1, category=pay),
    ]
    right = [clause("3", text="third", version_id="v2", order=0, category=pay)]
    meanings = {
        "v1-clause-0": a_meaning(1.0, 0.9),
        "v1-clause-1": a_meaning(1.0, 0.0),
        "v2-clause-0": a_meaning(1.0, 0.05),
    }
    monkeypatch.setattr(comparison, "clause_meanings", lambda clauses: meanings)

    pairs = pair_clauses(left, right)

    matched = {p.left.raw_type: (p.right.raw_type if p.right else None) for p in pairs}
    assert matched == {"1": None, "2": "3"}


def test_clauses_that_mean_different_things_are_left_alone(monkeypatch):
    pay = ClauseCategory.PAYMENT_TERMS
    left = [clause("A", text="one", version_id="v1", order=0, category=pay)]
    right = [clause("B", text="two", version_id="v2", order=0, category=pay)]
    meanings = {"v1-clause-0": a_meaning(1.0, 0.0), "v2-clause-0": a_meaning(0.0, 1.0)}
    monkeypatch.setattr(comparison, "clause_meanings", lambda clauses: meanings)

    pairs = pair_clauses(left, right)

    assert pairs[0].right is None


def test_a_matching_label_still_wins_over_a_closer_meaning(monkeypatch):
    pay = ClauseCategory.PAYMENT_TERMS
    left = [clause("Payment", text="one", version_id="v1", order=0, category=pay)]
    right = [
        clause("Payment", text="two", version_id="v2", order=0, category=pay),
        clause("Something else", text="three", version_id="v2", order=1, category=pay),
    ]
    meanings = {
        "v1-clause-0": a_meaning(1.0, 0.0),
        "v2-clause-0": a_meaning(0.0, 1.0),
        "v2-clause-1": a_meaning(1.0, 0.0),
    }
    monkeypatch.setattr(comparison, "clause_meanings", lambda clauses: meanings)

    pairs = pair_clauses(left, right)

    assert pairs[0].right.raw_type == "Payment"


def test_comparison_still_works_when_the_clauses_cannot_be_embedded(monkeypatch):
    def explode(texts):
        raise RuntimeError("no model here")

    monkeypatch.setattr(comparison, "embed_texts", explode)
    pay = ClauseCategory.PAYMENT_TERMS
    left = [clause("Payment", text="the widget must be painted red", version_id="v1", category=pay)]
    right = [clause("Payment", text="the widget must be painted blue", version_id="v2", category=pay)]

    pairs = pair_clauses(left, right)

    assert pairs[0].right is not None


def test_nothing_to_embed_asks_for_nothing(monkeypatch):
    monkeypatch.setattr(
        comparison, "embed_texts", lambda texts: pytest.fail("should not have embedded")
    )

    assert comparison.clause_meanings([]) == {}
