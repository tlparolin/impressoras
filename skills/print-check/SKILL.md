# Skill: print-check

## Quando utilizar

Utilize esta Skill em tarefas relacionadas à aplicação de conferência de outsourcing de impressão, especialmente quando
envolver:

- Integração com o Zabbix.
- Leitura de relatórios de faturamento em PDF.
- Identificação e relacionamento de impressoras.
- Apuração de consumo e valores.
- Comparação entre dados do fornecedor e do Zabbix.
- Identificação de divergências e pendências.
- Geração dos relatórios de conferência.

## Referência principal

Antes de alterar qualquer comportamento da aplicação, consulte `docs/specs/project_spec.md`.

A especificação é a fonte oficial para:

- Identificação dos equipamentos.
- Seleção das leituras do período.
- Regras de cálculo dos contadores.
- Classificação dos equipamentos.
- Tabelas de preços e taxas.
- Tratamento de divergências e dados ausentes.
- Formato e conteúdo dos relatórios.
- Critérios de aceite.

Não replique essas regras nesta Skill. Se uma regra necessária não estiver definida na especificação, solicite
esclarecimento.

## Fluxo de trabalho da aplicação

### 1. Entrada de dados

A aplicação trabalha com duas fontes principais:

- Relatório PDF de faturamento fornecido para a conferência.
- Dados dos equipamentos e históricos de contadores consultados no Zabbix.

**Retenção dos dados:**

- Leia o PDF original sem modificá-lo.
- Mantenha em memória os dados consultados no Zabbix e os dados extraídos ou tratados durante a execução.
- Não grave cópias dos dados brutos ou intermediários em disco. Grave somente os relatórios finais solicitados.
- Para a suíte de testes da aplicação, que utiliza `pytest`, mantenha os arquivos de entrada utilizados em `data/`
  diretamente. Esses dados devem ser sintéticos, sem credenciais ou informações confidenciais, e podem ser versionados.
- Nunca use o `.env` local nem arquivos operacionais nos testes. Para testar a leitura de configurações, injete valores
  sintéticos no ambiente isolado do teste, por exemplo com `monkeypatch.setenv`.

### 2. Consulta ao Zabbix

- Utilize a API oficial do Zabbix.
- Respeite as configurações e credenciais fornecidas pelo ambiente.
- Consulte somente os dados necessários à conferência.
- Preserve os valores e horários retornados pela API.
- Não altere hosts, itens, configurações ou históricos.

### 3. Leitura do PDF

- Procure extrair os dados necessários para identificar os equipamentos e seus valores faturados.
- Preserve a associação entre cada registro e o equipamento correspondente.
- Não descarte silenciosamente registros incompletos, ambíguos ou ilegíveis.
- Encaminhe informações que não possam ser interpretadas com segurança para conferência manual.

### 4. Conferência

- Relacione os registros do PDF aos equipamentos identificados no Zabbix.
- Utilize exclusivamente as regras definidas na especificação.
- Mantenha rastreabilidade dos dados utilizados nos cálculos.
- Diferencie resultados conferidos, divergências e situações pendentes de análise.
- Não produza resultados aparentemente conclusivos quando faltarem dados necessários.

### 5. Relatórios

- Apresente os resultados de forma clara e verificável.
- Inclua divergências e pendências, sem omitir registros que necessitem de revisão.
- Não exponha credenciais ou informações desnecessárias.
- Preserve a possibilidade de rastrear cada resultado até seus dados de origem.

## Princípio geral

A aplicação é uma ferramenta de apoio à conferência, não um sistema de alteração ou administração do Zabbix.

Priorize a integridade dos dados, a rastreabilidade dos resultados e a identificação explícita de situações que exijam
avaliação humana.
