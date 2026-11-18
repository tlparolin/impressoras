"""Interface de linha de comando para a conferência mensal."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from project.reconcile import ReportError, run_reconciliation, validate_configuration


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


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """Grava as tabelas de equipamentos, valores e limites sem sobrescrever."""
    if path.exists():
        raise FileExistsError(f"O arquivo de saída já existe: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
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
        writer.writerow(equipment_headers)
        for row in equipment_rows:
            writer.writerow([row.get(field, "") for field in equipment_fields])

        total = next((row for row in rows if row.get("tipo") == "RESUMO_TOTAL"), {})
        categories = [row for row in rows if row.get("tipo") == "RESUMO_CATEGORIA"]
        writer.writerow([])
        writer.writerow(
            [
                "Origem",
                "Valor variavel total",
                "Valor fixo total",
                "Valor total (variavel + fixo)",
            ]
        )
        writer.writerow(
            [
                "PDF",
                total.get("valor_variavel_pdf", ""),
                total.get("valor_fixo_pdf", ""),
                total.get("valor_total_pdf", ""),
            ]
        )
        writer.writerow(
            [
                "Zabbix",
                total.get("valor_variavel_base", ""),
                total.get("valor_fixo_programado", ""),
                _money(
                    Decimal(total.get("valor_variavel_base", "0"))
                    + Decimal(total.get("valor_fixo_programado", "0"))
                ),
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
            writer.writerow(
                [
                    row.get("categoria", ""),
                    row.get("consumo_total", ""),
                    row.get("limite_mensal", ""),
                    row.get("volume_excedente", ""),
                    row.get("tarifa", ""),
                    row.get("valor_excedente", ""),
                    _money(
                        Decimal(row.get("valor_total_base", "0"))
                        + Decimal(row.get("valor_excedente", "0"))
                    ),
                ]
            )
        if categories:
            total_excess = sum(
                (Decimal(row["valor_excedente"]) for row in categories), Decimal(0)
            )
            total_excess_volume = sum(
                (int(row["volume_excedente"]) for row in categories), 0
            )
            total_volume = sum((int(row["consumo_total"]) for row in categories), 0)
            total_limit = sum((int(row["limite_mensal"]) for row in categories), 0)
            total_base = sum(
                (Decimal(row["valor_total_base"]) for row in categories), Decimal(0)
            )
            writer.writerow(
                [
                    "TOTAL",
                    str(total_volume),
                    str(total_limit),
                    str(total_excess_volume),
                    "",
                    _money(total_excess),
                    _money(total_base + total_excess),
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
    if not args.check_config and (not args.period or not args.pdf):
        parser.error("informe --period e --pdf, ou utilize --check-config")

    _load_dotenv()
    try:
        config = validate_configuration(os.environ)
        if args.check_config:
            print("Configuração válida.")
            return 0

        month, year = _validate_period(args.period)
        output_path = args.output or Path(f"conferencia-{month:02d}-{year}.csv")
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
