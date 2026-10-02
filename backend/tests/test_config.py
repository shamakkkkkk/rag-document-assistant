from app.config import normalize_database_url


def test_postgres_urls_are_normalized_for_psycopg2():
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert normalize_database_url("postgresql://u:p@h/db?sslmode=require") == (
        "postgresql+psycopg2://u:p@h/db?sslmode=require"
    )


def test_explicit_driver_is_left_alone():
    url = "postgresql+psycopg2://u:p@h/db"
    assert normalize_database_url(url) == url
