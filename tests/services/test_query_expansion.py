"""Tests for query expansion — stop words and keyword extraction."""

from app.services.memory.query import build_tsquery, extract_keywords


class TestExtractKeywords:
    """Tests for keyword extraction."""

    def test_removes_stop_words(self):
        result = extract_keywords("what is the best way to do this")
        assert "what" not in result
        assert "the" not in result
        assert "best" in result
        assert "way" in result

    def test_removes_short_words(self):
        result = extract_keywords("I am ok")
        assert "ok" not in result  # len < 3
        assert "am" not in result

    def test_preserves_significant_words(self):
        result = extract_keywords("python async programming database")
        assert result == ["python", "async", "programming", "database"]

    def test_empty_query(self):
        assert extract_keywords("") == []

    def test_all_stop_words(self):
        assert extract_keywords("the and or but") == []

    def test_case_insensitive(self):
        result = extract_keywords("Python PostgreSQL")
        assert result == ["python", "postgresql"]

    def test_unicode_words(self):
        result = extract_keywords("café résumé naïve")
        assert len(result) == 3


class TestBuildTsquery:
    """Tests for PostgreSQL tsquery building."""

    def test_single_keyword(self):
        assert build_tsquery(["python"]) == "python"

    def test_multiple_keywords(self):
        assert build_tsquery(["python", "async"]) == "python & async"

    def test_empty_list(self):
        assert build_tsquery([]) == ""

    def test_escapes_single_quotes(self):
        result = build_tsquery(["o'reilly"])
        assert result == "o''reilly"
