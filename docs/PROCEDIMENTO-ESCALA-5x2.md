# Escala 5x2 (Suporte N1 e N2) — procedimento mensal

Vigência das regras: a partir de **14/12/2026** (validada desde 13/12). O Monitoramento 12x36 **não** entra aqui.

## 1. Visão geral do fluxo

```mermaid
flowchart TD
    A[Lançar o que muda a escala<br/>férias · atestados · folgas · mudança de equipe · feriados] --> B[Gestão → Escala automática<br/>equipe + 1ª segunda-feira + 3 meses]
    B --> C[Gerar rascunho<br/>só admin/supervisor enxergam]
    C --> D{Violações<br/>de gravidade alta?}
    D -- sim --> E[Outra variação<br/>ou lançar o que faltava e gerar de novo]
    E --> C
    D -- não --> F[Conferir a grade<br/>e a lista de pontos para conferir]
    F --> G[Publicar]
    G --> H[Equipe recebe aviso<br/>cronograma passa a mostrar a escala]
    H --> I[Dia a dia: pedido de folga é validado na hora<br/>férias vão ao supervisor com análise de cobertura]
    I -->|férias aprovadas| J[Aparece em 'Escala a revisar']
    J --> B
```

Regra de ouro: **nada chega ao colaborador antes de você clicar em Publicar.** O rascunho é só para supervisor/admin.

## 2. Rotina de cada mês (exemplo: fevereiro/2027)

**Antes de gerar (de preferência 2 semanas antes do mês):**
1. **Férias**: confirme que todas as férias do período estão lançadas e aprovadas (Solicitações → Férias).
2. **Atestados e folgas** já combinados (Solicitações → Atestados / Aprovações). Folga sindicato aprovada entra como FS.
3. **Feriados**: confira em Operação → Feriados. Feriado e ponto facultativo são coisas diferentes: só **obrigatório** conta na escala; facultativo (Carnaval, Corpus Christi) é ignorado.
4. **Equipe**: quem mudou de setor precisa estar com a equipe certa em Gestão → Colaboradores. Ex.: Pedro, João, Kelvin e Luiz saem do N1 em 04/01 — o N1 de fevereiro tem 8 pessoas (7 analistas + Carlos).
5. **Horários**: entrada/saída e período (turno) de cada pessoa corretos no cadastro. O gerador separa Matutino × Vespertino pelo turno.

**Gerando:**
1. Gestão → **Escala automática**.
2. Escolha a equipe (N1 e depois N2), **início = uma segunda-feira** (ex.: 01/02/2027), **meses = 3**.
3. **Gerar rascunho**. Leva alguns segundos.
4. Leia o resumo:
   - 🔴 **alta** (cobertura abaixo do mínimo, mais de 5 dias seguidos): precisa ser 0. Se aparecer, use **Outra variação** ou lance o que faltava (férias, atestado) e gere de novo.
   - 🟠 **média** (sem FDS completo no mês, dois domingos seguidos para as mulheres, excesso em dia de quadro exato): avalie caso a caso.
   - ⚪ **baixa** (semana com 1 ou 3 folgas): é a exceção prevista — o gerador compensa nas outras semanas para fechar média de 2.
5. Confira a grade (F = folga, tracejado = rascunho). Use "Resumo por pessoa" para ver sábados/domingos trabalhados e FDS completos.
6. **Publicar escala** (pede confirmação). A equipe recebe aviso.

**Depois de publicada:**
- Pedido de folga do colaborador é validado na hora (pode / não pode / alternativas de dia).
- Pedido de férias vai direto ao supervisor com análise de cobertura. Aprovando, aparece em **Escala a revisar** → gere de novo o período afetado, confira e publique.
- Plantão/atestado que surgir depois: lance normalmente e regere a semana afetada (o que já foi publicado e confirmado manualmente não é sobrescrito).

## 3. O que o gerador aplica (regras 12/2026)

| Regra | Como é tratada |
|---|---|
| 7h12 + 1h de intervalo = 36h/semana | cadastro de horário |
| 2 folgas por semana (seg–dom) | alvo; 1 ou 3 só como exceção compensada |
| Feriado não trabalhado = **F** e conta como 1 das 2 folgas | sim — não existe folga extra |
| Feriado: sem P e sem FC (a partir de 14/12) | quem trabalha faz **T** normal |
| Cada pessoa trabalha no máximo 1 dos 2 feriados (25/12 e 01/01) | rodízio por quantidade de feriados trabalhados |
| Máx. 5 dias seguidos (inclusive na virada de mês) | penalidade muito alta |
| 1 FDS completo (sáb+dom) de folga por mês | **planejado antes** de montar as semanas |
| Mulheres (Janaina, Mayara): domingo sim/não, 2 domingos de folga/mês, 1 FDS | sim, e o FDS casa com o domingo de folga |
| Cobertura N1 / N2 por período | ver tabela abaixo; domingo e feriado são **exatos** (N2 também o sábado) |
| Carlos: seg–sex (inclusive feriado), folga sáb/dom; fora da contagem do vespertino | pessoa fixa |
| Hugo folga em 01/01 e 02/01 | configuração `folgas_fixas` |
| Lideranças, CRL e jovem aprendiz | fora do rodízio (seg–sex, FE em feriado) |

**Cobertura mínima por período (matutino / vespertino):**

| Dia | N1 até 03/01 | N1 a partir de 04/01 | N2 |
|---|---|---|---|
| Útil | 4 / 3 (3 no matutino com férias) | 2 / 3 | 3 / 3 (2 com férias) |
| Sábado | 2 / 2 | 2 / 2 | exato 2 / 2 |
| Domingo | exato 2 / 2 | exato 2 / 2 | exato 1 / 1 |
| Feriado | exato 2 / 2 | exato 2 / 2 | exato 1 / 1 |

Para mudar números (ex.: quando a equipe crescer), o gerador lê a configuração `escala5x2_config` (tabela `configuracoes`, colunas `chave` e `valor` em JSON). Se não existir, usa os valores acima. Exemplo para ajustar a pessoa com folga combinada:

```
psql -d escala_db -c "INSERT INTO configuracoes (chave, valor) VALUES ('escala5x2_config', '{\"folgas_fixas\": {\"Hugo\": [\"2027-01-01\", \"2027-01-02\"]}}') ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor;"
```
Atenção: cada chave que você grava substitui a chave inteira (ex.: `folgas_fixas` novo apaga o anterior), então inclua tudo o que quiser manter.

## 4. Atualizar o banco com uma planilha nova (script do servidor)

Use quando a escala vier montada em planilha (como a de dez/jan), em vez de gerada pelo sistema.

1. No computador (Windows), extraia a planilha para JSON:
   `python -m app.escala5x2.extrair_planilha "Nova_Escala_5X2....xlsx"` (precisa de `pip install openpyxl`; roda dentro da pasta `backend`). Gera `backend/data/escala_5x2.json`.
2. GitHub Desktop → commit → push.
3. No servidor: `cd /opt/escala_app && git pull`
4. Rode o script: `bash deploy/atualizar-escala.sh 2026-12-14`
   - faz **backup** do banco, **simula** e mostra o relatório, **pergunta**, e só então aplica;
   - substitui o que uma importação anterior criou a partir da data (plantões/FC antigos), mantém tudo que foi lançado à mão;
   - cadastra feriados da planilha (facultativo ignorado), atualiza horário, período e almoço de cada pessoa.
   - `bash deploy/atualizar-escala.sh 2026-12-14 --sim` só simula.

## 5. Limites conhecidos

- O rascunho ainda não tem edição célula a célula: ajuste lançando férias/atestado/folga e gerando de novo, ou use "Outra variação".
- "Dia útil: evitar 2 pessoas do mesmo período de folga no mesmo dia" é só preferência (não é conferida).
- Feriado municipal e nacional têm o mesmo tratamento.
- FC pendente do plantão de 13/12 e FC/FS anteriores a 14/12 continuam sendo lançados à mão.

## 6. Nginx (fora do repositório)

O Nginx do domínio tem uma lista de prefixos que vão para a API (`location ~ ^/(auth|colaboradores|plantoes|...)`). O prefixo **`escala5x2`** precisa estar nela. Sem isso, `/escala5x2/...` volta o `index.html` do site (status 200) e o Cronograma não mostra a escala. Ao reinstalar o servidor, confira com `sudo nginx -T | grep escala5x2`.

## 7. Ajuste manual de um dia (Cronograma)

Admin e supervisor podem trocar um dia da escala 5x2 do Suporte N1/N2 sem gerar de novo: em **Operação → Cronograma**, clique na célula do colaborador, escolha **T** (trabalha) ou **F** (folga) e veja os avisos (folgas da semana ≠ 2, mais de 5 dias seguidos, cobertura abaixo do mínimo). **Salvar ajuste** vale na hora, fica como origem "manual" e é registrado no log de auditoria.

- Para **trocar** uma folga de dia, ajuste os dois dias (um vira T, o outro vira F).
- Não dá para ajustar dia de férias, atestado ou folga solicitada (FS/FC) por aqui, nem dia que esteja em rascunho do gerador.
- Folga sindicato de quem é de outro setor (ex.: Monitoramento) continua sendo lançada em Solicitações; este ajuste cobre a escala de quem cobre a falta.

## 8. Aprendizes, prioridade de folga e importação pela tela

- **Aprendiz (CIEE)** — lista em `aprendizes` na configuração (padrão: João Celso, Beatriz, Flávio). Escala fixa: seg–sex trabalha (T), sáb/dom folga (F), feriado FE. O **dia de treinamento** varia: no Cronograma clique na célula do dia e escolha **TR** (ou fixe um dia padrão em `treino_padrao`, ex.: `{"Beatriz": 2}` = quarta). Aprendiz não entra na cobertura. A importação e o gerador já criam essas linhas.
- **Folga prioriza sábado, domingo e feriado**; dia de semana só entra quando a cobertura exige (o gerador penaliza folga em dia útil).
- **Importar pela tela** (Gestão → Escala automática → Importar, admin): escolha o `.xlsx` (opcional), "Conferir com o sistema" lista dia a dia o que difere da planilha e a causa; "Simular" mostra o pareamento de nomes (planilha → sistema); "Aplicar" grava. No servidor: `bash deploy/atualizar-escala.sh 2026-12-14 --conferir`. O upload do `.xlsx` precisa do pacote `openpyxl` no venv (o script instala).

## 9. Feriado como PLANTÃO (a partir de 21/12/2026)

- O feriado volta a ser **plantão (P)** para quem trabalha, com **folga compensatória (FC)**; quem folga no feriado fica como estava. Antes (14/12) era "T sem P/FC".
- Gerador/importador: `fc_ate_plantao` passou para `2099-12-31` (P + FC em até 7 dias, folga no feriado = FE).
- Dezembro/janeiro (já importados): a lista de quem trabalhou 25/12 e 01/01 e a folga de cada um está em `backend/data/plantao_feriado_2026.json`. A folga compensatória precisa já ser F; se for T, o item é recusado e listado (a escala nunca é alterada).
- Aplicar no servidor (depois do deploy): `cd /opt/escala_app && bash deploy/plantao-feriado.sh` (simula, pede "sim", faz backup e grava). Os dias ficam como ajuste manual, a importação não desfaz.
