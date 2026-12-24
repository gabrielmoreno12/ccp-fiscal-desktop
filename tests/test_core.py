from core import company_folder, valid_cnpj

CNPJ = "11222333000181"


def test_valid_cnpj():
    assert valid_cnpj(CNPJ)
    assert not valid_cnpj("11222333000180")
    assert not valid_cnpj("1122233300018")
    assert not valid_cnpj("00000000000000")
    assert not valid_cnpj("")


def test_company_folder_sanitizes_windows_names():
    assert company_folder("Empresa <Teste>", CNPJ) == f"Empresa Teste - {CNPJ}"
    assert company_folder("  ", CNPJ) == CNPJ
    assert company_folder(None, CNPJ) == CNPJ
    assert ":" not in company_folder("A:B/C", CNPJ)
