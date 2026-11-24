"""Testes isolados da conferência, sem ler o .env nem chamar o Zabbix real."""

from __future__ import annotations

import csv
import io
import json
import os
import urllib.error
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Self
from zoneinfo import ZoneInfo

import pytest

from project import cli, reconcile

ROOT = Path(__file__).parents[1]
DATA = ROOT / "data"


def sample_environment() -> dict[str, str]:
    """Retorna configurações sintéticas para os testes."""
    return {
        "ZABBIX_API_URL": "https://zabbix.invalid/api_jsonrpc.php",
        "ZABBIX_API_TOKEN": "token-sintetico",
        "ZABBIX_HOST_GROUP": "Impressoras",
        "ZABBIX_ITEM_KEY_TOTAL_PAGES": "printer.pages.total",
        "ZABBIX_ITEM_KEY_BW_PAGES": "printer.pages.bw",
        "ZABBIX_ITEM_KEY_COLOR_PAGES": "printer.pages.color",
        "ZABBIX_REQUEST_TIMEOUT_SECONDS": "5",
        "TIMEZONE_APURACAO": "America/Sao_Paulo",
        "TARIFA_IMPRESSAO_PB": "0.03",
        "TARIFA_IMPRESSAO_COLOR": "0.15",
        "TARIFA_FIXA_EQUIPAMENTO_PB": "147.00",
        "TARIFA_FIXA_EQUIPAMENTO_COLOR": "89.00",
        "LIMITE_MENSAL_IMPRESSOES_PB": "15",
        "LIMITE_MENSAL_IMPRESSOES_COLOR": "10",
    }


@pytest.fixture
def config() -> reconcile.Configuration:
    return reconcile.validate_configuration(sample_environment())


def _time(day: int) -> str:
    return str(
        int(
            datetime(
                2026, 10, day, 12, tzinfo=ZoneInfo("America/Sao_Paulo")
            ).timestamp()
        )
    )


def _fake_pdf(monkeypatch: pytest.MonkeyPatch, text: str | None = None) -> None:
    sample = (
        (DATA / "demonstrativo_sample.txt").read_text(encoding="utf-8")
        if text is None
        else text
    )

    class FakePage:
        def extract_text(self, extraction_mode: str) -> str:
            assert extraction_mode == "layout"
            return sample

    class FakeReader:
        def __init__(self, _: Path) -> None:
            self.pages = [FakePage()]

    monkeypatch.setattr(reconcile, "PdfReader", FakeReader)


def _fake_api(
    monkeypatch: pytest.MonkeyPatch, hosts: list[dict[str, object]] | None = None
) -> None:
    sample_hosts = json.loads(
        (DATA / "zabbix_hosts_sample.json").read_text(encoding="utf-8")
    )
    by_host = {
        "10001": {"printer.pages.total": "item-1"},
        "10002": {"printer.pages.bw": "item-2", "printer.pages.color": "item-3"},
    }
    histories = {
        "item-1": [
            {"clock": _time(1), "value": "100"},
            {"clock": _time(31), "value": "110"},
        ],
        "item-2": [
            {"clock": _time(1), "value": "1000"},
            {"clock": _time(31), "value": "1010"},
        ],
        "item-3": [
            {"clock": _time(1), "value": "500"},
            {"clock": _time(31), "value": "520"},
        ],
    }

    def rpc(
        url: str, token: str, timeout: int, method: str, params: dict[str, object]
    ) -> object:
        assert url.endswith("api_jsonrpc.php")
        assert token == "token-sintetico"
        assert timeout == 5
        if method == "hostgroup.get":
            assert params["filter"] == {"name": ["Impressoras"]}
            return [{"groupid": "42"}]
        if method == "host.get":
            assert params["groupids"] == ["42"]
            return sample_hosts if hosts is None else hosts
        if method == "item.get":
            return [
                {"key_": key, "itemid": value}
                for key, value in by_host[str(params["hostids"][0])].items()
            ]
        if method == "history.get":
            assert params["time_from"] < params["time_till"]
            return histories[str(params["itemids"][0])]
        raise AssertionError(f"Método inesperado: {method}")

    monkeypatch.setattr(reconcile, "_json_rpc", rpc)


def test_validate_configuration_accepts_synthetic_environment() -> None:
    config = reconcile.validate_configuration(sample_environment())
    assert config.rate_pb == Decimal("0.03")
    assert config.timezone.key == "America/Sao_Paulo"
    assert config.host_group == "Impressoras"


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("ZABBIX_API_URL", "", "ZABBIX_API_URL"),
        ("ZABBIX_HOST_GROUP", "", "ZABBIX_HOST_GROUP"),
        ("TIMEZONE_APURACAO", "Timezone/Fake", "identificador IANA"),
        ("LIMITE_MENSAL_IMPRESSOES_PB", "abc", "inteiro válido"),
        ("TARIFA_IMPRESSAO_PB", "abc", "valor monetário inválido"),
        ("ZABBIX_REQUEST_TIMEOUT_SECONDS", "0", "maior que zero"),
        ("TARIFA_IMPRESSAO_COLOR", "-1", "não podem ser negativas"),
    ],
)
def test_validate_configuration_rejects_invalid_values(
    key: str, value: str, message: str
) -> None:
    environment = sample_environment()
    environment[key] = value
    with pytest.raises(ValueError, match=message):
        reconcile.validate_configuration(environment)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1.271,94", Decimal("1271.94")), ("0.03", Decimal("0.03")), ("-", Decimal(0))],
)
def test_decimal_parses_brazilian_and_dot_formats(
    value: str, expected: Decimal
) -> None:
    assert reconcile._decimal(value, "valor") == expected


def test_dotenv_loader_uses_synthetic_file_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comentario\nFAKE_URL=https://example.invalid\nEMPTY=\n", encoding="utf-8"
    )
    monkeypatch.delenv("FAKE_URL", raising=False)
    cli._load_dotenv(env_file)
    assert os.environ["FAKE_URL"] == "https://example.invalid"


def test_json_rpc_sends_bearer_header_and_reports_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse(io.BytesIO):
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_: object) -> None:
            self.close()

    def success(request: object, timeout: int) -> FakeResponse:
        assert timeout == 5
        assert request.get_header("Authorization") == "Bearer token-sintetico"
        return FakeResponse(b'{"jsonrpc":"2.0","result":[{"hostid":"10001"}]}')

    monkeypatch.setattr(reconcile.urllib.request, "urlopen", success)
    assert reconcile._json_rpc(
        "https://zabbix.invalid", "token-sintetico", 5, "host.get", {}
    ) == [{"hostid": "10001"}]

    monkeypatch.setattr(
        reconcile.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(
            b'{"error":{"message":"falha simulada"}}'
        ),
    )
    with pytest.raises(RuntimeError, match="falha simulada"):
        reconcile._json_rpc(
            "https://zabbix.invalid", "token-sintetico", 5, "host.get", {}
        )

    monkeypatch.setattr(
        reconcile.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            urllib.error.URLError("offline")
        ),
    )
    with pytest.raises(RuntimeError, match="Falha na comunicação"):
        reconcile._json_rpc(
            "https://zabbix.invalid", "token-sintetico", 5, "host.get", {}
        )


def test_extract_invoice_reads_rows_and_keeps_unparsed_equipment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_pdf(
        monkeypatch,
        "Cliente DSAA HP M428FDW TESTE123-PB 1 5 4 R$ 0,03 R$ 0,12 R$ 147,00 R$ 147,12\n"
        "Cliente DSAA HP M428FDW 1 5 4 R$ 0,03 R$ 0,12 R$ 147,00 R$ 147,12",
    )
    path = tmp_path / "invoice.pdf"
    path.touch()
    entries, pending = reconcile.extract_invoice(path)
    assert len(entries) == 1
    assert entries[0].serial == "TESTE123"
    assert entries[0].category == "PB"
    assert entries[0].total == Decimal("147.12")
    assert pending[0].startswith("Linha sem categoria PB/COLOR")


def test_normalize_department_removes_university_prefix() -> None:
    assert (
        reconcile._normalize_department(
            "UNIVERSIDADE ESTADUAL PAULISTA JULIO DE MESQUITA - Faculdade de Engenharia"
        )
        == "Faculdade de Engenharia"
    )
    assert (
        reconcile._normalize_department(
            "Universidade Estadual Paulista - Faculdade de Engenharia"
        )
        == "Universidade Estadual Paulista - Faculdade de Engenharia"
    )


def test_extract_invoice_rejects_missing_and_empty_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(FileNotFoundError):
        reconcile.extract_invoice(tmp_path / "missing.pdf")

    _fake_pdf(monkeypatch, "")
    empty = tmp_path / "empty.pdf"
    empty.touch()
    with pytest.raises(reconcile.ReportError, match="não contém texto"):
        reconcile.extract_invoice(empty)

    _fake_pdf(monkeypatch, "Relatório sem linhas de impressora")
    with pytest.raises(reconcile.ReportError, match="Nenhuma linha"):
        reconcile.extract_invoice(empty)


def test_period_epoch_uses_configured_timezone_and_month_end(
    config: reconcile.Configuration,
) -> None:
    start, end = reconcile._period_epoch(10, 2026, config.timezone)
    assert (
        datetime.fromtimestamp(start, config.timezone).isoformat()
        == "2026-10-01T00:00:00-03:00"
    )
    assert (
        datetime.fromtimestamp(end, config.timezone).isoformat()
        == "2026-10-31T23:59:59-03:00"
    )


def test_run_reconciliation_compares_pdf_to_zabbix_and_summarizes(
    config: reconcile.Configuration, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_pdf(monkeypatch)
    _fake_api(monkeypatch)
    pdf = tmp_path / "input.pdf"
    pdf.touch()
    rows = reconcile.run_reconciliation(pdf, 10, 2026, config)
    equipment = [row for row in rows if row["tipo"] == "EQUIPAMENTO"]
    summaries = [row for row in rows if row["tipo"].startswith("RESUMO")]
    assert [row["status"] for row in equipment] == [
        "CONFERIDO",
        "CONFERIDO",
        "CONFERIDO",
    ]
    assert [row["valor_fixo_programado"] for row in equipment] == [
        "147.00",
        "",
        "89.00",
    ]
    assert [row["valor_total_calculado"] for row in equipment] == [
        "147.30",
        "0.30",
        "92.00",
    ]
    assert equipment[0]["horario_inicial_zabbix"].startswith("2026-10-01")
    assert summaries[0]["volume_dentro_limite"] == "15"
    assert summaries[0]["volume_excedente"] == "5"
    assert summaries[-1]["valor_total_calculado"] == "239.60"
    assert summaries[-1]["valor_variavel_base"] == "1.95"
    assert summaries[-1]["valor_fixo_programado"] == "236.00"


def test_run_reconciliation_reports_missing_host_and_history(
    config: reconcile.Configuration, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_pdf(monkeypatch)
    _fake_api(monkeypatch, hosts=[])
    pdf = tmp_path / "input.pdf"
    pdf.touch()
    rows = reconcile.run_reconciliation(pdf, 10, 2026, config)
    assert all(row["status"] == "PENDENTE" for row in rows[:3])
    assert "não localizado" in rows[0]["pendencias"]
    assert rows[-1]["status"] == "PENDENTE"


def test_hosts_rejects_unknown_group(
    config: reconcile.Configuration, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unknown_group(*_args: object, **_kwargs: object) -> object:
        return []

    monkeypatch.setattr(reconcile, "_json_rpc", unknown_group)
    with pytest.raises(RuntimeError, match="Grupo de hosts não encontrado"):
        reconcile._hosts(config)


def test_run_reconciliation_flags_duplicate_serial(
    config: reconcile.Configuration, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_pdf(monkeypatch)
    duplicate_hosts = json.loads(
        (DATA / "zabbix_hosts_sample.json").read_text(encoding="utf-8")
    )
    duplicate_hosts.append(
        {
            "hostid": "10003",
            "inventory": {"serialno_a": "TESTE123", "type_full": "M428FDW"},
        }
    )
    _fake_api(monkeypatch, hosts=duplicate_hosts)
    pdf = tmp_path / "input.pdf"
    pdf.touch()
    rows = reconcile.run_reconciliation(pdf, 10, 2026, config)
    assert "duplicado no Zabbix" in rows[0]["pendencias"]
    assert any(row["tipo"] == "PENDENCIA_ZABBIX" for row in rows)


def test_run_reconciliation_marks_negative_counter_and_host_without_serial(
    config: reconcile.Configuration,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _fake_pdf(monkeypatch)
    hosts = json.loads((DATA / "zabbix_hosts_sample.json").read_text(encoding="utf-8"))
    hosts.append(
        {"hostid": "10003", "inventory": {"serialno_a": "", "type_full": "M408"}}
    )
    hosts.append(
        {
            "hostid": "10004",
            "inventory": {"serialno_a": "EXTRA111", "type_full": "M428FDW"},
        }
    )
    _fake_api(monkeypatch, hosts=hosts)
    original_history = reconcile._history

    def history_with_negative(
        config: reconcile.Configuration, itemid: str, begin: int, end: int
    ) -> list[dict[str, str]]:
        if itemid == "item-1":
            return [
                {"clock": _time(1), "value": "110"},
                {"clock": _time(31), "value": "100"},
            ]
        return original_history(config, itemid, begin, end)

    monkeypatch.setattr(reconcile, "_history", history_with_negative)
    pdf = tmp_path / "input.pdf"
    pdf.touch()
    rows = reconcile.run_reconciliation(pdf, 10, 2026, config)
    assert rows[0]["status"] == "ANOMALIA"
    assert "Consumo negativo" in rows[0]["pendencias"]
    assert any("sem número de série" in row["pendencias"] for row in rows)
    assert any("ausente no faturamento" in row["pendencias"] for row in rows)


def test_write_csv_creates_three_ordered_tables_and_refuses_overwrite(
    tmp_path: Path,
) -> None:
    output = tmp_path / "nested" / "report.csv"
    cli.write_csv(
        output,
        [
            {
                "tipo": "EQUIPAMENTO",
                "setor": "Faculdade",
                "modelo_pdf": "Modelo A",
                "numero_serie": "SERIAL1",
                "categoria": "PB",
                "leitura_inicial_zabbix": "100",
                "leitura_final_zabbix": "110",
                "valor_variavel_pdf": "0.30",
                "valor_variavel_calculado": "0.30",
                "valor_fixo_pdf": "147.00",
                "valor_fixo_programado": "147.00",
                "valor_total_pdf": "147.30",
                "valor_total_calculado": "147.30",
                "pendencias": "",
            },
            {
                "tipo": "RESUMO_CATEGORIA",
                "categoria": "PB",
                "consumo_total": "20",
                "limite_mensal": "15",
                "volume_excedente": "5",
                "tarifa": "0.03",
                "valor_excedente": "0.15",
                "valor_total_base": "147.45",
            },
            {
                "tipo": "RESUMO_CATEGORIA",
                "categoria": "COLOR",
                "consumo_total": "0",
                "limite_mensal": "10",
                "volume_excedente": "0",
                "tarifa": "0.15",
                "valor_excedente": "0.00",
                "valor_total_base": "0.00",
            },
            {
                "tipo": "RESUMO_TOTAL",
                "valor_variavel_pdf": "0.30",
                "valor_fixo_pdf": "147.00",
                "valor_total_pdf": "147.30",
                "valor_variavel_base": "0.45",
                "valor_fixo_programado": "147.00",
            },
        ],
    )
    with output.open(encoding="utf-8-sig", newline="") as source:
        content = list(csv.reader(source, delimiter=";"))
    assert content[0] == [
        "Setor",
        "Modelo pdf",
        "Modelo zabbix",
        "Numero de série",
        "Leitura inicial pdf",
        "Leitura final pdf",
        "Produção pdf",
        "Leitura inicial zabbix",
        "Horario inicial zabbix",
        "Leitura final zabbix",
        "Horario final zabbix",
        "Produção zabbix",
        "Valor variavel pdf",
        "Valor variavel calculado",
        "Valor fixo pdf",
        "Valor fixo programado",
        "Valor total pdf",
        "Valor total calculado",
        "Pendencias",
    ]
    assert content[1][0:4] == ["Faculdade", "Modelo A", "", "SERIAL1"]
    assert content[2] == []
    assert content[3][0] == "Origem"
    assert content[1][11] == "=J2-H2"
    assert content[1][12] == "0,30"
    assert content[1][13].startswith("=L2*$E$")
    assert content[1][14:17] == ["147,00", "147,00", "147,30"]
    assert content[1][17] == "=N2+P2"
    assert content[4] == ["PDF", "=M2", "=O2", "=B5+C5"]
    assert content[5] == [
        "Zabbix",
        "=((B9+C9-ABS(B9-C9))/2)*E9+((B10+C10-ABS(B10-C10))/2)*E10",
        "=P2",
        "=B6+C6",
    ]
    assert content[7][0] == "Categoria"
    assert content[8][0] == "PB"
    assert content[8][1] == "=L2"
    assert content[8][3] == "=(B9-C9+ABS(B9-C9))/2"
    assert content[8][4] == "0,03"
    assert content[8][5] == "=D9*E9"
    assert content[8][-1] == "=((B9+C9-ABS(B9-C9))/2)*E9+P2+F9"
    assert content[10][0] == "TOTAL"
    assert content[10][-1] == "=D6+F11"
    raw_csv = output.read_text(encoding="utf-8-sig")
    assert '"=MIN(' not in raw_csv
    assert '"=MAX(' not in raw_csv
    assert "'=((B9" not in raw_csv
    with pytest.raises(FileExistsError):
        cli.write_csv(output, [])


def test_cli_validates_period_and_writes_csv(
    config: reconcile.Configuration,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    environment = sample_environment()
    for key, value in environment.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setattr(
        cli,
        "run_reconciliation",
        lambda *_: [{"tipo": "RESUMO", "status": "CONFERIDO"}],
    )
    output = tmp_path / "conferencia.csv"
    assert (
        cli.main(
            ["--period", "10-2026", "--pdf", "invoice.pdf", "--output", str(output)]
        )
        == 0
    )
    assert output.exists()
    assert "Relatório gerado" in capsys.readouterr().out
    with pytest.raises(ValueError, match="formato MM-YYYY"):
        cli._validate_period("13-2026")


def test_demo_cli_generates_report_without_environment_or_network(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        cli,
        "_load_dotenv",
        lambda: (_ for _ in ()).throw(AssertionError(".env não deve ser lido")),
    )
    output = tmp_path / "demo.csv"
    assert cli.main(["--period", "10-2026", "--demo", "--output", str(output)]) == 0
    assert "Relatório gerado" in capsys.readouterr().out
    with output.open(encoding="utf-8-sig", newline="") as source:
        content = list(csv.reader(source, delimiter=";"))
    assert content[1][3] == "TESTE123"
    assert content[1][13].startswith("=L2*$E$")
    assert content[1][17] == "=N2+P2"


def test_cli_check_config_and_error_paths(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for key, value in sample_environment().items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    assert cli.main(["--check-config"]) == 0
    assert "Configuração válida" in capsys.readouterr().out
    monkeypatch.delenv("ZABBIX_API_TOKEN")
    assert cli.main(["--check-config"]) == 2
    assert "ZABBIX_API_TOKEN" in capsys.readouterr().err
