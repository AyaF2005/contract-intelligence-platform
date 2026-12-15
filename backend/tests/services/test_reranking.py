"""Reordering retrieved chunks by how well they answer the question."""

from app.services import reranking


def a_row(chunk_id, text="some text"):
    return {"id": chunk_id, "text": text, "score": 0.5}


def scoring(monkeypatch, scores):
    """A stand-in for the cross-encoder that returns the scores given."""

    class Model:
        def predict(self, pairs):
            return scores[: len(pairs)]

    monkeypatch.setattr(reranking, "_model", lambda: Model())


def test_the_best_answer_is_moved_to_the_front(monkeypatch):
    scoring(monkeypatch, [0.1, 0.9, 0.4])
    rows = [a_row("a"), a_row("b"), a_row("c")]

    assert [row["id"] for row in reranking.rerank("q", rows, 3)] == ["b", "c", "a"]


def test_only_the_best_are_kept(monkeypatch):
    scoring(monkeypatch, [0.1, 0.9, 0.4])
    rows = [a_row("a"), a_row("b"), a_row("c")]

    assert [row["id"] for row in reranking.rerank("q", rows, 2)] == ["b", "c"]


def test_the_retrieval_score_is_left_alone(monkeypatch):
    scoring(monkeypatch, [0.9, 0.1])

    ranked = reranking.rerank("q", [a_row("a"), a_row("b")], 2)

    assert all(row["score"] == 0.5 for row in ranked)


def test_more_candidates_than_it_will_score_are_cut_first(monkeypatch):
    seen = {}

    class Model:
        def predict(self, pairs):
            seen["pairs"] = len(pairs)
            return [0.5] * len(pairs)

    monkeypatch.setattr(reranking, "_model", lambda: Model())
    rows = [a_row(f"chunk-{n}") for n in range(reranking.MAX_CANDIDATES + 20)]

    reranking.rerank("q", rows, 5)

    assert seen["pairs"] == reranking.MAX_CANDIDATES


def test_a_single_row_needs_no_model(monkeypatch):
    def explode():
        raise AssertionError("should not load the model")

    monkeypatch.setattr(reranking, "_model", explode)

    assert [row["id"] for row in reranking.rerank("q", [a_row("a")], 5)] == ["a"]


def test_a_model_that_will_not_load_leaves_the_order_alone(monkeypatch):
    def explode():
        raise RuntimeError("no model here")

    monkeypatch.setattr(reranking, "_model", explode)
    rows = [a_row("a"), a_row("b"), a_row("c")]

    assert [row["id"] for row in reranking.rerank("q", rows, 2)] == ["a", "b"]
