# Especificação de Funcionalidade: Automação da Conferência de Contrato de Outsourcing de Impressão

**Branch da funcionalidade:** `master`\
**Criada em:** 2026-11-12\
**Status:** Finalizada\
**Entrada:** Automatizar a conferência mensal do faturamento de um contrato de outsourcing de impressão, comparando os
dados do relatório em PDF com os históricos das impressoras registrados no Zabbix.

## Histórias de Usuário e Testes

### História de Usuário 1 — Conferir o faturamento mensal (Prioridade: P1)

Como responsável pela conferência do contrato, quero comparar os dados do faturamento mensal com os contadores
registrados no Zabbix, para verificar se os valores cobrados correspondem à utilização das impressoras.

**Motivo da prioridade:** Essa é a finalidade principal do projeto. A conferência automatizada reduz o trabalho manual e
permite verificar os equipamentos, os consumos e os valores faturados.

**Teste independente:** Utilizar um relatório em PDF e um conjunto de históricos sintéticos do Zabbix para verificar se
os consumos calculados correspondem aos resultados esperados.

**Cenários de aceitação:**

1. Dado um relatório em PDF válido e históricos suficientes no Zabbix, quando a conferência for executada, então o
   sistema deverá calcular o consumo de cada impressora e compará-lo com os valores faturados.
1. Dada uma impressora monocromática, quando o consumo for calculado, então deverá ser utilizada a diferença entre as
   leituras inicial e final do contador total.
1. Dada uma impressora colorida, quando o consumo for calculado, então deverão ser consideradas separadamente as
   diferenças dos contadores de páginas em preto e branco e coloridas.
1. Dado um equipamento presente no relatório e no Zabbix, quando os registros forem relacionados, então deverá ser
   utilizado o número de série como identificador principal.

### História de Usuário 2 — Identificar divergências e pendências (Prioridade: P1)

Como responsável pela conferência do contrato, quero que o sistema identifique divergências, dados ausentes e situações
que exijam análise manual, para que nenhum problema passe despercebido durante a conferência.

**Motivo da prioridade:** A identificação de inconsistências é essencial para que o resultado da automação seja
confiável. O sistema deve apontar problemas, sem tentar corrigi-los ou ocultá-los.

**Teste independente:** Utilizar dados sintéticos contendo leituras ausentes, números de série duplicados, consumos
negativos e divergências de valores para verificar se todas as situações são identificadas.

**Cenários de aceitação:**

1. Dado um equipamento sem histórico suficiente para determinar o consumo mensal, quando a conferência for executada,
   então deverá ser registrada uma pendência.
1. Dado um equipamento cujo consumo calculado seja negativo, quando a conferência for executada, então deverá ser
   indicada uma anomalia, sem correção automática do valor.
1. Dado um equipamento presente no relatório, mas não localizado no Zabbix, quando a conferência for executada, então
   deverá ser indicada a ausência de correspondência.
1. Dado um equipamento localizado no Zabbix, mas ausente no relatório, quando a conferência for executada, então deverá
   ser indicada a ausência no faturamento.
1. Dado um registro do PDF com número de série ausente, duplicado ou ambíguo, quando a conferência for executada, então
   o registro deverá ser sinalizado para análise manual.
1. Dado um valor faturado diferente do valor calculado, quando a conferência for executada, então deverá ser registrada
   uma divergência no relatório.

### História de Usuário 3 — Gerar relatório da conferência (Prioridade: P1)

Como responsável pela conferência do contrato, quero gerar um relatório com os resultados e as inconsistências
encontradas, para facilitar a análise e a prestação de contas.

**Motivo da prioridade:** O relatório é o resultado prático da automação e deve permitir identificar rapidamente quais
equipamentos foram conferidos e quais precisam de atenção.

**Teste independente:** Executar a conferência com um conjunto conhecido de dados e verificar se o relatório apresenta
corretamente os equipamentos, os consumos, os valores e as inconsistências.

**Cenários de aceitação:**

1. Dada uma conferência concluída, quando o sistema for executado, então deverá gerar um relatório CSV.
1. Dada uma impressora com divergência ou pendência, quando o relatório for gerado, então deverá apresentar a
   identificação do equipamento e a descrição do problema.
1. Dado um equipamento conferido com sucesso, quando o relatório for gerado, então deverá apresentar as leituras inicial
   e final, seus horários, o consumo calculado e os valores correspondentes.

## Casos extremos

- Impressora sem leituras disponíveis no período de apuração.
- Histórico com lacunas ou quantidade insuficiente de leituras.
- Leituras com valores inválidos ou consumo negativo.
- Equipamento sem número de série cadastrado no Zabbix.
- Números de série duplicados entre equipamentos.
- Número de série ausente ou divergente entre o PDF e o Zabbix.
- Modelo de impressora não identificado ou não enquadrado nas tabelas de preços.
- PDF inválido, ilegível ou com estrutura diferente da esperada.
- Registros do PDF com informações incompletas ou ambíguas.
- Equipamento presente somente no Zabbix ou somente no relatório de faturamento.
- Falha de autenticação, indisponibilidade ou erro de comunicação com a API do Zabbix.
- Variáveis obrigatórias ausentes ou inválidas no arquivo `.env`.
- Tarifas ou taxas fixas não configuradas para determinado equipamento.

## Requisitos

### Requisitos funcionais

- **RF-001:** O sistema deverá consultar os dados das impressoras exclusivamente pela API oficial do Zabbix, sem acesso
  direto ao banco de dados do Zabbix.
- **RF-002:** O sistema deverá utilizar o campo de inventário `inventory.serialno_a` como identificador principal da
  impressora.
- **RF-003:** O sistema deverá obter o modelo da impressora pelo campo de inventário `inventory.type_full`.
- **RF-004:** Para a apuração mensal, a leitura inicial deverá ser a primeira leitura disponível a partir das 00:00:00
  do primeiro dia do mês.
- **RF-005:** A leitura final deverá ser a última leitura disponível até as 23:59:59 do último dia do mês.
- **RF-006:** O sistema deverá preservar os horários reais das leituras utilizadas, sem interpolar, estimar ou presumir
  valores ausentes.
- **RF-007:** Para impressoras monocromáticas, o consumo mensal deverá ser calculado pela diferença entre as leituras
  inicial e final do contador total.
- **RF-008:** Para impressoras coloridas, os consumos de páginas em preto e branco e coloridas deverão ser calculados
  separadamente. O contador total poderá ser utilizado como verificação de consistência.
- **RF-009:** O sistema deverá extrair do PDF, quando disponíveis, o número de série, o modelo, os contadores, os
  valores cobrados e as taxas fixas.
- **RF-010:** O sistema deverá comparar os consumos e valores calculados com os dados apresentados no relatório de
  faturamento.
- **RF-011:** O sistema deverá permitir a configuração de duas tabelas ou faixa de preços, com o enquadramento dos equipamentos
  conforme modelo e categoria comercial.
- **RF-012:** A taxa fixa deverá ser aplicada uma única vez por impressora, independentemente da quantidade de
  contadores existentes para o equipamento.
- **RF-013:** O sistema deverá identificar e apresentar equipamentos ausentes, históricos insuficientes, dados ambíguos,
  valores inválidos, consumos negativos e divergências de faturamento.
- **RF-014:** O sistema deverá gerar o resultado da conferência em um único formato CSV.
- **RF-016:** Todas as configurações operacionais e variáveis necessárias à execução deverão ser obtidas do arquivo
  `.env`, incluindo credenciais, tokens, URLs, chaves identificadoras de itens do Zabbix, parâmetros e tarifas. Os
  `itemid` correspondentes serão consultados por host pela API.
- **RF-017:** O sistema deverá apresentar informações suficientes para rastrear cada resultado, incluindo equipamento,
  contador, valores e horários das leituras utilizadas.
- **RF-018:** O sistema deverá operar somente para consulta e análise, sem alterar dados do Zabbix ou modificar o
  relatório PDF original.
- **RF-019:** As regras de negócio deverão possuir testes automatizados utilizando `pytest`.
- **RF-020:** Os limites mensais de impressões PB e coloridas serão aplicados separadamente sobre a soma dos consumos de
  todas as impressoras da respectiva categoria, sem limite individual por equipamento.
- **RF-021:** O volume que exceder o limite mensal será tratado como uma cobrança extra compartilhada da categoria, sem
  atribuição a uma impressora específica. O relatório deverá separar o volume dentro do limite e o excedente, aplicando
  a mesma tarifa por página às duas parcelas e sem duplicar valores.
- **RF-022:** O período mensal informado pela linha de comando deverá utilizar o formato `MM-YYYY`, com mês válido de
  `01` a `12` e ano maior que zero.
- **RF-023:** Os dados consultados no Zabbix e extraídos ou tratados durante a conferência deverão permanecer em
  memória. A aplicação não deverá gravar dados brutos ou intermediários em disco; somente os relatórios solicitados
  poderão ser gravados.
- **RF-024:** Os limites temporais do mês deverão ser interpretados no fuso horário IANA configurado pela variável
  `TIMEZONE_APURACAO` no `.env`, usando timestamps inclusivos desde 00:00:00 do primeiro dia até 23:59:59 do último dia.
  A aplicação deverá rejeitar identificadores de fuso inválidos.
- **RF-025:** A comparação do total calculado com o total da fatura deverá ser exata, sem margem percentual de
  tolerância.
- **RF-026:** A consulta de hosts deverá ficar restrita a um único grupo, cujo nome exato será configurado pela variável
  `ZABBIX_HOST_GROUP` no `.env`. O sistema deverá resolver o identificador do grupo pela API oficial e falhar
  explicitamente se o grupo não existir.
- **RF-027:** O CSV deverá apresentar três tabelas sequenciais separadas por linhas em branco: dados por equipamento na
  ordem definida no README; totais variáveis, fixos e gerais do PDF e do Zabbix; e consumo, limite, excedente, tarifa e
  valor a pagar por categoria, com total consolidado. O setor deverá omitir o prefixo “Universidade Estadual Paulista”.
- **RF-028:** O valor variável do Zabbix apresentado na tabela financeira deverá limitar-se ao volume dentro do limite
  mensal. O valor do excedente será somado separadamente para calcular o total mensal a pagar.
- **RF-029:** Os campos derivados do relatório CSV deverão ser expressos como fórmulas de planilha, incluindo produção
  Zabbix, valores variáveis e totais calculados, consumo mensal, volume e valor excedente, e total mensal a pagar. As
  fórmulas deverão referenciar as leituras, tarifas, limites e valores fixos presentes no próprio CSV para permitir o
  recálculo após edição no Excel ou LibreOffice.
- **RF-030:** O CSV deverá usar ponto e vírgula como delimitador de colunas e vírgula como separador decimal para valores
  numéricos, preservando as fórmulas de planilha.

### Apuração dos limites e excedentes

Para cada categoria (PB e colorida), o sistema deverá somar o consumo mensal de todas as impressoras antes de aplicar o
limite contratual. O volume dentro do limite será o menor entre o consumo total da categoria e seu limite mensal. O
excedente será a diferença positiva entre o consumo total e o limite. Ambos os volumes serão valorados com a mesma
tarifa por página configurada no ambiente. O excedente pertence ao total compartilhado da categoria e não deverá ser
distribuído nem apresentado como pertencente a equipamentos individuais.

### Entidades principais

- **Impressora:** equipamento identificado principalmente pelo número de série, com modelo e categoria de impressão.
- **Leitura de contador:** valor registrado no Zabbix para determinado contador de uma impressora, associado ao horário
  da coleta.
- **Registro de faturamento:** informações extraídas do PDF referentes a uma impressora, incluindo consumos, valores
  cobrados e taxa fixa.
- **Tabela de preços:** configuração dos valores aplicáveis aos equipamentos, conforme modelo ou categoria comercial.
- **Resultado da conferência:** resultado da comparação entre os dados do Zabbix e do faturamento, incluindo valores
  calculados, divergências e pendências.

## Critérios de sucesso

### Resultados mensuráveis

- **CS-001:** A execução completa da conferência deverá levar menos de cinco minutos, considerando a disponibilidade dos
  arquivos e dos serviços necessários.
- **CS-002:** O sistema deverá processar todos os equipamentos identificáveis no relatório PDF, sem descartar registros
  silenciosamente.
- **CS-003:** A cobertura dos testes automatizados deverá atingir pelo menos 85% das regras de negócio.
- **CS-004:** Nenhuma credencial, senha ou token deverá aparecer nos logs ou relatórios gerados.
- **CS-005:** Todas as divergências e pendências identificadas deverão constar no resultado da conferência, sem
  correções ou descartes silenciosos.

## Premissas

- O ambiente utiliza Zabbix Server na versão 8.0.
- Cada impressora corresponde a um host no Zabbix.
- O número de série está cadastrado no campo de inventário `inventory.serialno_a`, desde que o cadastro do equipamento
  esteja corretamente configurado.
- O modelo está cadastrado no campo de inventário `inventory.type_full`, desde que disponível.
- A coleta dos contadores é esperada aproximadamente a cada hora.
- O histórico do Zabbix possui retenção suficiente para consultar o período mensal desejado.
- O relatório de faturamento é disponibilizado em PDF e contém informações que permitem identificar os equipamentos e
  seus respectivos valores, embora alguns registros possam exigir análise manual.
- As tarifas e taxas fixas são fornecidas e mantidas em configuração externa, por meio do arquivo `.env`.
- A aplicação será executada sob demanda, por linha de comando, sem necessidade de servidor ou interface permanente.
- O projeto não utilizará banco de dados próprio nem manterá histórico de conferências.
- Os dados consultados e processados permanecerão em memória durante a execução. Somente os relatórios solicitados serão
  gravados em arquivos.
- O arquivo `.env` real não deverá ser versionado. O repositório deverá conter apenas o `.env.example`, sem credenciais
  reais.
- A aplicação terá finalidade exclusivamente analítica e de auditoria, sem modificar os dados das fontes consultadas.
