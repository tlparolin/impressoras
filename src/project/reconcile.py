"""Leitura do demonstrativo, consulta do Zabbix e comparação dos valores."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pypdf import PdfReader


class ReportError(ValueError):
    """Sinaliza PDF inválido ou demonstrativo incompatível com o leiaute esperado."""


@dataclass(frozen=True)
class Configuration:
    """Valores operacionais validados para uma execução."""

    api_url: str
    token: str
    host_group: str
    total_key: str
    bw_key: str
    color_key: str
    timeout: int
    timezone: ZoneInfo
    rate_pb: Decimal
    rate_color: Decimal
    fixed_pb: Decimal
    fixed_color: Decimal
    limit_pb: int
    limit_color: int


@dataclass(frozen=True)
class InvoiceLine:
    """Linha faturada relativa a um contador do equipamento."""

    department: str
    model: str
    serial: str
    category: str
    initial: int
    final: int
    production: int
    rate: Decimal
    variable: Decimal
    fixed: Decimal
    total: Decimal
    source_line: str


def _decimal(value: str, name: str) -> Decimal:
    normalized = value.replace("R$", "").replace(" ", "")
    if "," in normalized:
        normalized = normalized.replace(".", "").replace(",", ".")
    if normalized in {"", "-"}:
        return Decimal(0)
    try:
        return Decimal(normalized)
    except InvalidOperation as error:
        raise ValueError(
            f"Configuração ou valor monetário inválido em {name}: {value}"
        ) from error


def _money(value: Decimal) -> str:
    """Formata moeda em ponto decimal para CSV previsível."""
    return f"{value:.2f}"


def validate_configuration(environment: Any) -> Configuration:
    """Valida as configurações necessárias para uma consulta e conferência."""

    def required(name: str) -> str:
        value = environment.get(name, "").strip()
        if not value:
            raise ValueError(f"Variável obrigatória ausente: {name}")
        return value

    try:
        timezone = ZoneInfo(required("TIMEZONE_APURACAO"))
    except Exception as error:
        if isinstance(error, ValueError) and str(error).startswith(
            "Variável obrigatória"
        ):
            raise
        raise ValueError(
            "TIMEZONE_APURACAO deve conter um identificador IANA válido."
        ) from error

    def integer(name: str) -> int:
        try:
            value = int(required(name))
        except ValueError as error:
            raise ValueError(f"{name} deve ser um inteiro válido.") from error
        if value < 0:
            raise ValueError(f"{name} não pode ser negativo.")
        return value

    config = Configuration(
        api_url=required("ZABBIX_API_URL"),
        token=required("ZABBIX_API_TOKEN"),
        host_group=required("ZABBIX_HOST_GROUP"),
        total_key=required("ZABBIX_ITEM_KEY_TOTAL_PAGES"),
        bw_key=required("ZABBIX_ITEM_KEY_BW_PAGES"),
        color_key=required("ZABBIX_ITEM_KEY_COLOR_PAGES"),
        timeout=integer("ZABBIX_REQUEST_TIMEOUT_SECONDS"),
        timezone=timezone,
        rate_pb=_decimal(required("TARIFA_IMPRESSAO_PB"), "TARIFA_IMPRESSAO_PB"),
        rate_color=_decimal(
            required("TARIFA_IMPRESSAO_COLOR"), "TARIFA_IMPRESSAO_COLOR"
        ),
        fixed_pb=_decimal(
            required("TARIFA_FIXA_EQUIPAMENTO_PB"), "TARIFA_FIXA_EQUIPAMENTO_PB"
        ),
        fixed_color=_decimal(
            required("TARIFA_FIXA_EQUIPAMENTO_COLOR"), "TARIFA_FIXA_EQUIPAMENTO_COLOR"
        ),
        limit_pb=integer("LIMITE_MENSAL_IMPRESSOES_PB"),
        limit_color=integer("LIMITE_MENSAL_IMPRESSOES_COLOR"),
    )
    if config.timeout == 0:
        raise ValueError("ZABBIX_REQUEST_TIMEOUT_SECONDS deve ser maior que zero.")
    if any(
        rate < 0
        for rate in (
            config.rate_pb,
            config.rate_color,
            config.fixed_pb,
            config.fixed_color,
        )
    ):
        raise ValueError("Tarifas não podem ser negativas.")
    return config


_ROW_PATTERN = re.compile(
    r"(?P<department>.*?)\s+(?P<brand>[A-Z][A-Z0-9-]*)\s+(?P<model>\S+)\s+"
    r"(?P<serial>\S+)\s+(?P<initial>\d+)\s+(?P<final>\d+)\s+(?P<production>\d+)\s+"
    r"R\$\s*(?P<rate>[\d.,-]+)\s+R\$\s*(?P<variable>[\d.,-]+)\s+"
    r"R\$\s*(?P<fixed>[\d.,-]+)\s+R\$\s*(?P<total>[\d.,-]+)\s*$"
)


def extract_invoice(path: Path) -> tuple[list[InvoiceLine], list[str]]:
    """Extrai linhas tabulares do PDF, preservando linhas de equipamento não interpretadas."""
    if not path.exists():
        raise FileNotFoundError(f"Arquivo PDF não encontrado: {path}")
    try:
        reader = PdfReader(path)
        text = "\n".join(
            page.extract_text(extraction_mode="layout") or "" for page in reader.pages
        )
    except Exception as error:
        raise ReportError(f"Não foi possível ler o PDF: {error}") from error
    if not text.strip():
        raise ReportError(
            "O PDF não contém texto extraível; é necessário OCR para este arquivo."
        )

    entries: list[InvoiceLine] = []
    pending: list[str] = []
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        line = re.sub(r"-(?=R\$)", "- ", line)
        line = re.sub(r"(?<=\d)R\$", " R$", line)
        if not line:
            continue
        match = _ROW_PATTERN.match(line)
        if match:
            values = match.groupdict()
            serial = values["serial"]
            suffix = re.search(r"-(PB|COLOR)$", serial, flags=re.IGNORECASE)
            if suffix is None:
                pending.append(f"Linha sem categoria PB/COLOR: {line}")
                continue
            entries.append(
                InvoiceLine(
                    department=values["department"].strip(),
                    model=values["model"],
                    serial=re.sub(r"-(PB|COLOR)$", "", serial, flags=re.IGNORECASE),
                    category=suffix.group(1).upper(),
                    initial=int(values["initial"]),
                    final=int(values["final"]),
                    production=int(values["production"]),
                    rate=_decimal(values["rate"], "PDF tarifa"),
                    variable=_decimal(values["variable"], "PDF variável"),
                    fixed=_decimal(values["fixed"], "PDF fixo"),
                    total=_decimal(values["total"], "PDF total"),
                    source_line=line,
                )
            )
        elif re.search(r"\d+\s+\d+\s+\d+\s+R\$", line):
            pending.append(f"Linha de equipamento ausente ou não interpretada: {line}")
    if not entries:
        raise ReportError(
            "Nenhuma linha de equipamento reconhecida no demonstrativo PDF."
        )
    return entries, pending


def _json_rpc(
    url: str, token: str, timeout: int, method: str, params: dict[str, Any]
) -> Any:
    payload = json.dumps(
        {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    ).encode()
    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json-rpc",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Falha na comunicação com a API do Zabbix: {error}"
        ) from error
    if "error" in data:
        details = data["error"]
        raise RuntimeError(
            f"Erro da API do Zabbix: {details.get('message', 'erro sem descrição')}"
        )
    if "result" not in data:
        raise RuntimeError("Resposta da API do Zabbix sem campo 'result'.")
    return data["result"]


def _hosts(config: Configuration) -> list[dict[str, Any]]:
    groups = _json_rpc(
        config.api_url,
        config.token,
        config.timeout,
        "hostgroup.get",
        {"output": ["groupid"], "filter": {"name": [config.host_group]}},
    )
    if not isinstance(groups, list):
        raise TypeError("hostgroup.get retornou formato inválido.")
    group_ids = [
        str(group["groupid"])
        for group in groups
        if isinstance(group, dict) and "groupid" in group
    ]
    if not group_ids:
        raise RuntimeError(
            f"Grupo de hosts não encontrado no Zabbix: {config.host_group}"
        )
    result = _json_rpc(
        config.api_url,
        config.token,
        config.timeout,
        "host.get",
        {
            "output": ["hostid", "host"],
            "groupids": group_ids,
            "selectInventory": ["serialno_a", "type_full"],
        },
    )
    if not isinstance(result, list):
        raise TypeError("host.get retornou formato inválido.")
    hosts: list[dict[str, Any]] = []
    for host in result:
        if not isinstance(host, dict):
            raise TypeError("host.get retornou um host que não é objeto JSON.")
        inventory = host.get("inventory") or {}
        if not isinstance(inventory, dict):
            raise TypeError("host.get retornou inventário em formato inválido.")
        hosts.append({**host, "inventory": inventory})
    return hosts


def _items(config: Configuration, hostid: str) -> dict[str, str]:
    result = _json_rpc(
        config.api_url,
        config.token,
        config.timeout,
        "item.get",
        {"output": ["itemid", "key_", "value_type"], "hostids": [hostid]},
    )
    if not isinstance(result, list):
        raise TypeError(f"item.get retornou formato inválido para host {hostid}.")
    if any(not isinstance(item, dict) for item in result):
        raise TypeError(
            f"item.get retornou item em formato inválido para host {hostid}."
        )
    return {
        str(item["key_"]): str(item["itemid"])
        for item in result
        if "key_" in item and "itemid" in item
    }


def _history(
    config: Configuration, itemid: str, begin: int, end: int
) -> list[dict[str, str]]:
    result = _json_rpc(
        config.api_url,
        config.token,
        config.timeout,
        "history.get",
        {
            "output": "extend",
            "history": 3,
            "itemids": [itemid],
            "time_from": begin,
            "time_till": end,
            "sortfield": ["clock", "ns"],
            "sortorder": "ASC",
            "limit": 50000,
        },
    )
    if not isinstance(result, list):
        raise TypeError(f"history.get retornou formato inválido para item {itemid}.")
    if any(not isinstance(row, dict) for row in result):
        raise TypeError(
            f"history.get retornou leitura em formato inválido para item {itemid}."
        )
    return result


def _period_epoch(month: int, year: int, timezone: ZoneInfo) -> tuple[int, int]:
    start = datetime.combine(date(year, month, 1), time.min, tzinfo=timezone)
    next_month = date(year + (month == 12), month % 12 + 1, 1)
    end = datetime.combine(next_month, time.min, tzinfo=timezone) - timedelta(seconds=1)
    return int(start.timestamp()), int(end.timestamp())


def _readings(
    config: Configuration, itemid: str, begin: int, end: int
) -> tuple[dict[str, str] | None, dict[str, str] | None]:
    rows = _history(config, itemid, begin, end)
    valid: list[dict[str, str]] = []
    for row in rows:
        if "clock" not in row or "value" not in row:
            raise RuntimeError(f"Registro de histórico inválido para item {itemid}.")
        int(row["clock"])
        int(row["value"])
        valid.append(row)
    if not valid:
        return None, None
    return valid[0], valid[-1]


def _fmt_time(value: dict[str, str] | None, timezone: ZoneInfo) -> str:
    if value is None:
        return ""
    return datetime.fromtimestamp(int(value["clock"]), timezone).isoformat(
        timespec="seconds"
    )


def _normalize_serial(value: str) -> str:
    return re.sub(r"\s+", "", value).upper()


def _normalize_department(value: str) -> str:
    """Remove do setor o nome institucional completo quando presente."""
    return re.sub(
        r"^\s*universidade estadual paulista\s+julio\s+de\s+mesquita\b\s*[-–—:|]*\s*",
        "",
        value,
        flags=re.IGNORECASE,
    ).strip()


def _reconcile_line(
    line: InvoiceLine,
    host: dict[str, Any] | None,
    itemids: dict[str, str] | None,
    config: Configuration,
    begin: int,
    end: int,
    combined_color: bool,
) -> dict[str, str]:
    category_key = (
        config.color_key
        if line.category == "COLOR"
        else config.bw_key
        if combined_color
        else config.total_key
    )
    rate = config.rate_color if line.category == "COLOR" else config.rate_pb
    issues: list[str] = []
    start_reading = end_reading = None
    calculated: int | None = None
    calculated_variable: Decimal | None = None
    if host is None:
        issues.append("Número de série não localizado no Zabbix")
    elif itemids is None or category_key not in itemids:
        issues.append(f"Item Zabbix ausente: {category_key}")
    else:
        start_reading, end_reading = _readings(
            config, itemids[category_key], begin, end
        )
        if start_reading is None or end_reading is None:
            issues.append("Histórico insuficiente no período")
        else:
            calculated = int(end_reading["value"]) - int(start_reading["value"])
            if calculated < 0:
                issues.append("Consumo negativo no Zabbix")
            calculated_variable = Decimal(calculated) * rate
            if calculated != line.production:
                issues.append(
                    f"Produção divergente (PDF {line.production}, Zabbix {calculated})"
                )
    if line.final - line.initial != line.production:
        issues.append("Produção do PDF difere da diferença dos contadores")
    if line.variable != Decimal(line.production) * line.rate:
        issues.append("Valor variável do PDF difere de produção × tarifa")
    status = (
        "PENDENTE"
        if host is None or start_reading is None
        else "DIVERGENTE"
        if issues
        else "CONFERIDO"
    )
    if any("negativo" in issue.lower() for issue in issues):
        status = "ANOMALIA"
    return {
        "tipo": "EQUIPAMENTO",
        "status": status,
        "numero_serie": line.serial,
        "modelo_pdf": line.model,
        "modelo_zabbix": str(host.get("inventory", {}).get("type_full", ""))
        if host
        else "",
        "setor": _normalize_department(line.department),
        "categoria": line.category,
        "contador_zabbix": category_key,
        "leitura_inicial_pdf": str(line.initial),
        "leitura_final_pdf": str(line.final),
        "producao_pdf": str(line.production),
        "leitura_inicial_zabbix": start_reading["value"] if start_reading else "",
        "horario_inicial_zabbix": _fmt_time(start_reading, config.timezone),
        "leitura_final_zabbix": end_reading["value"] if end_reading else "",
        "horario_final_zabbix": _fmt_time(end_reading, config.timezone),
        "producao_zabbix": str(calculated) if calculated is not None else "",
        "valor_variavel_pdf": _money(line.variable),
        "valor_variavel_calculado": _money(calculated_variable)
        if calculated_variable is not None
        else "",
        "valor_fixo_pdf": _money(line.fixed),
        "valor_fixo_programado": _money(
            config.fixed_color if line.category == "COLOR" else config.fixed_pb
        ),
        "valor_total_pdf": _money(line.total),
        "valor_total_calculado": _money(
            (calculated_variable or Decimal(0))
            + (config.fixed_color if line.category == "COLOR" else config.fixed_pb)
        ),
        "pendencias": " | ".join(issues),
    }


def run_reconciliation(
    pdf_path: Path, month: int, year: int, config: Configuration
) -> list[dict[str, str]]:
    """Compara todas as linhas do PDF com hosts e históricos do Zabbix."""
    invoice, parse_issues = extract_invoice(pdf_path)
    hosts = _hosts(config)
    serial_counts = Counter(
        _normalize_serial(str(host.get("inventory", {}).get("serialno_a", "")))
        for host in hosts
        if host.get("inventory", {}).get("serialno_a")
    )
    hosts_by_serial = {
        _normalize_serial(str(host["inventory"]["serialno_a"])): host
        for host in hosts
        if host.get("inventory", {}).get("serialno_a")
        and serial_counts[_normalize_serial(str(host["inventory"]["serialno_a"]))] == 1
    }
    duplicate_zabbix = {serial for serial, count in serial_counts.items() if count > 1}
    invoice_counts = Counter(
        (_normalize_serial(line.serial), line.category) for line in invoice
    )
    duplicate_pdf = {key for key, count in invoice_counts.items() if count > 1}
    device_categories: dict[str, set[str]] = defaultdict(set)
    for line in invoice:
        device_categories[_normalize_serial(line.serial)].add(line.category)

    item_cache: dict[str, dict[str, str]] = {}
    fixed_charge_serials: set[str] = set()
    begin, end = _period_epoch(month, year, config.timezone)
    rows: list[dict[str, str]] = []
    for line in invoice:
        serial = _normalize_serial(line.serial)
        host = hosts_by_serial.get(serial)
        host_items = None
        if host is not None:
            hostid = str(host.get("hostid", ""))
            if hostid not in item_cache:
                item_cache[hostid] = _items(config, hostid)
            host_items = item_cache[hostid]
        duplicate_note = (
            "Número de série duplicado no Zabbix" if serial in duplicate_zabbix else ""
        )
        if (serial, line.category) in duplicate_pdf:
            duplicate_note = (
                f"{duplicate_note} | Número de série/categoria duplicado no PDF".strip(
                    " |"
                )
            )
        result = _reconcile_line(
            line,
            host,
            host_items,
            config,
            begin,
            end,
            "COLOR" in device_categories[serial] and line.category == "PB",
        )
        fixed_category = "COLOR" if "COLOR" in device_categories[serial] else "PB"
        fixed_amount: Decimal | None = None
        if serial not in fixed_charge_serials and line.category == fixed_category:
            fixed_amount = (
                config.fixed_color if fixed_category == "COLOR" else config.fixed_pb
            )
            fixed_charge_serials.add(serial)
        result["valor_fixo_programado"] = (
            _money(fixed_amount) if fixed_amount is not None else ""
        )
        calculated_variable = result["valor_variavel_calculado"]
        result["valor_total_calculado"] = (
            _money(Decimal(calculated_variable) + (fixed_amount or Decimal(0)))
            if calculated_variable
            else ""
        )
        if duplicate_note:
            result["pendencias"] = " | ".join(
                part for part in (duplicate_note, result["pendencias"]) if part
            )
            result["status"] = "PENDENTE"
        rows.append(result)

    invoice_serials = {_normalize_serial(line.serial) for line in invoice}
    for serial, host in hosts_by_serial.items():
        if serial not in invoice_serials:
            rows.append(
                {
                    "tipo": "EQUIPAMENTO",
                    "status": "PENDENTE",
                    "numero_serie": serial,
                    "modelo_zabbix": str(
                        host.get("inventory", {}).get("type_full", "")
                    ),
                    "pendencias": "Equipamento localizado no Zabbix e ausente no faturamento",
                }
            )
    for host in hosts:
        inventory = host.get("inventory") or {}
        if not inventory.get("serialno_a"):
            rows.append(
                {
                    "tipo": "PENDENCIA_ZABBIX",
                    "status": "PENDENTE",
                    "modelo_zabbix": str(inventory.get("type_full", "")),
                    "pendencias": "Host de impressora sem número de série no inventário",
                }
            )
    for issue in parse_issues:
        rows.append(
            {"tipo": "PENDENCIA_PDF", "status": "PENDENTE", "pendencias": issue}
        )
    for serial in duplicate_zabbix:
        if serial in invoice_serials:
            rows.append(
                {
                    "tipo": "PENDENCIA_ZABBIX",
                    "status": "PENDENTE",
                    "numero_serie": serial,
                    "pendencias": "Número de série associado a mais de um host no Zabbix",
                }
            )

    rows.extend(_summary_rows(invoice, rows, config))
    return rows


def _summary_rows(
    invoice: list[InvoiceLine],
    equipment_rows: list[dict[str, str]],
    config: Configuration,
) -> list[dict[str, str]]:
    """Calcula totais globais e separa volumes dentro do limite e excedentes."""
    summaries: list[dict[str, str]] = []
    total_invoice = sum((line.total for line in invoice), Decimal(0))
    variable_invoice = sum((line.variable for line in invoice), Decimal(0))
    fixed_invoice = sum((line.fixed for line in invoice), Decimal(0))
    computed_total = Decimal(0)
    fixed_by_category = {"PB": Decimal(0), "COLOR": Decimal(0)}
    for category, rate, limit in (
        ("PB", config.rate_pb, config.limit_pb),
        ("COLOR", config.rate_color, config.limit_color),
    ):
        volume = sum(
            int(row["producao_zabbix"])
            for row in equipment_rows
            if row.get("tipo") == "EQUIPAMENTO"
            and row.get("categoria") == category
            and row.get("producao_zabbix", "").lstrip("-").isdigit()
        )
        within = min(volume, limit)
        excess = max(volume - limit, 0)
        category_value = Decimal(volume) * rate
        computed_total += category_value
        summaries.append(
            {
                "tipo": "RESUMO_CATEGORIA",
                "status": "INFORMATIVO",
                "categoria": category,
                "consumo_total": str(volume),
                "volume_dentro_limite": str(within),
                "volume_excedente": str(excess),
                "limite_mensal": str(limit),
                "tarifa": _money(rate),
                "valor_dentro_limite": _money(Decimal(within) * rate),
                "valor_excedente": _money(Decimal(excess) * rate),
                "valor_fixo_programado": _money(fixed_by_category[category]),
                "valor_total_base": _money(
                    Decimal(within) * rate + fixed_by_category[category]
                ),
            }
        )
    expected_fixed = Decimal(0)
    seen_devices: set[str] = set()
    for line in invoice:
        serial = _normalize_serial(line.serial)
        if serial in seen_devices:
            continue
        seen_devices.add(serial)
        category = (
            "COLOR"
            if any(
                _normalize_serial(other.serial) == serial and other.category == "COLOR"
                for other in invoice
            )
            else "PB"
        )
        expected_fixed += config.fixed_color if category == "COLOR" else config.fixed_pb
        fixed_by_category[category] += (
            config.fixed_color if category == "COLOR" else config.fixed_pb
        )
    for summary in summaries:
        if summary["tipo"] == "RESUMO_CATEGORIA":
            category = summary["categoria"]
            summary["valor_fixo_programado"] = _money(fixed_by_category[category])
            summary["valor_total_base"] = _money(
                Decimal(summary["valor_dentro_limite"]) + fixed_by_category[category]
            )
    computed_total += expected_fixed
    unresolved = any(row.get("status") == "PENDENTE" for row in equipment_rows)
    summaries.append(
        {
            "tipo": "RESUMO_TOTAL",
            "status": "PENDENTE"
            if unresolved
            else "CONFERIDO"
            if total_invoice == computed_total
            else "DIVERGENTE",
            "valor_variavel_pdf": _money(variable_invoice),
            "valor_fixo_pdf": _money(fixed_invoice),
            "valor_total_pdf": _money(total_invoice),
            "valor_total_calculado": _money(computed_total),
            "valor_variavel_base": _money(
                sum(
                    Decimal(summary["valor_dentro_limite"])
                    for summary in summaries
                    if summary["tipo"] == "RESUMO_CATEGORIA"
                )
            ),
            "valor_fixo_programado": _money(expected_fixed),
            "diferenca": _money(total_invoice - computed_total),
            "pendencias": (
                "Total calculado parcialmente; há equipamento pendente"
                if unresolved
                else "Total da fatura comparado exatamente"
                if total_invoice != computed_total
                else ""
            ),
        }
    )
    return summaries
