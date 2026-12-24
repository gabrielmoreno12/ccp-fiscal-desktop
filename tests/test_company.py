import company


CNPJ = "11222333000181"


def test_historical_name_is_cached_without_network(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls = []

    def fail_get(*args, **kwargs):
        calls.append(args)
        raise AssertionError("não deveria consultar a rede")

    monkeypatch.setattr(company.requests, "get", fail_get)
    logs = []
    first = company.resolve(CNPJ, "Produção", "Empresa Histórica", logs.append)
    second = company.resolve(CNPJ, "Produção", "", logs.append)
    assert first == "Empresa Histórica"
    assert second == "Empresa Histórica"
    assert calls == []


def test_public_name_uses_brasilapi_when_cache_is_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    class Response:
        status_code = 200

        def json(self):
            return {"cnpj": CNPJ, "razao_social": "Nome Público Ltda"}

    monkeypatch.setattr(company.requests, "get", lambda *args, **kwargs: Response())
    name = company.resolve(CNPJ, "Produção", "", lambda *_: None)
    assert name == "Nome Público Ltda"


def test_invalid_cnpj_does_not_resolve():
    assert company.resolve("123", "Produção", "Nome", lambda *_: None) == ""
