from decimal import Decimal
from defusedxml import ElementTree as ET

from report import build_report, event, note, retentions

CNPJ = "11222333000181"


def _nfse(iss_retention="1", description="Servico de contabilidade"):
    xml = f"""
    <NFSe>
      <infNFSe Id="NFS123">
        <nNFSe>15</nNFSe>
        <cStat>100</cStat>
        <emit><CNPJ>{CNPJ}</CNPJ><xNome>Empresa Teste</xNome></emit>
        <valores><vTotalRet>0.00</vTotalRet></valores>
        <DPS>
          <infDPS>
            <dhEmi>2026-03-10T10:00:00-03:00</dhEmi>
            <dCompet>2026-03-10</dCompet>
            <prest><CNPJ>{CNPJ}</CNPJ><xNome>Empresa Teste</xNome></prest>
            <toma><CNPJ>00000000000191</CNPJ><xNome>Tomador</xNome></toma>
            <serv><cServ><xDescServ>{description}</xDescServ></cServ></serv>
            <valores>
              <vServPrest><vServ>100.50</vServ></vServPrest>
              <trib>
                <tribMun><tpRetISSQN>{iss_retention}</tpRetISSQN></tribMun>
              </trib>
            </valores>
          </infDPS>
        </DPS>
      </infNFSe>
    </NFSe>
    """
    info = ET.fromstring(xml).find(".//{*}infNFSe")
    dps = info.find(".//{*}infDPS")
    return info, dps


def test_normal_note_classification():
    info, dps = _nfse()
    parsed = note(info, dps, "123")
    report = build_report(
        notes={"123": parsed},
        events={},
        cnpj=CNPJ,
        year=2026,
        month=3,
        complete=True,
        failures=0,
        nsu_start=0,
    )
    assert report["counts"]["NORMAL"] == 1
    assert report["totals"]["NORMAL"] == Decimal("100.50")
    assert report["rows"][0]["classification"] == "NORMAL"
    assert report["complete"] is True


def test_cancelled_event_classification():
    info, dps = _nfse()
    parsed = note(info, dps, "123")
    event_xml = ET.fromstring(
        """
        <evento>
          <infEvento>
            <chNFSe>123</chNFSe>
            <e101101/>
          </infEvento>
        </evento>
        """
    )
    assert event(event_xml, "") == ("123", "CANCELADA")
    report = build_report(
        notes={"123": parsed},
        events={"123": {"CANCELADA"}},
        cnpj=CNPJ,
        year=2026,
        month=3,
        complete=True,
        failures=0,
        nsu_start=0,
    )
    assert report["rows"][0]["classification"] == "CANCELADA"
    assert report["counts"]["NORMAL"] == 0


def test_iss_retention_flag():
    info, dps = _nfse(iss_retention="2")
    assert "ISS" in retentions(info, dps)
    parsed = note(info, dps, "123")
    assert "ISS" in parsed["retentions"]


def test_complete_requires_zero_failures():
    info, dps = _nfse()
    parsed = note(info, dps, "123")
    report = build_report(
        notes={"123": parsed},
        events={},
        cnpj=CNPJ,
        year=2026,
        month=3,
        complete=True,
        failures=2,
        nsu_start=0,
    )
    assert report["failures"] == 2
    assert report["complete"] is False
    assert report["counts"]["NORMAL"] == 1


def test_complete_requires_nsu_start_zero():
    report = build_report(
        notes={},
        events={},
        cnpj=CNPJ,
        year=2026,
        month=3,
        complete=True,
        failures=0,
        nsu_start=10,
    )
    assert report["complete"] is False
