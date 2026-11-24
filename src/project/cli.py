"""Interface de linha de comando para a conferência mensal."""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import os
import sys
from datetime import datetime
from decimal import InvalidOperation
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from project import reconcile
from project.reconcile import ReportError, run_reconciliation, validate_configuration

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _run_demo(month: int, year: int) -> list[dict[str, str]]:
    """Executa a reconciliação com demonstrativo e históricos sintéticos."""
    environment = {
        "ZABBIX_API_URL": "https://zabbix.invalid/api_jsonrpc.php",
        "ZABBIX_API_TOKEN": "token-sintetico-demo",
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
    config = validate_configuration(environment)
    sample_hosts = json.loads(
        (DATA_DIR / "zabbix_hosts_sample.json").read_text(encoding="utf-8")
    )
    sample_text = (DATA_DIR / "demonstrativo_sample.txt").read_text(encoding="utf-8")

    class SamplePage:
        def extract_text(self, extraction_mode: str) -> str:
            if extraction_mode != "layout":
                raise ValueError("Modo de extração sintética inesperado")
            return sample_text

    class SampleReader:
        def __init__(self, _: Path) -> None:
            self.pages = [SamplePage()]

    item_keys = {
        "10001": {"printer.pages.total": "item-1"},
        "10002": {"printer.pages.bw": "item-2", "printer.pages.color": "item-3"},
    }
    timezone = ZoneInfo("America/Sao_Paulo")
    start = int(datetime(year, month, 1, tzinfo=timezone).timestamp())
    if month == 12:
        next_month = datetime(year + 1, 1, 1, tzinfo=timezone)
    else:
        next_month = datetime(year, month + 1, 1, tzinfo=timezone)
    end = int(next_month.timestamp()) - 1
    histories = {
        "item-1": [
            {"clock": str(start), "value": "100"},
            {"clock": str(end), "value": "110"},
        ],
        "item-2": [
            {"clock": str(start), "value": "1000"},
            {"clock": str(end), "value": "1010"},
        ],
        "item-3": [
            {"clock": str(start), "value": "500"},
            {"clock": str(end), "value": "520"},
        ],
    }

    def sample_rpc(
        _url: str, _token: str, _timeout: int, method: str, params: dict[str, object]
    ) -> object:
        if method == "hostgroup.get":
            return [{"groupid": "42"}]
        if method == "host.get":
            return sample_hosts
        if method == "item.get":
            hostid = str(params["hostids"][0])
            return [
                {"key_": key, "itemid": itemid}
                for key, itemid in item_keys[hostid].items()
            ]
        if method == "history.get":
            return histories[str(params["itemids"][0])]
        raise RuntimeError(f"Método sintético não suportado: {method}")

    with (
        patch.object(reconcile, "PdfReader", SampleReader),
        patch.object(reconcile, "_json_rpc", sample_rpc),
    ):
        return run_reconciliation(
            DATA_DIR / "Demonstrativo_exemplo.pdf", month, year, config
        )


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Carrega variáveis simples de um arquivo .env sem sobrescrever o ambiente."""
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if key:
            os.environ.setdefault(key, value)


def write_csv(path: Path, rows: list[dict[str, str]], month: int, year: int) -> None:
    """Grava a medição mensal em uma tabela com fórmulas de planilha."""
    if path.exists():
        raise FileExistsError(f"O arquivo de saída já existe: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output, delimiter=";")
        equipment_rows = [
            row for row in rows if not row.get("tipo", "").startswith("RESUMO")
        ]
        categories = [row for row in rows if row.get("tipo") == "RESUMO_CATEGORIA"]
        category_rates = {row["categoria"]: row["tarifa"] for row in categories}
        first_date = f"01/{month:02d}/{year % 100:02d}"
        last_day = calendar.monthrange(year, month)[1]
        last_date = f"{last_day:02d}/{month:02d}/{year % 100:02d}"
        writer.writerow(["Medição do Contrato de Outsourcing de Impressão"] + [""] * 17)
        writer.writerow([])
        writer.writerow(
            [
                "",
                "",
                "",
                "",
                "Empresa",
                "",
                "",
                "DTI",
                "",
                "",
                "Custo de Cópia",
                "Valor Variável",
                "",
                "Valor Fixo",
                "",
                "Valor Total",
                "",
                "Pendências",
            ]
        )
        writer.writerow(
            [
                "Setor",
                "Modelo",
                "Modelo DTI",
                "Numero de série",
                first_date,
                last_date,
                "Produção",
                first_date,
                last_date,
                "Produção",
                "",
                "Empresa",
                "DTI",
                "Empresa",
                "DTI",
                "Empresa",
                "DTI",
                "Pendencias",
            ]
        )

        def formula_sum(column: str, first_row: int, last_row: int) -> str:
            if first_row > last_row:
                return "=0"
            return "=" + "+".join(
                f"{column}{row_number}" for row_number in range(first_row, last_row + 1)
            )

        data_first_row = 5
        for index, row in enumerate(equipment_rows):
            sheet_row = data_first_row + index
            category = row.get("categoria", "")
            rate = category_rates.get(category, "")
            fixed = row.get("valor_fixo_programado", "")
            fixed_value = (
                fixed.replace(".", ",") if fixed else ("0,00" if category else "")
            )
            company_initial = row.get("leitura_inicial_pdf", "")
            company_final = row.get("leitura_final_pdf", "")
            dti_initial = row.get("leitura_inicial_zabbix", "")
            dti_final = row.get("leitura_final_zabbix", "")
            company_production = (
                f"=F{sheet_row}-E{sheet_row}"
                if company_initial and company_final
                else ""
            )
            dti_production = (
                f"=I{sheet_row}-H{sheet_row}" if dti_initial and dti_final else ""
            )
            rate_value = rate.replace(".", ",")
            company_variable = (
                f"=G{sheet_row}*K{sheet_row}" if company_production and rate else ""
            )
            dti_variable = (
                f"=J{sheet_row}*K{sheet_row}" if dti_production and rate else ""
            )
            fixed_company = fixed_value
            fixed_dti = f"=N{sheet_row}" if fixed_value else ""
            company_total = (
                f"=L{sheet_row}+N{sheet_row}"
                if company_variable and fixed_value
                else ""
            )
            dti_total = (
                f"=M{sheet_row}+O{sheet_row}" if dti_variable and fixed_value else ""
            )
            writer.writerow(
                [
                    row.get("setor", ""),
                    row.get("modelo_pdf", ""),
                    row.get("modelo_zabbix", ""),
                    row.get("numero_serie", ""),
                    company_initial,
                    company_final,
                    company_production,
                    dti_initial,
                    dti_final,
                    dti_production,
                    rate_value,
                    company_variable,
                    dti_variable,
                    fixed_company,
                    fixed_dti,
                    company_total,
                    dti_total,
                    row.get("pendencias", ""),
                ]
            )
        total_row = data_first_row + len(equipment_rows)
        writer.writerow(
            [
                "TOTAL",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                formula_sum("P", data_first_row, total_row - 1),
                formula_sum("Q", data_first_row, total_row - 1),
                "",
            ]
        )


def build_parser() -> argparse.ArgumentParser:
    """Cria o parser de argumentos da aplicação."""
    parser = argparse.ArgumentParser(
        description="Confere faturamento PDF com históricos do Zabbix."
    )
    parser.add_argument("-m", "--period", help="Mês de apuração no formato MM-YYYY.")
    parser.add_argument(
        "-i", "--pdf", type=Path, help="PDF de faturamento do fornecedor."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Arquivo CSV final (padrão: conferencia-MM-YYYY.csv).",
    )
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="Valida a configuração sem consultar o Zabbix.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Gera um relatório com demonstrativo e dados sintéticos, sem Zabbix ou .env.",
    )
    return parser


def _validate_period(value: str) -> tuple[int, int]:
    try:
        parsed = datetime.strptime(value, "%m-%Y")
    except ValueError as error:
        raise ValueError(
            "O período deve estar no formato MM-YYYY, com mês entre 01 e 12."
        ) from error
    if parsed.year < 1:
        raise ValueError("O ano do período deve ser maior que zero.")
    return parsed.month, parsed.year


def main(argv: list[str] | None = None) -> int:
    """Executa a CLI e retorna um código de saída compatível com shell."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.demo and args.pdf:
        parser.error("--demo utiliza dados sintéticos e não aceita --pdf")
    if args.demo and args.check_config:
        parser.error("--demo não pode ser combinado com --check-config")
    if not args.check_config and (not args.period or (not args.pdf and not args.demo)):
        parser.error(
            "informe --period e --pdf, ou --period e --demo, ou --check-config"
        )

    try:
        if args.check_config:
            _load_dotenv()
            validate_configuration(os.environ)
            print("Configuração válida.")
            return 0

        month, year = _validate_period(args.period)
        output_path = args.output or Path(f"conferencia-{month:02d}-{year}.csv")
        if args.demo:
            result_rows = _run_demo(month, year)
        else:
            _load_dotenv()
            config = validate_configuration(os.environ)
            result_rows = run_reconciliation(args.pdf, month, year, config)
        write_csv(output_path, result_rows, month, year)
        print(f"Relatório gerado: {output_path}")
        pending = sum(
            1
            for row in result_rows
            if row.get("status") in {"PENDENTE", "ANOMALIA", "DIVERGENTE"}
        )
        print(f"Linhas para análise: {pending}")
        return 0
    except (
        ValueError,
        FileNotFoundError,
        FileExistsError,
        ReportError,
        RuntimeError,
        TypeError,
        ZoneInfoNotFoundError,
        InvalidOperation,
    ) as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 2
