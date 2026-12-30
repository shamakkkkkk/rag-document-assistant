import pytest

from app import config
from app.config import cloud_name_for, min_similarity_for, normalize_database_url


def test_postgres_urls_are_normalized_for_psycopg2():
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert normalize_database_url("postgresql://u:p@h/db?sslmode=require") == (
        "postgresql+psycopg2://u:p@h/db?sslmode=require"
    )


@pytest.mark.parametrize(
    "pasted", ["psql 'postgresql://u:p@h/db'", '"postgres://u:p@h/db"', " postgresql://u:p@h/db\n"]
)
def test_connection_strings_can_be_pasted_the_way_they_were_copied(pasted):
    assert normalize_database_url(pasted) == "postgresql+psycopg2://u:p@h/db"


def test_values_may_have_spaces_around_them(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", " sk-key\n")
    assert config._env("OPENAI_API_KEY") == "sk-key"
    monkeypatch.setenv("OPENAI_API_KEY", " ")
    assert config._env("OPENAI_API_KEY", "nothing") == "nothing"


def test_explicit_driver_is_left_alone():
    url = "postgresql+psycopg2://u:p@h/db"
    assert normalize_database_url(url) == url


@pytest.mark.parametrize(
    "url, name",
    [
        ("https://api.openai.com/v1", "OpenAI"),
        ("https://generativelanguage.googleapis.com/v1beta/openai", "Google Gemini"),
        ("https://llm.example.com/v1", "llm.example.com"),
    ],
)
def test_the_user_is_told_who_receives_the_text(url, name):
    assert cloud_name_for(url) == name


def test_similarity_limit_belongs_to_the_model(monkeypatch):
    assert min_similarity_for("embeddinggemma:latest") == min_similarity_for("embeddinggemma")
    assert min_similarity_for("embeddinggemma") < min_similarity_for("nomic-embed-text")
    assert min_similarity_for("brand-new-model") == config.MIN_SIMILARITY_UNKNOWN_MODEL
    monkeypatch.setattr(config, "MIN_SIMILARITY_OVERRIDE", "0.9")
    assert min_similarity_for("embeddinggemma") == 0.9
