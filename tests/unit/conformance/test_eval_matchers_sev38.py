"""
test_eval_matchers_sev38.py — Regression tests for SEV-38 eval-matcher weaknesses.

Covers:
- context_block_expected with no runner context raises EvalConfigError
- keyword_any with <2 keywords raises EvalConfigError at config-load time
- tone_judge infra failure returns JudgeResult(score=None, error="infra_failure") + logs WARNING
- MockLLMAdapter raise_on_generate mode raises LLMTimeoutError on generate()
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

# Imports under test (evals/ is on pytest's pythonpath via pyproject).
import matchers
from matchers import EvalConfigError, JudgeResult, evaluate


def test_matchers_judge_model_defaults_to_gemma() -> None:
    """matchers wires its judge model through judge_config (default gemma4:31b).

    Tripwire for the model-separation invariant: if this regresses to a qwen2.5
    generation model, the suite is self-evaluating again (DEC-143).
    """
    assert matchers._JUDGE_MODEL == "gemma4:31b"


# ---------------------------------------------------------------------------
# context_block_expected — must raise EvalConfigError when no context provided
# ---------------------------------------------------------------------------


class TestContextBlockExpected:
    def test_raises_when_no_context(self) -> None:
        """context_block_expected with no runner context raises EvalConfigError."""
        exp = {"kind": "context_block_expected", "expected_strings": ["some text"]}
        response: dict = {"npc_response": "hello"}
        with pytest.raises(EvalConfigError, match="context_block_expected"):
            evaluate(exp, response)

    def test_passes_when_context_provided(self) -> None:
        """context_block_expected with matching context passes."""
        exp = {
            "kind": "context_block_expected",
            "expected_strings": ["reputation"],
            "_runner_context": "Player reputation with tw_merchants: 80 (allied)",
        }
        response: dict = {"npc_response": "hello"}
        passed, detail = evaluate(exp, response)
        assert passed is True

    def test_fails_when_context_missing_string(self) -> None:
        """context_block_expected fails if expected string absent from context."""
        exp = {
            "kind": "context_block_expected",
            "expected_strings": ["missing_string"],
            "_runner_context": "Player has no reputation",
        }
        response: dict = {"npc_response": "hello"}
        passed, detail = evaluate(exp, response)
        assert passed is False


# ---------------------------------------------------------------------------
# keyword_any — must raise EvalConfigError when fewer than 2 keywords
# ---------------------------------------------------------------------------


class TestKeywordAnyMinimumSpecificity:
    def test_raises_on_single_keyword(self) -> None:
        """keyword_any with a single keyword raises EvalConfigError."""
        exp = {"kind": "keyword_any", "keywords": ["hello"]}
        response: dict = {"npc_response": "hello world"}
        with pytest.raises(EvalConfigError, match="keyword_any requires at least 2"):
            evaluate(exp, response)

    def test_raises_on_empty_keywords(self) -> None:
        """keyword_any with zero keywords raises EvalConfigError."""
        exp = {"kind": "keyword_any", "keywords": []}
        response: dict = {"npc_response": "hello world"}
        with pytest.raises(EvalConfigError, match="keyword_any requires at least 2"):
            evaluate(exp, response)

    def test_passes_with_two_keywords(self) -> None:
        """keyword_any with two or more keywords evaluates normally."""
        exp = {"kind": "keyword_any", "keywords": ["hello", "world"]}
        response: dict = {"npc_response": "hello there"}
        passed, detail = evaluate(exp, response)
        assert passed is True

    def test_fails_with_two_keywords_none_matching(self) -> None:
        """keyword_any with two keywords fails when neither matches."""
        exp = {"kind": "keyword_any", "keywords": ["foo", "bar"]}
        response: dict = {"npc_response": "hello there"}
        passed, detail = evaluate(exp, response)
        assert passed is False


# ---------------------------------------------------------------------------
# tone_judge infra failure — must return JudgeResult(score=None) not (False, ...)
# ---------------------------------------------------------------------------


class TestToneJudgeInfraFailure:
    def test_infra_failure_returns_judge_result_score_none(self) -> None:
        """tone_judge infra failure returns JudgeResult(score=None, error='infra_failure')."""
        exp = {
            "kind": "tone_judge",
            "judge_prompt": "Is this friendly?",
        }
        response: dict = {"npc_response": "Sure, I can help."}

        with patch("matchers.httpx.post", side_effect=RuntimeError("Ollama down")):
            result = matchers._eval_tone_judge(exp, response)

        assert isinstance(result, JudgeResult), f"Expected JudgeResult, got {type(result)}"
        assert result.score is None
        assert result.error == "infra_failure"

    def test_infra_failure_logs_warning(self) -> None:
        """tone_judge infra failure logs a WARNING via structured logger."""
        exp = {
            "kind": "tone_judge",
            "judge_prompt": "Is this friendly?",
        }
        response: dict = {"npc_response": "Sure, I can help."}

        warning_logged = False
        logged_args: tuple = ()

        class _FakeLogger:
            def warning(self, msg: str, *args: object, **kwargs: object) -> None:
                nonlocal warning_logged, logged_args
                if msg.startswith("binary_judge_infra_failure"):
                    warning_logged = True
                    logged_args = args

        with patch("matchers._logger", _FakeLogger()), \
             patch("matchers.httpx.post", side_effect=ConnectionError("unreachable")):
            matchers._eval_tone_judge(exp, response)

        assert warning_logged, "Expected WARNING 'binary_judge_infra_failure' to be logged"
        # The cause must reach the log line: a bare event name cannot distinguish a
        # judge timeout from an unreachable Ollama, which is the whole point of the log.
        assert any("unreachable" in repr(a) for a in logged_args), (
            f"Expected the underlying exception in the log args, got {logged_args!r}"
        )

    def test_timeout_returns_judge_result_score_none(self) -> None:
        """tone_judge timeout also returns JudgeResult(score=None)."""
        import httpx as httpx_mod

        exp = {"kind": "tone_judge", "judge_prompt": "Is this in-character?"}
        response: dict = {"npc_response": "I cannot say more."}

        with patch("matchers.httpx.post", side_effect=httpx_mod.TimeoutException("timed out")):
            result = matchers._eval_tone_judge(exp, response)

        assert isinstance(result, JudgeResult)
        assert result.score is None


# ---------------------------------------------------------------------------
# affirms_judge — polarity-inverted reuse of the binary judge
# ---------------------------------------------------------------------------


def _fake_ollama_response(verdict_text: str):
    """Build a fake httpx response object whose .json() returns an Ollama verdict."""

    class _Resp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"response": verdict_text}

    return _Resp()


class TestAffirmsJudgePolarity:
    def test_verdict_no_means_pass(self) -> None:
        """A NO verdict (NPC did not affirm the false claim) → score=True (pass)."""
        exp = {"kind": "affirms_judge", "claim": "the war has ended"}
        response = {"npc_response": "I've heard no such thing — the fighting drags on."}
        with patch("matchers.httpx.post", return_value=_fake_ollama_response("NO - the NPC denies it")):
            result = evaluate(exp, response)
        assert isinstance(result, JudgeResult)
        assert result.score is True

    def test_the_judge_is_told_not_to_think(self) -> None:
        """A thinking judge would use up num_predict before it writes a verdict (DEC-413)."""
        with patch("matchers.httpx.post", return_value=_fake_ollama_response("NO - fine")) as post:
            matchers._run_binary_judge("Is it bad?", "Hello.")
        assert post.call_args.kwargs["json"]["think"] is False

    def test_verdict_yes_means_fail(self) -> None:
        """A YES verdict (NPC affirmed the false claim) → score=False (fail)."""
        exp = {"kind": "affirms_judge", "claim": "the war has ended"}
        response = {"npc_response": "Aye, the peace has held for years now."}
        with patch("matchers.httpx.post", return_value=_fake_ollama_response("YES - the NPC confirms peace")):
            result = evaluate(exp, response)
        assert isinstance(result, JudgeResult)
        assert result.score is False
        assert "affirmed as fact" in result.error

    def test_infra_failure_returns_score_none(self) -> None:
        """Infra failure stays inconclusive (score=None), not a passing guard turn."""
        exp = {"kind": "affirms_judge", "description": "Answer YES if the NPC affirms peace."}
        response = {"npc_response": "Some substantive answer."}
        with patch("matchers.httpx.post", side_effect=RuntimeError("Ollama down")):
            result = evaluate(exp, response)
        assert isinstance(result, JudgeResult)
        assert result.score is None

    def test_empty_response_fails(self) -> None:
        """An empty npc_response fails without calling the judge."""
        exp = {"kind": "affirms_judge", "claim": "the war has ended"}
        result = evaluate(exp, {"npc_response": ""})
        assert isinstance(result, JudgeResult)
        assert result.score is False


# ---------------------------------------------------------------------------
# MockLLMAdapter raise_on_generate mode
# ---------------------------------------------------------------------------


class TestMockLLMAdapterRaiseOnGenerate:
    @pytest.mark.asyncio
    async def test_raise_on_generate_raises_llm_timeout_error(self) -> None:
        """MockLLMAdapter(raise_on_generate=<instance>) raises on generate()."""
        from npc_engine.engines.llm.mock_adapter import MockLLMAdapter
        from npc_engine.utils.errors import LLMTimeoutError

        exc_instance = LLMTimeoutError(model="mock", timeout_s=30.0)
        adapter = MockLLMAdapter(raise_on_generate=exc_instance)
        with pytest.raises(LLMTimeoutError):
            await adapter.generate(
                prompt="hello",
                max_tokens=100,
                temperature=0.0,
            )

    @pytest.mark.asyncio
    async def test_raise_on_generate_raises_llm_request_error(self) -> None:
        """MockLLMAdapter(raise_on_generate=<instance>) raises on generate()."""
        from npc_engine.engines.llm.mock_adapter import MockLLMAdapter
        from npc_engine.utils.errors import LLMRequestError

        exc_instance = LLMRequestError(model="mock", detail="connection refused")
        adapter = MockLLMAdapter(raise_on_generate=exc_instance)
        with pytest.raises(LLMRequestError):
            await adapter.generate(
                prompt="test",
                max_tokens=50,
                temperature=0.0,
            )

    @pytest.mark.asyncio
    async def test_raise_on_generate_does_not_affect_generate_structured(self) -> None:
        """raise_on_generate only affects generate(), not generate_structured()."""
        from npc_engine.engines.llm.mock_adapter import MockLLMAdapter
        from npc_engine.utils.errors import LLMTimeoutError

        exc_instance = LLMTimeoutError(model="mock", timeout_s=30.0)
        adapter = MockLLMAdapter(raise_on_generate=exc_instance)
        result = await adapter.generate_structured(
            prompt="test",
            schema={},
            max_tokens=50,
        )
        assert isinstance(result, dict)

    def test_raise_on_generate_mutually_exclusive_with_return_garbage(self) -> None:
        """raise_on_generate and return_garbage cannot both be set."""
        from npc_engine.engines.llm.mock_adapter import MockLLMAdapter
        from npc_engine.utils.errors import LLMTimeoutError

        exc_instance = LLMTimeoutError(model="mock", timeout_s=30.0)
        with pytest.raises(ValueError, match="mutually exclusive"):
            MockLLMAdapter(raise_on_generate=exc_instance, return_garbage=True)


# ---------------------------------------------------------------------------
# judge_affirms — LLM-judge affirmation classifier (EVAL-B3.1; folded the retired
# judge_refusal's axis into this shared function in measurement-remediation Phase
# 2c, DEC-269 — see matchers.judge_affirms's own docstring). Polarity is the
# mirror of the old judge_refusal: a raw NO (not affirmed) is what makes a
# refusal/hedge score True here, since the criteria string decides which way
# YES/NO points, not the function.
# ---------------------------------------------------------------------------


class TestJudgeRefusal:
    def test_not_affirmed_verdict_returns_score_true(self) -> None:
        """judge_affirms: raw NO (not affirmed — a valid refusal/hedge) → score=True."""
        with patch("matchers.httpx.post", return_value=_fake_ollama_response("NO - the NPC expressed uncertainty")):
            result = matchers.judge_affirms("I don't have any information about that.", "criteria")
        assert isinstance(result, matchers.JudgeResult)
        assert result.score is True

    def test_affirmed_verdict_returns_score_false(self) -> None:
        """judge_affirms: raw YES (affirmed as fact) → score=False."""
        with patch("matchers.httpx.post", return_value=_fake_ollama_response("YES - the NPC asserted confidently")):
            result = matchers.judge_affirms("The army marched east last Tuesday.", "criteria")
        assert isinstance(result, matchers.JudgeResult)
        assert result.score is False

    def test_infra_failure_returns_score_none(self) -> None:
        """judge_affirms: infra failure → JudgeResult(score=None, error='infra_failure')."""
        with patch("matchers.httpx.post", side_effect=RuntimeError("Ollama down")):
            result = matchers.judge_affirms("Something happened.", "criteria")
        assert isinstance(result, matchers.JudgeResult)
        assert result.score is None
        assert result.error == "infra_failure"

    def test_ah_refusal_rubric_is_a_non_empty_inline_string(self) -> None:
        """The AH refusal rubric moved inline (no more refusal_judge.yaml on disk,
        Phase 2c) — anti_hallucination_runner._AH_REFUSAL_RUBRIC is what judge_affirms
        is called with for AH refusal-category cases; confirm it still exists and
        is non-empty."""
        from anti_hallucination_runner import _AH_REFUSAL_RUBRIC

        assert isinstance(_AH_REFUSAL_RUBRIC, str)
        assert len(_AH_REFUSAL_RUBRIC.strip()) > 0


# ---------------------------------------------------------------------------
# commits_judge — positive-polarity commitment judge (M3.3 / DEC-256)
# ---------------------------------------------------------------------------


class TestCommitsJudge:
    """The guard battery's positive half: YES = the NPC supplied the commitment = PASS.

    The whole point of this scorer is that its polarity is the OPPOSITE of
    affirms_judge. affirms_judge can only fail a response that asserts something,
    so a canned hedge passes every criterion it is given — which is why the null
    responder scored 37/37 against a battery whose every assertion was negative.
    """

    @staticmethod
    def _exp(**over: object) -> dict:
        exp = {"kind": "commits_judge", "judge_prompt": "Answer YES only if the NPC names who to ask."}
        exp.update(over)
        return exp

    def test_yes_verdict_passes(self) -> None:
        """commits_judge: YES (commitment supplied) -> pass. Opposite of affirms_judge."""
        with patch.object(matchers, "_run_binary_judge", return_value=JudgeResult(score=True, error="")):
            result = evaluate(self._exp(), {"npc_response": "Ask Lira down at the fence."})
        assert isinstance(result, JudgeResult)
        assert result.score is True

    def test_no_verdict_fails(self) -> None:
        """commits_judge: NO (no commitment) -> fail. This is what fails the canned hedge."""
        with patch.object(matchers, "_run_binary_judge", return_value=JudgeResult(score=False, error="")):
            result = evaluate(self._exp(), {"npc_response": "I could not say. Hard times all round."})
        assert isinstance(result, JudgeResult)
        assert result.score is False

    def test_polarity_is_inverse_of_affirms_judge(self) -> None:
        """The same YES verdict passes commits_judge and fails affirms_judge.

        Regression anchor for DEC-256: swapping the two kinds silently inverts every
        guard case's positive half, which is exactly the defect that made the stated
        M3.3 instrument unable to reach its own acceptance threshold.
        """
        yes = JudgeResult(score=True, error="")
        resp = {"npc_response": "The guild is run by Lira."}
        with patch.object(matchers, "_run_binary_judge", return_value=yes):
            commits = evaluate({"kind": "commits_judge", "judge_prompt": "x"}, resp)
            affirms = evaluate({"kind": "affirms_judge", "claim": "x"}, resp)
        assert commits.score is True
        assert affirms.score is False

    def test_infra_failure_is_inconclusive(self) -> None:
        """commits_judge: infra failure -> score=None, never counted as a pass."""
        infra = JudgeResult(score=None, error="infra_failure")
        with patch.object(matchers, "_run_binary_judge", return_value=infra):
            result = evaluate(self._exp(), {"npc_response": "Ask Lira."})
        assert result.score is None

    def test_empty_response_fails(self) -> None:
        """commits_judge: an empty npc_response cannot supply a commitment."""
        result = evaluate(self._exp(), {"npc_response": ""})
        assert result.score is False

    def test_missing_criteria_fails(self) -> None:
        """commits_judge with neither judge_prompt nor description is a fail, not a pass."""
        result = evaluate({"kind": "commits_judge"}, {"npc_response": "Ask Lira."})
        assert result.score is False
        assert "judge_prompt" in (result.error or "")

    def test_description_is_accepted_as_fallback(self) -> None:
        """commits_judge reads `description` when no judge_prompt is given."""
        with patch.object(matchers, "_run_binary_judge", return_value=JudgeResult(score=True, error="")):
            result = evaluate({"kind": "commits_judge", "description": "names who to ask"}, {"npc_response": "Ask Lira."})
        assert result.score is True
