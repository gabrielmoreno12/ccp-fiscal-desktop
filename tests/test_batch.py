from batch import Control, execute

CNPJ_OK = "11222333000181"
CNPJ_FAIL = "04252011000110"


def _result(cnpj, complete, failures, rows=None):
    return {
        "cnpj": cnpj,
        "company": "Empresa Teste",
        "complete": complete,
        "failures": failures,
        "rows": rows if rows is not None else [{"number": "15"}],
        "imported": 0,
        "totals": {"NORMAL": 0},
    }


def test_batch_keeps_company_pending_when_failures_exist():
    events = []

    def run(cfg, emit, ask, control):
        if cfg["cnpj"] == CNPJ_FAIL:
            return _result(CNPJ_FAIL, complete=True, failures=1)
        return _result(CNPJ_OK, complete=True, failures=0)

    pending = execute({}, [CNPJ_OK, CNPJ_FAIL], Control(), events.append, run)
    statuses = {item[1]: item[2] for item in events if isinstance(item, tuple) and item[0] == "batch" and item[4]}
    assert pending == [CNPJ_FAIL]
    assert statuses[CNPJ_OK] == "Concluída"
    assert statuses[CNPJ_FAIL] == "Parcial — conferir"


def test_batch_completes_company_when_query_is_closed_without_failures():
    events = []

    def run(cfg, emit, ask, control):
        return _result(CNPJ_OK, complete=True, failures=0, rows=[])

    pending = execute({}, [CNPJ_OK], Control(), events.append, run)
    statuses = [item[2] for item in events if isinstance(item, tuple) and item[0] == "batch" and item[4]]
    assert pending == []
    assert statuses == ["Sem notas localizadas"]
