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
    """Grava o relatório CSV sem sobrescrever um arquivo existente."""
    if path.exists():
        raise FileExistsError(f"O arquivo de saída já existe: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    if not fieldnames:
        fieldnames = ["tipo", "status", "pendencias"]
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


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
