from pathlib import Path

from core import run_query


def test_invalid_certificate_error_does_not_echo_password(tmp_path):
    cert = tmp_path / "invalido.pfx"
    cert.write_bytes(b"not-a-certificate")
    password = "SenhaSecreta-9!"
    logs = []
    cfg = {
        "format": "CONSULTA",
        "env": "Testes",
        "cnpj": "11222333000181",
        "nsu": "0",
        "year": "2026",
        "month": "3",
        "cert": str(cert),
        "password": password,
        "out": str(tmp_path),
    }
    try:
        run_query(cfg, logs.append, None, None)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("PFX inválido deveria falhar")
    blob = message + "\n" + "\n".join(logs)
    assert password not in blob
    assert "senha incorreta" in message.lower() or "pfx inválido" in message.lower()


def test_core_does_not_log_the_password_field():
    source = Path(__file__).resolve().parents[1].joinpath("core.py").read_text(encoding="utf-8")
    logged = [line for line in source.splitlines() if "log(" in line and "password" in line.lower()]
    assert logged == []
