______________________________________________________________________

#### name: zabbix-readonly-query

#### description: Implementa uma nova consulta de leitura na API oficial do Zabbix, cria fixtures sintéticas em data/, adiciona testes isolados com pytest e valida cobertura e formatação. Use esta skill sempre que precisar adicionar ou modificar buscas de hosts, itens, triggers, eventos ou históricos do Zabbix. Não use para refatorações puras sem chamada à API.

# Zabbix Read-Only Query Workflow

## Objetivo

Implementar consultas estritamente de leitura (`read-only`) contra a API oficial do Zabbix usando Python, garantindo validação explícita de entrada/saída, testes 100% isolados com dados sintéticos e cobertura mínima de 85%.

## Quando Usar Esta Skill

Use este procedimento quando a tarefa envolver:

- Criar um novo comando ou subcomando CLI que consulte dados no Zabbix.
- Adicionar métodos de consulta na camada de cliente/serviço da API do Zabbix (`host.get`, `item.get`, `trigger.get`, `problem.get`, etc.).
- Alterar filtros, parâmetros ou formatos de saída de uma consulta existente ao Zabbix.

## Regras Inegociáveis da Skill

1. **Apenas leitura:** Utilize exclusivamente métodos `.get` da API oficial do Zabbix. Nunca utilize métodos de escrita (`create`, `update`, `delete`, `acknowledge`, `massadd`, `massremove`).
1. **Aprovação prévia:** Antes de criar ou modificar qualquer arquivo, apresente um plano curto listando os arquivos afetados e o método da API do Zabbix que será utilizado.
1. **Zero `.env` nos testes:** Nunca carregue o `.env` real durante o `pytest`. Injete variáveis sintéticas via `monkeypatch.setenv`.

______________________________________________________________________

## Passo a Passo de Execução

### Passo 1: Planejamento e Contrato de Dados

1. Consulte `docs/specs/project_spec.md` para confirmar os campos exigidos e regras de negócio.
1. Defina o método da API do Zabbix (ex.: `host.get`) e os parâmetros mínimos necessários (`output`, `filter`, `selectItems`, etc.) para evitar tráfego desnecessário.
1. **Pare e aguarde aprovação humana** apresentando o plano de arquivos a serem criados/alterados.

### Passo 2: Criar Fixture Sintética em `data/`

1. Crie um arquivo JSON sintético em `data/` representando a resposta esperada da API do Zabbix (ex.: `data/zabbix_hosts_sample.json`).
1. Use apenas nomes fictícios, IPs reservados de documentação (`192.0.2.x`, `198.51.100.x`) e IDs sintéticos (`"10001"`). Nunca inclua tokens, hostnames reais ou dados sensíveis.

### Passo 3: Implementar a Consulta em `src/`

1. Utilize `pathlib.Path` para manipular arquivos e `f-strings` para mensagens.
1. Adicione _type hints_ completos e docstrings no padrão Google.
1. Valide o payload recebido antes de processar:
   - Se a resposta da API vier vazia ou fora do formato esperado (`list[dict[str, Any]]`), trate explicitamente sem ocultar falhas.
1. Mantenha a função direta e sem abstrações desnecessárias (evite criar classes base, fábricas ou wrappers genéricos).

### Passo 4: Escrever Testes Automatizados em `tests/`

Crie ou atualize o arquivo de teste correspondente em `tests/` cobrindo obrigatoriamente:

1. **Cenário de sucesso:** Lê o arquivo sintético de `data/`, simula a resposta da API do Zabbix (via `unittest.mock` ou `pytest-mock`) e valida o resultado final.
1. **Variáveis de ambiente isoladas:** Usa `monkeypatch.setenv("ZABBIX_URL", ...)` e `monkeypatch.setenv("ZABBIX_TOKEN", ...)` para validar a configuração sem ler `.env`.
1. **Cenários de erro e borda:**
   - Resposta vazia da API (`[]`).
   - Erro de autenticação ou falha de conexão/timeout na API.
   - Dados malformados ou campos obrigatórios ausentes no retorno.

### Passo 5: Verificação e Qualidade (Checklist Obrigatório)

Execute os comandos abaixo via `uv` e corrija qualquer apontamento antes de concluir:

```bash
uv run ruff check --fix .
uv run ruff format .
uv run mdformat .
uv run pytest -v --cov=src --cov-report=term-missing
```

Confirme que:

- Todos os testes passaram.
- A cobertura das regras de negócio atingiu **no mínimo 85%**.
- Nenhum arquivo temporário ou `.env` foi modificado ou exposto.

### Passo 6: Relatório de Conclusão

Ao finalizar, entregue um resumo objetivo contendo:

- **Arquivos criados/alterados** (em `src/`, `tests/`, `data/` e `README.md`, se aplicável).
- **Método da API do Zabbix** utilizado e parâmetros configurados.
- **Resultado dos testes e cobertura** obtidos na execução real do `pytest`.
