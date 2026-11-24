# Automação da Conferência de Contrato de Outsourcing de Impressão

Aplicação de linha de comando para conferir mensalmente os dados de faturamento do contrato de outsourcing de impressão.
O sistema compara os registros, calcula consumos e valores conforme as tarifas configuradas e apresenta divergências e
pendências para análise.

## Funcionamento

O programa cruza os dados de faturamento extraídos do PDF fornecido pela empresa de outsourcing com as métricas
coletadas no Zabbix, auditando o consumo das impressoras. O fluxo de execução segue estas etapas:

1. **Identificação e Consulta:** Localiza os equipamentos no Zabbix pelo número de série (`inventory.serialno_a`) e
   obtém o modelo do equipamento a partir de `inventory.type_full`.
1. **Cálculo de Consumo:** Apura o total impresso no período usando a primeira leitura disponível a partir do início do
   primeiro dia do período solicitado e a última leitura até o fim do último dia do mesmo período, preservando os
   horários exatos de coleta. O período é informado pelo usuário.
1. **Regras por Tipo de Equipamento:** Trata separadamente os contadores de impressoras monocromáticas e coloridas,
   seguindo as regras da especificação funcional.
1. **Auditoria e Comparação:** Confronta os valores cobrados no PDF com os dados do Zabbix, apontando ausências,
   pendências, anomalias e divergências sem alterar ou descartar nenhum registro.
1. **Resultado:** Gera um CSV de medição com leituras, produção, custos, valores variáveis, valores fixos, totais por
   equipamento e os totais finais da Empresa e da DTI.

## Pré-Requisitos para Instalação

- [uv](https://docs.astral.sh/uv/). - Gerenciador de pacotes e projetos Python

## Instalação

```bash
git clone https://github.com/tlparolin/impressoras.git
cd impressoras
uv sync
```

Para desenvolver ou executar os verificadores, instale também as dependências de desenvolvimento:

```bash
uv sync --extra dev
```

Configure as variáveis obrigatórias em um arquivo `.env` local, usando `.env.example` como referência. As URLs,
credenciais, grupo de hosts, identificadores de itens e tarifas são configurações de ambiente.

Tarifas devem usar ponto como separador decimal (por exemplo, `0.03`), e os limites mensais devem ser inteiros.
Configure também `TIMEZONE_APURACAO` com o identificador IANA do fuso horário usado para definir os limites do mês, por
exemplo, `America/Sao_Paulo`.

Para a consulta ao Zabbix, o token deve ter permissão de leitura para grupos de hosts, hosts, itens e históricos. A API oficial utiliza
JSON-RPC sobre HTTP e aceita tokens no cabeçalho `Authorization: Bearer`; consulte a
[documentação da API do Zabbix](https://www.zabbix.com/documentation/8.0/en/manual/api).

## Execução

Consulte as opções da CLI sem carregar o arquivo `.env`:

```bash
uv run python -m project --help
```

Valide as tarifas e os limites configurados no `.env`:

```bash
uv run python -m project --check-config
```

Os argumentos previstos para a conferência são:

- `-m`, `--period MM-YYYY`: mês de apuração (por exemplo, `10-2026`).
- `-i`, `--pdf ARQUIVO`: PDF de faturamento do fornecedor.
- `-o`, `--output ARQUIVO`: caminho do CSV; padrão: `conferencia-MM-YYYY.csv` no diretório atual.
- `--check-config`: valida o `.env` sem fazer chamadas ao Zabbix.
- `--demo`: executa a conferência com dados sintéticos versionados, sem exigir `.env`, Zabbix ou PDF original. Use junto
  de `--period`.
- `-h`, `--help`: exibe a ajuda da CLI.

### Demonstração reproduzível

Qualquer pessoa pode gerar um CSV de exemplo após instalar as dependências, mesmo sem acesso ao ambiente da empresa:

```bash
uv run python -m project --period 10-2026 --demo --output outputs/conferencia-demo-10-2026.csv
```

Essa opção usa `data/demonstrativo_sample.txt` e `data/zabbix_hosts_sample.json`, com tarifas e históricos simulados em
memória. O programa percorre as mesmas regras de reconciliação e o mesmo gerador CSV da execução normal; o resultado
ilustra equipamentos conferidos, fórmulas, custos e totais. Os dados são fictícios e não representam uma
fatura ou medições reais.

Exemplo de execução:

```bash
uv run python -m project --period 10-2026 --pdf data/Demonstrativo.pdf --output outputs/conferencia-10-2026.csv
```

O arquivo CSV é salvo em disco e não sobrescreve um arquivo existente. Ele contém uma tabela com título, cabeçalhos
agrupados e uma linha para cada equipamento. As datas das leituras Empresa e DTI no cabeçalho mostram o primeiro e o
último dia do mês informado em `--period`. A produção de cada origem é calculada pela diferença entre suas leituras
final e inicial. O custo de cópia vem de `TARIFA_IMPRESSAO_PB` ou `TARIFA_IMPRESSAO_COLOR`, conforme a categoria do
equipamento. Os valores variáveis são a produção de cada origem multiplicada por esse custo. O valor fixo vem de
`TARIFA_FIXA_EQUIPAMENTO_PB` ou `TARIFA_FIXA_EQUIPAMENTO_COLOR` e é contabilizado uma vez por equipamento. O valor total
de cada origem soma o seu valor variável e fixo; a última linha apresenta os totais das colunas Valor Total para Empresa
e DTI. Os campos calculados são fórmulas e podem ser recalculados após alterar as leituras ou tarifas. O CSV usa ponto e
vírgula como separador de colunas, vírgula como separador decimal e codificação UTF-8 com BOM.

Ao importar o CSV no LibreOffice Calc ou no Excel, selecione `;` como separador de colunas e mantenha as células com
fórmulas no tipo **Padrão/Geral** (não importe essas colunas como texto). Fórmulas são os campos cujo conteúdo começa
com `=`; habilite a opção de reconhecer/avaliar fórmulas durante a importação para que a planilha as calcule, em vez de
exibir a expressão como texto. No Calc, confira a opção **Detectar números especiais** e o idioma/localidade da planilha;
no Excel, escolha formato de coluna **Geral** no assistente de importação.

O programa interpreta o leiaute tabular conhecido do demonstrativo, consulta hosts e históricos pela API oficial somente
de leitura do Zabbix e mantém os dados em memória. Compara a produção por equipamento, usando o número de série para
relacionar Empresa e DTI. Linhas ambíguas e históricos incompletos são sinalizados como pendência. Arquivos de saída
existentes não são sobrescritos.

## Testes e qualidade

Utilize os comandos abaixo para rodar os testes e validar a padronização do código e da documentação:

```bash
# Executa os testes com a cobertura do código-fonte
uv run pytest -v --cov=src --cov-report=term-missing

# Verifica se a formatação do código Python está no padrão (sem alterar arquivos)
uv run ruff format --check .

# Analisa o código em busca de erros, bugs potenciais e problemas de estilo
uv run ruff check .

# Verifica se os arquivos Markdown (.md) estão formatados corretamente
uv run mdformat --check .

# Formata automaticamente todos os arquivos Markdown (.md) do projeto
uv run mdformat .
```

## Uso de IA

A inteligência artificial foi utilizada como ferramenta de apoio ao desenvolvimento, auxiliando no planejamento, na
elaboração da especificação, na organização do código, na identificação de problemas e na criação e revisão de testes e
documentação.

O código produzido com auxílio de IA foi revisado e validado antes de ser utilizado. As regras de negócio e os
resultados da conferência foram verificados por meio de testes e comparação com dados conhecidos.

A IA não é um componente da aplicação: o programa não utiliza modelos de linguagem ou serviços de inteligência
artificial durante sua execução. A conferência é realizada por meio de regras programadas, consulta à API do Zabbix e
análise do relatório PDF.
