"""Tests for token budget enforcement in the context packer."""

from unittest.mock import MagicMock, patch

from app.services.memory.packer import _enforce_token_budget, _estimate_tokens


class TestEstimateTokens:
    """Tests for the fast token approximation."""

    def test_empty_string(self):
        assert _estimate_tokens("") == 0

    def test_short_string(self):
        # "hello" = 5 chars → 5//3 = 1 token
        assert _estimate_tokens("hello") == 1

    def test_longer_string(self):
        # 300 chars → 100 tokens
        assert _estimate_tokens("a" * 300) == 100


class TestEnforceTokenBudget:
    """Tests for context trimming."""

    def _mock_settings(self, max_tokens: int = 30000) -> MagicMock:
        s = MagicMock()
        s.context_max_tokens = max_tokens
        return s

    def test_zero_budget_skips_trimming(self):
        """context_max_tokens=0 means unlimited — no trimming at all."""
        msgs = [
            {"role": "system", "content": "x" * 1000000},
            {"role": "user", "content": "y" * 1000000},
        ]
        with patch("app.services.memory.packer.get_settings", return_value=self._mock_settings(0)):
            result = _enforce_token_budget(msgs)
        assert len(result) == 2  # unchanged

    def test_under_budget_no_change(self):
        """Messages under budget are returned unchanged."""
        msgs = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi!"},
        ]
        with patch(
            "app.services.memory.packer.get_settings", return_value=self._mock_settings(30000)
        ):
            result = _enforce_token_budget(msgs)
        assert len(result) == 3

    def test_trims_oldest_messages_first(self):
        """When over budget, oldest conversation messages are removed first."""
        system = {"role": "system", "content": "System prompt " * 100}  # ~500 chars
        msgs = [system] + [
            {"role": "user", "content": f"Message {i} " * 500}  # ~4000 chars each
            for i in range(10)
        ]
        # Budget: ~2000 tokens → should trim several messages
        with patch(
            "app.services.memory.packer.get_settings", return_value=self._mock_settings(2000)
        ):
            result = _enforce_token_budget(msgs)

        # Should keep system + at least 3 conversation messages
        assert result[0]["role"] == "system"
        conv = [m for m in result if m["role"] != "system"]
        assert len(conv) >= 3
        assert len(conv) < 10

    def test_keeps_minimum_3_messages(self):
        """Even under extreme budget, keep at least 3 conversation messages."""
        system = {"role": "system", "content": "x" * 90000}  # huge system prompt
        msgs = [system] + [{"role": "user", "content": f"msg {i} " * 100} for i in range(5)]
        with patch(
            "app.services.memory.packer.get_settings", return_value=self._mock_settings(100)
        ):
            result = _enforce_token_budget(msgs)

        conv = [m for m in result if m["role"] != "system"]
        assert len(conv) == 3

    def test_injects_context_note(self):
        """When trimming occurs, a <context-note> is added to system message."""
        system = {"role": "system", "content": "System"}
        msgs = [system] + [{"role": "user", "content": "x" * 30000} for _ in range(5)]
        with patch(
            "app.services.memory.packer.get_settings", return_value=self._mock_settings(5000)
        ):
            result = _enforce_token_budget(msgs)

        assert "<context-note>" in result[0]["content"]
        assert "messages removed" in result[0]["content"]
