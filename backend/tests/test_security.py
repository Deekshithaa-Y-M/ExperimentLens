import pytest

from experimentlens.config import load_runtime_config
from experimentlens.reports import safe_report_filename


def test_runtime_config_defaults_and_valid_overrides():
    config = load_runtime_config({})
    assert config.max_request_bytes == 1_048_576
    assert config.max_csv_bytes == 10_485_760
    assert config.allowed_hosts == ("localhost", "127.0.0.1", "testserver")
    assert config.allowed_origins == ()

    config = load_runtime_config({
        "EXPERIMENTLENS_MAX_REQUEST_BYTES": "2048",
        "EXPERIMENTLENS_MAX_CSV_BYTES": "4096",
        "EXPERIMENTLENS_ALLOWED_HOSTS": "api.example",
        "EXPERIMENTLENS_CORS_ALLOWED_ORIGINS": "https://app.example",
    })
    assert config.max_request_bytes == 2048
    assert config.max_csv_bytes == 4096
    assert config.allowed_origins == ("https://app.example",)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EXPERIMENTLENS_MAX_REQUEST_BYTES", "not-an-int"),
        ("EXPERIMENTLENS_MAX_REQUEST_BYTES", "1"),
        ("EXPERIMENTLENS_ALLOWED_HOSTS", ""),
        ("EXPERIMENTLENS_CORS_ALLOWED_ORIGINS", "javascript://example"),
    ],
)
def test_invalid_runtime_config_is_rejected(name, value):
    with pytest.raises(ValueError):
        load_runtime_config({name: value})


@pytest.mark.parametrize(
    "origin",
    [
        "https://app.example",
        "https://app.example:8443",
        "http://localhost",
        "http://localhost:3000",
        "http://127.0.0.1",
        "http://127.0.0.1:8080",
        "http://127.42.0.1",
        "http://[::1]",
    ],
)
def test_cors_origin_allowlist_accepts_precise_http_and_https_origins(origin):
    config = load_runtime_config({
        "EXPERIMENTLENS_CORS_ALLOWED_ORIGINS": origin,
    })
    assert config.allowed_origins == (origin,)


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost.attacker.example",
        "http://127.0.0.1.attacker.example",
        "https://user@app.example",
        "https://app.example/path",
        "https://app.example?debug=true",
        "https://app.example#fragment",
        "ftp://app.example",
        "javascript://example",
    ],
)
def test_cors_origin_allowlist_rejects_lookalikes_credentials_paths_and_schemes(origin):
    with pytest.raises(ValueError):
        load_runtime_config({
            "EXPERIMENTLENS_CORS_ALLOWED_ORIGINS": origin,
        })


@pytest.mark.parametrize(
    "identifier",
    [
        "../unsafe",
        "report\r\nX-Evil: yes",
        "unicode-\u0438\u00a7",
        "CON",
        "LPT1",
        "../../nul",
    ],
)
def test_report_filename_is_ascii_basename_only(identifier):
    filename = safe_report_filename(identifier, "json")
    assert filename.startswith("experimentlens-report-")
    assert filename.endswith(".json")
    assert "/" not in filename
    assert "\\" not in filename
    assert "\r" not in filename
    assert "\n" not in filename
