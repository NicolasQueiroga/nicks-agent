"""Tests for query expansion — stop words and keyword extraction."""

from app.services.memory.query import build_tsquery, extract_keywords


class TestExtractKeywords:
    """Tests for keyword extraction."""

    def test_removes_english_stop_words(self):
        result = extract_keywords("what is the best way to do this")
        assert "what" not in result
        assert "the" not in result
        assert "best" in result
        assert "way" in result

    def test_removes_portuguese_stop_words(self):
        result = extract_keywords("quando o corinthians joga")
        assert "quando" not in result
        assert result == ["corinthians", "joga"]

    def test_removes_portuguese_prepositions(self):
        result = extract_keywords("qual foi o último título do corinthians")
        assert "qual" not in result
        assert "foi" not in result
        assert "último" in result
        assert "título" in result
        assert "corinthians" in result

    def test_removes_short_words(self):
        result = extract_keywords("I am ok eu sou bom")
        assert "ok" not in result  # len < 3
        assert "am" not in result
        assert "sou" not in result
        assert "bom" in result

    def test_preserves_significant_words(self):
        result = extract_keywords("python async programming database")
        assert result == ["python", "async", "programming", "database"]

    def test_preserves_portuguese_significant_words(self):
        result = extract_keywords("programador python futebol corinthians")
        assert result == ["programador", "python", "futebol", "corinthians"]

    def test_empty_query(self):
        assert extract_keywords("") == []

    def test_all_stop_words_english(self):
        assert extract_keywords("the and or but") == []

    def test_all_stop_words_portuguese(self):
        assert extract_keywords("o que é isso") == []

    def test_case_insensitive(self):
        result = extract_keywords("Python PostgreSQL")
        assert result == ["python", "postgresql"]

    def test_unicode_words(self):
        result = extract_keywords("café résumé naïve")
        assert len(result) == 3

    def test_mixed_language_query(self):
        result = extract_keywords("qual a melhor library para async programming")
        assert "library" in result
        assert "async" in result
        assert "programming" in result


class TestBuildTsquery:
    """Tests for PostgreSQL tsquery building."""

    def test_single_keyword(self):
        assert build_tsquery(["python"]) == "python"

    def test_multiple_keywords_uses_or(self):
        assert build_tsquery(["corinthians", "joga"]) == "corinthians | joga"

    def test_empty_list(self):
        assert build_tsquery([]) == ""

    def test_escapes_single_quotes(self):
        result = build_tsquery(["o'reilly"])
        assert result == "o''reilly"
