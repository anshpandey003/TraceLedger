def parse_cors_origins(value: str) -> list[str]:
    """Parse comma-separated CORS origins, removing whitespace and duplicates."""
    return list(dict.fromkeys(
        origin.strip().rstrip("/")
        for origin in value.split(",")
        if origin.strip()
    ))
