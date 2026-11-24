"""Interface de linha de comando para a conferência mensal."""

from __future__ import annotations

import argparse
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


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """Grava as tabelas de equipamentos, valores e limites sem sobrescrever."""
    if path.exists():
        raise FileExistsError(f"O arquivo de saída já existe: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output, delimiter=";")
        equipment_headers = [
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
        equipment_fields = [
            "setor",
            "modelo_pdf",
            "modelo_zabbix",
            "numero_serie",
            "leitura_inicial_pdf",
            "leitura_final_pdf",
            "producao_pdf",
            "leitura_inicial_zabbix",
            "horario_inicial_zabbix",
            "leitura_final_zabbix",
            "horario_final_zabbix",
            "producao_zabbix",
            "valor_variavel_pdf",
            "valor_variavel_calculado",
            "valor_fixo_pdf",
            "valor_fixo_programado",
            "valor_total_pdf",
            "valor_total_calculado",
            "pendencias",
        ]
        equipment_rows = [
            row for row in rows if not row.get("tipo", "").startswith("RESUMO")
        ]
        categories = [row for row in rows if row.get("tipo") == "RESUMO_CATEGORIA"]
        equipment_first_row = 2
        financial_header_row = len(equipment_rows) + 3
        pdf_total_row = financial_header_row + 1
        zabbix_total_row = financial_header_row + 2
        monthly_header_row = financial_header_row + 4
        category_rows = {
            row["categoria"]: monthly_header_row + index + 1
            for index, row in enumerate(categories)
        }

        def sum_formula(references: list[str]) -> str:
            return "=" + "+".join(references) if references else "=0"

        writer.writerow(equipment_headers)
        equipment_sheet_rows: list[int] = []
        monetary_fields = {
            "valor_variavel_pdf",
            "valor_fixo_pdf",
            "valor_fixo_programado",
            "valor_total_pdf",
        }
        for index, row in enumerate(equipment_rows):
            sheet_row = equipment_first_row + index
            equipment_sheet_rows.append(sheet_row)
            values = [row.get(field, "") for field in equipment_fields]
            for field_index, field in enumerate(equipment_fields):
                if field in monetary_fields:
                    values[field_index] = values[field_index].replace(".", ",")
            initial = values[7]
            final = values[9]
            category = row.get("categoria", "")
            production_formula = bool(initial and final and category in category_rows)
            if production_formula:
                values[11] = f"=J{sheet_row}-H{sheet_row}"
                rate_row = category_rows[category]
                values[13] = f"=L{sheet_row}*$E${rate_row}"
                values[17] = f"=N{sheet_row}+P{sheet_row}"
            writer.writerow(values)

        writer.writerow([])
        writer.writerow(
            [
                "Origem",
                "Valor variavel total",
                "Valor fixo total",
                "Valor total (variavel + fixo)",
            ]
        )
        pdf_variable_formula = sum_formula(
            [f"M{sheet_row}" for sheet_row in equipment_sheet_rows]
        )
        pdf_fixed_formula = sum_formula(
            [f"O{sheet_row}" for sheet_row in equipment_sheet_rows]
        )
        writer.writerow(
            [
                "PDF",
                pdf_variable_formula,
                pdf_fixed_formula,
                f"=B{pdf_total_row}+C{pdf_total_row}",
            ]
        )
        zabbix_variable_parts = [
            f"((B{category_rows[row['categoria']]}+C{category_rows[row['categoria']]}-ABS(B{category_rows[row['categoria']]}-C{category_rows[row['categoria']]}))/2)*E{category_rows[row['categoria']]}"
            for row in categories
        ]
        fixed_formula = sum_formula(
            [f"P{sheet_row}" for sheet_row in equipment_sheet_rows]
        )
        writer.writerow(
            [
                "Zabbix",
                sum_formula(zabbix_variable_parts),
                fixed_formula,
                f"=B{zabbix_total_row}+C{zabbix_total_row}",
            ]
        )

        writer.writerow([])
        writer.writerow(
            [
                "Categoria",
                "Consumo total do mês",
                "Limite mensal de contrato",
                "Volume excedente",
                "Tarifa",
                "Valor total do excedente",
                "Valor total do mês a pagar",
            ]
        )
        for row in categories:
            category = row["categoria"]
            sheet_row = category_rows[category]
            production_references = [
                f"L{equipment_first_row + index}"
                for index, equipment_row in enumerate(equipment_rows)
                if equipment_row.get("categoria") == category
                and equipment_row.get("leitura_inicial_zabbix")
                and equipment_row.get("leitura_final_zabbix")
            ]
            fixed_references = [
                f"P{equipment_first_row + index}"
                for index, equipment_row in enumerate(equipment_rows)
                if equipment_row.get("categoria") == category
                and equipment_row.get("valor_fixo_programado")
            ]
            writer.writerow(
                [
                    category,
                    sum_formula(production_references),
                    row.get("limite_mensal", ""),
                    f"=(B{sheet_row}-C{sheet_row}+ABS(B{sheet_row}-C{sheet_row}))/2",
                    row.get("tarifa", "").replace(".", ","),
                    f"=D{sheet_row}*E{sheet_row}",
                    f"=((B{sheet_row}+C{sheet_row}-ABS(B{sheet_row}-C{sheet_row}))/2)*E{sheet_row}+{sum_formula(fixed_references)[1:]}+F{sheet_row}",
                ]
            )
        if categories:
            monthly_total_row = monthly_header_row + len(categories) + 1
            category_sheet_rows = list(category_rows.values())
            writer.writerow(
                [
                    "TOTAL",
                    sum_formula([f"B{row}" for row in category_sheet_rows]),
                    sum_formula([f"C{row}" for row in category_sheet_rows]),
                    sum_formula([f"D{row}" for row in category_sheet_rows]),
                    "",
                    sum_formula([f"F{row}" for row in category_sheet_rows]),
                    f"=D{zabbix_total_row}+F{monthly_total_row}",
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
        write_csv(output_path, result_rows)
        print(f"Relatório gerado: {output_path}")
        pending = sum(1 for row in result_rows if row.get("status") != "CONFERIDO")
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
