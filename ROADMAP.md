# ProofKiwi · Roadmap de engenharia

**Objetivo** — Mostrar em um pull request qual garantia mudou, qual premissa explica
a mudança e como recuperar a garantia original sem alterar silenciosamente o requisito.

As versões 0.1 a 1.3 foram implementadas e testadas. Cada versão parte da anterior e mantém os exemplos
de regressão. Correções compatíveis saem como versões de patch. Antes de alterar o
formato de arquivos, documentar a migração e testar a leitura das versões anteriores.

| Versão | Entrega verificável | Estado |
|---|---|---|
| 0.1 | Verificar um contrato e produzir um contraexemplo | Concluída |
| 0.2 | Explicar dependências e invalidar evidências | Concluída |
| 0.3 | Comparar contratos de duas revisões | Concluída |
| 0.4 | Recuperar garantias por ajustes permitidos | Concluída |
| 0.5 | Proteger a referência aprovada | Concluída |
| 0.6 | Revisar pull requests no GitHub | Concluída |
| 0.7 | Publicar avaliação reproduzível | Concluída |
| 0.8 | Integrar agentes por uma skill | Concluída |
| 0.9 | Expor consultas por MCP | Concluída |
| 1.0 | Verificar funções de um subconjunto explícito de Python | Concluída |
| 1.1 | Modelar aritmética inteira e reduzir falsos positivos | Concluída |
| 1.2 | Verificar funções cadastradas em pull requests | Concluída |
| 1.3 | Verificar funções que chamam auxiliares locais | Concluída |

## Caso de referência

Um cliente pode repetir uma operação entre os minutos 1 e 720. O cache precisa
conservar o registro até depois da última tentativa. No modelo, o registro existe
quando o atraso é estritamente menor que o TTL. O TTL inicial é 1440 minutos.
O cenário acompanha todas as versões para que cada entrega seja demonstrável.

| Mudança | Resultado esperado |
|---|---|
| TTL de 1440 para 1080 | Evidência antiga desatualizada, garantia preservada após nova checagem |
| TTL de 1440 para 360 | Contraexemplo entre os minutos 360 e 720 |
| Janela de 720 para 359 com TTL de 360 | Nova checagem passa, domínio original perdeu cobertura |
| TTL de 360 para 721, janela original | Menor reparo inteiro se apenas o TTL for editável |
| Intervalo impossível | Premissas inconsistentes, sem aprovação |
| Tempo esgotado | Inconclusivo, sem aprovação |

## v0.1 · Núcleo de contratos

**Uso** — `proofkiwi check examples/cache.json --json`.

- [x] Definir o contrato JSON com nome, símbolos tipados, premissas e garantias nomeadas.
- [x] Validar referências, campos duplicados, tipos e expressões permitidas sem executar código.
- [x] Traduzir inteiros e booleanos para Z3 e verificar a consistência das premissas.
- [x] Consultar cada garantia separadamente, incluindo o caso de refutações parciais.
- [x] Emitir valores concretos, motivo de resultado inconclusivo, relatório JSON e códigos de saída.
- [x] Cobrir cache e política ilustrativa de tenants com testes automatizados.
- [x] Validar distribuição local, metadados do pacote e matriz Python 3.9, 3.12 e 3.14.

Publicação externa e licença de redistribuição dependem de autorização do autor.

**Aceite** — A demonstração válida sai com 0. A regressão sai com 1 sem perder o
resultado da garantia independente. Erros e contradições saem com 2, incerteza com 3.
O relatório vale somente para o modelo fornecido.

## v0.2 · GhostPremise e histórico de evidências

**Uso** — `proofkiwi impact examples/store/project.json cache.retention` e
`proofkiwi explain examples/store/project.json orders.retry_safe`.

- [x] Premissas declaradas e extraídas de JSON com arquivo, chave, variável e unidade.
- [x] Grafo de identificadores por módulo, caminhos transitivos, detecção de ciclos
  e validação de referências. Cada meta é verificada a partir das premissas de origem.
- [x] Evidências locais versionadas em `*.proofkiwi.lock` com histórico das últimas
  20 mudanças por meta. O arquivo contém fórmulas e valores de configuração.
- [x] Revalidação seletiva com `verify --incremental` em ambiente local confiável.
  Referências inexistentes encerram a execução com erro. Cache inválido provoca
  revalidação completa. Remoções são relatadas e ainda não bloqueiam o resultado.
- [x] Explicação de suporte mínimo por inclusão com núcleo insatisfatível do Z3
  e tentativas de remoção. O resultado não promete o menor número de premissas.

**Aceite** — Alterar a retenção invalida as garantias dependentes inclusive indiretas,
preserva um módulo independente e produz o mesmo veredito de uma execução completa.
Trocar apenas espaços não invalida o contrato. Testar ciclo, exclusão, versão do solver
e arquivo de evidências truncado.

## v0.3 · Diferenças semânticas entre commits

**Uso** — `proofkiwi diff main HEAD --project examples/store/project.json` e comparação de dois diretórios locais.

- Ler arquivos de cada revisão sem trocar a branch nem executar o código do projeto.
  Registrar os dois commits e exigir um mapeamento explícito de símbolos renomeados.
- Comparar domínios antigo e novo. Procurar uma entrada que satisfaz o domínio antigo
  e fica excluída do novo. Checar também a direção inversa.
- Comparar garantias no domínio compartilhado em ambas as direções. Separar
  equivalência, fortalecimento, enfraquecimento, mudanças incomparáveis e domínio vazio.
- Reaplicar a garantia antiga à configuração nova, preservando o domínio original.
  Tratar alteração de TTL como mudança de configuração e redução da janela como
  mudança de requisito. Evitar conjugar dois valores incompatíveis do mesmo parâmetro.
- Identificar exclusões, adições e tipos incompatíveis. Emitir testemunha por perda,
  origem da premissa e revisão de referência. Ausência de mapeamento exige revisão.

**Aceite** — Detectar a redução de 720 para 359 mesmo quando os dois contratos passam
isoladamente. Aceitar `delay < ttl` e `delay <= ttl - 1` como equivalentes nos inteiros.
Exercitar garantias removidas, contratos disjuntos e alterações em ambas as direções.

## v0.4 · Recuperação de garantias

**Uso** — `proofkiwi repair projeto/project.json orders.retry_safe --allow ttl=1:1440 --protect original/project.json`.

- [x] Delimitar inteiros editáveis, unidades e pesos. Manter os outros valores fixos.
- [x] Exigir todas as garantias afetadas para cada entrada válida usando quantificação
  universal, busca binária sobre o custo e rechecagem independente de candidatos.
- [x] Reaplicar opcionalmente um manifesto de referência com `--protect`. Rejeitar
  domínios vazios, parâmetros editáveis nas premissas de entrada e vínculos ambíguos.
- [x] Distinguir proposta viável, ótimo comprovado, inviabilidade e busca inconclusiva.
  A ferramenta não escreve nas configurações, nos contratos ou nos locks durante o reparo.
- [x] Confirmar a ausência de opção de custo estritamente menor antes de declarar ótimo.
  Comparar resultados com enumeração independente em domínios pequenos.

**Aceite** — Para TTL inteiro entre 1 e 1440, com custo de aumento a partir de 360,
retornar 721. Demonstrar a falha em 720. Com teto de 700, informar inviabilidade.
Proibir reduzir a janela de reenvio como reparo de configuração.

## v0.5 · SpecVeto e revisão de requisitos

**Entregue** — [SpecVeto](docs/specveto.md) com `proofkiwi freeze` e `proofkiwi audit --base main`.

- [x] Registrar requisitos aprovados, escopo e revisão de origem. Usar uma referência
  protegida fora do controle da alteração em análise.
- [x] Bloquear remoção de garantias, redução de domínio, premissas adicionais sem
  evidência e substituição por tautologias que percam proteção.
- [x] Separar mudanças equivalentes de mudanças intencionais que exigem aprovação.
  Vincular a exceção ao conteúdo exato, justificativa, responsável e validade.
- [x] Invalidar aprovação após nova alteração do conteúdo. Auditar também a política de
  verificação e distinguir erro de configuração de regressão comprovada.

**Aceite** — Uma alteração simultânea do contrato e do lockfile no PR não substitui
a referência aprovada. Uma reformulação equivalente passa. Uma exceção vencida ou
vinculada a outro commit não autoriza a alteração.

## v0.6 · GitHub Actions e revisão de PR

**Entregue** — [Workflow reutilizável](docs/github-actions.md) e comando `proofkiwi review`.
O workflow inicial em `.github/workflows/tests.yml` testa o próprio pacote.

- [x] Obter a base e a revisão candidata por identificadores imutáveis. Usar a ferramenta
  de uma versão confiável e ler contratos do PR como dados.
- [x] Rodar com acesso de leitura, sem segredos em forks, orçamento de tempo e memória.
  Separar a publicação opcional de comentários da análise.
- [x] Gerar resumo Markdown e JSON versionado com referência, local, testemunha reduzida,
  garantias afetadas e comando de reprodução. Remover campos sensíveis.
- [x] Permitir modo informativo e modo obrigatório. Bloquear inconsistência, perda ou
  resultado inconclusivo no modo obrigatório. Testar base indisponível.

**Aceite** — Reproduzir o mesmo resultado localmente e no CI em PRs de demonstração
com alteração segura, regressão, alteração de requisito e timeout. Evitar comentários
duplicados em reexecuções e documentar a configuração de proteção da branch.

## v0.7 · Benchmark público e estudo de caso

**Entrega** — [Coleção reproduzível](benchmarks/README.md) para cachetools, HTTPX e Qinzora com comandos, rótulos e resultados brutos.

- [x] Criar 100 pares controlados, 20 por categoria. Cobrir mudanças seguras, perda de
  garantia, premissa invalidada, regressão entre módulos e equivalência sintática
  ou algébrica. Separar exemplos de desenvolvimento dos casos de avaliação.
- [x] Registrar veredito esperado e justificativa independente antes de medir. Revisar
  rótulos ambíguos e publicar casos nos quais a ferramenta falhou.
- [x] Medir falsos positivos, falsos negativos, inconclusivos, tempo mediano e p95.
  Comparar com diff textual e com rechecagem completa sem cache, no mesmo ambiente.
- [x] Criar um estudo isolado de uma política documentada do Qinzora em revisão fixa.
  Comparar decisões do modelo com resultados observados em entradas sintéticas.
  Explicitar as lacunas entre política modelada e execução real.

**Aceite** — Um checkout limpo regenera as tabelas com um comando. Cada divergência
possui reprodução individual. Publicar versões, máquina e limites de validade.
Concordância em amostras não comprova equivalência com o Qinzora inteiro.

## v0.8 · Skill para agentes

**[Uso](docs/agents.md)** — Pedir ao Codex ou Claude Code que preserve as garantias de uma tarefa.

- [x] Criar `SKILL.md` com descoberta de contratos, consulta de impacto antes da edição,
  auditoria após alteração e explicação das testemunhas.
- [x] Consumir JSON da CLI, mantendo a decisão matemática no motor. Permitir propostas
  de contratos em arquivos separados, sem promoção automática a requisitos aprovados.
- [x] Ensinar o agente a interromper alegações de sucesso em UNKNOWN, STALE, entrada
  inválida ou ausência de contrato. Mostrar explicitamente as premissas declaradas.
- [x] Documentar instalação nos dois clientes e exemplos com e sem alteração de contrato.

**Aceite** — Reproduzir a mudança de TTL, o reparo e uma tentativa de enfraquecimento
nos dois clientes. A CLI continua funcionando offline sem agente. A aprovação
permanece independente da skill.

**Validação** — Os dois clientes reconheceram a skill localmente. Os cenários foram
executados pelo script e pela CLI em ambas as estruturas de instalação, sem enviar
prompts a modelos externos.

## v0.9 · Servidor MCP local

**Entrega** — [Adaptador MCP](docs/mcp.md) por entrada e saída padrão que reutiliza o mesmo núcleo da CLI.

- [x] Expor consultas de contratos, impacto, verificação, diferenças e sugestões de reparo
  com esquemas de entrada e saída versionados.
- [x] Limitar leitura à raiz autorizada, inclusive com links simbólicos. Impor limites de
  recursos, tamanho da resposta e cancelamento. Manter operações somente de leitura.
- [x] Separar diagnósticos do protocolo e omitir conteúdo de arquivos das mensagens de erro.
- [x] Criar testes de paridade com a CLI, clientes simultâneos, encerramento e retomada.

**Aceite** — Solicitações equivalentes retornam os mesmos vereditos e testemunhas
válidas. Rejeitar caminhos externos e revisões inválidas. Nenhuma ferramenta pode
aprovar, alterar a referência ou executar comandos arbitrários.

## v1.0 · Verificação de um subconjunto de Python

**[Entrega](docs/python.md)** — Vincular garantias a funções puras e publicar o limite de cobertura.

- [x] Especificar uma gramática inicial com parâmetros inteiros e booleanos, expressões
  suportadas, atribuições locais simples, condicionais e retorno explícito.
- [x] Extrair AST sem importar o módulo. Traduzir caminhos para expressões simbólicas
  e preservar a origem de cada condição no arquivo e na linha correspondente.
- [x] Recusar chamadas externas, efeitos colaterais, laços, recursão, floats e outros nós
  fora do subconjunto. Diferenciar UNSUPPORTED de UNKNOWN e de REFUTED.
- [x] Validar a tradução com comparação contra CPython em funções controladas e
  entradas geradas. Reproduzir testemunhas em fixtures confiáveis. Investigar qualquer
  divergência antes de marcar o recurso estável.
- [x] Publicar contrato de compatibilidade da CLI, formatos estáveis, guia de migração,
  limites conhecidos, instalação a partir do pacote e resultados do benchmark.

**Aceite** — Uma mudança de `<` para `<=` em uma função real gera o caso de igualdade
com localização da linha. Uma função equivalente preserva a garantia. Uma função
com operação não suportada nunca recebe VERIFIED. A suíte de regressão e o pacote
instalado passam nos ambientes publicados.

## 1.1 · Aritmética e precisão da comparação

- [x] Verificar multiplicação por literal, divisão inteira, resto e expressões
  condicionais com os mesmos tipos do Python suportado.
- [x] Conferir sinais e arredondamento contra o CPython e verificar quatro
  funções adicionais de calendário e comparação.
- [x] Distinguir declarações removidas sem uso de dependências efetivas.
  Repetir os 100 pares sem alterar rótulos e manter os resultados anteriores.

## 1.2 · Verificação de funções em pull requests

- [x] Ler cadastro e contratos da base e comparar definições pelas árvores
  sintáticas sem executar o código do PR.
- [x] Impedir que remoções, mudança de parâmetros ou alterações de política
  sejam aceitas como uma verificação bem-sucedida.
- [x] Gerar resumo e JSON com valores ocultos por padrão no GitHub Actions.
- [x] Comparar revisões reais do HTTPX e alterações controladas em funções
  de CPython, HTTPX e Tomli em repositórios temporários.

## 1.3 · Composição de funções

- [x] Compor retornos simbólicos de auxiliares locais com argumentos posicionais.
- [x] Reavaliar funções cadastradas quando uma dependência indireta mudar.
- [x] Recusar recursão e resolução ambígua. Testar mudanças isoladas em cinco
  funções de código aberto com chamadas sintéticas.

## Critérios transversais

- Toda entrega inclui exemplo positivo, contraexemplo, caso inconclusivo ou inválido,
  teste de regressão e documentação das limitações.
- Manter o núcleo determinístico quanto ao veredito para consultas concluídas.
  Testar a validade das testemunhas sem exigir que o solver escolha sempre a mesma.
- Registrar tempo e memória antes de otimizar. Separar evolução do modelo e mudança
  do motor ao comparar resultados entre versões.
- Adiar novos solvers, painel e serviço hospedado até haver casos concretos que
  justifiquem o custo. A prioridade é verificar mudanças localmente.
