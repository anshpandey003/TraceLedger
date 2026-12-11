from backend.app.core.cors import parse_cors_origins


def test_parse_cors_origins_with_multiple_origins():
    assert parse_cors_origins(
        "http://localhost:3000, https://traceledger.example"
    ) == [
        "http://localhost:3000",
        "https://traceledger.example",
    ]


def test_parse_cors_origins_removes_whitespace_and_duplicates():
    assert parse_cors_origins(
        " https://traceledger.example/ ,https://traceledger.example "
    ) == ["https://traceledger.example"]


def test_parse_cors_origins_ignores_empty_entries():
    assert parse_cors_origins(" , , ") == []
