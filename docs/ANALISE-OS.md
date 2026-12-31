# Análise de O.S. (Ferramentas › Setor)

O suporte valida a O.S. **antes** da visita. Se o cliente normalizou e confirmou no teste, a visita não precisa acontecer.

> Este repositório é público: nunca coloque aqui o endereço da agenda, chaves, tokens nem dados de clientes. Tudo isso fica só no `.env` do servidor.

## Telas
- **Painel**: visitas evitadas, analisadas, pendentes, aberturas incorretas e visitas sem intervenção (por motivo e por quem abriu).
- **Fila**: O.S. da agenda, de hoje em diante. Abre só com O.S. de **ST** (nomenclatura em branco também aparece; COP, CGR e O.S. de outros setores ficam em "Todos os tipos"). **Em análise** mostra "Apenas minhas" ou "Toda a equipe". **Mesmo FTTH** junta pendentes, em análise e concluídas da mesma caixa.
- Respostas e textos são **salvos sozinhos**. Análise começada e não concluída fica na fila mesmo depois do dia da visita.
- **Retorno do técnico**: motivo, quem abriu, descrição do atendente, análise do suporte (respostas, observação e contatos), descrição do técnico, quem executou e diagnóstico.

## Permissão
Em qualquer tela com o botão **Permissões** (admin): colunas **Análise de O.S. › Consultar** e **Analisar**. Admin já tem tudo. Só quem tem **Gerenciar permissões** vê e usa: Permissões, Atualizar agenda, Importar do IXC e os botões de exportar. "Buscar no IXC" é ainda mais restrito (`ANALISE_OS_SCRIPT_USUARIO`). Os demais começam sem acesso.

## Regras
| Resultado | Quando libera |
|---|---|
| Resolvida sem visita | as três perguntas respondidas e o contato = "Testou, está normal" |
| Resolvida, falta contato | cliente normalizou, sem dúvida de massiva, e o contato = "Ligar depois (horário)" |
| Manter visita: cliente insatisfeito | contato = "Testou, está normal", com o motivo na Observação. A O.S. **continua na agenda** e aparece no Painel |
| Manter visita | cliente não normalizou, ou contato = "Ainda com problema" / "Sem contato" |
| Rede / massiva | há massiva no local = Sim |

- O contato só é pedido se o cliente normalizou ou se houver dúvida (normalizou ou massiva).
- **Falta contato** (madrugada): a O.S. validada fica nesse filtro até alguém ligar, mesmo depois da data da visita. Quem liga registra o resultado no próprio nome; a análise continua no nome de quem fez. "Não atendeu" anota a tentativa e mantém pendente. Só conta como visita evitada depois do contato.
- Se no contato o cliente ainda tiver problema (ou quiser a visita) e a O.S. já tiver saído da agenda, aparece "Reagendar com o COP" por até 7 dias.
- **Painel** (`AnaliseOsVisao.jsx`): `/painel` devolve uma linha leve por O.S. e a tela filtra e soma; todo número ou barra abre a lista das O.S. Três partes: **1. Abertura** (quem abriu), **2. Análise** (analista) e **3. Técnico** (quem executou). Clicar no nome filtra o painel; clicar no produto do macro filtra só o detalhado, com "Aplicar ao painel todo". **Visita evitada** = O.S. baixada no IXC por alguém da equipe (N1, N2, Monitoramento, coordenação), e não pelo técnico, seja qual for o diagnóstico (regra do Caio, 28/12). O nome é comparado com o cadastro do sistema, pelo setor; quem abre O.S. no IXC também conta como equipe. "SEM EXECUÇÃO" sozinho não vale: o técnico também usa depois de ir. O total do período soma baixadas, analisadas e com visita marcada. "Auditoria" é grupo próprio. "O que o técnico encontrou" vai de **produto** (pelo motivo da abertura) para **componente** e **defeito** (pelo diagnóstico): `_PRODUTOS`, `_GRUPOS` e `detalhe_diagnostico` em `analise_os.py`.
- Com **texto do técnico e diagnóstico**, a O.S. vale como **Executada** (ou "Baixada sem execução", se o diagnóstico for sem execução/ausente) mesmo que a planilha ainda não diga: sai das pendentes e dos avisos.
- "Resolvida sem visita" **não altera a planilha**. Enquanto ela não disser "Normalizada", o sistema avisa que falta marcar.
- "Sem intervenção" = diagnóstico do técnico com NORMALIZ…, SEM INTERVEN… ou IMPRODUTIV… (`_SEM_INTERVENCAO` em `analise_os.py`).
- Assumir, concluir, contato, reabrir, massiva e textos colados ficam no `audit_log`.

## Pré-análise automática (`pre_analise.py`)
Lê a descrição do atendente como se fosse o técnico: com o que está escrito, dá para testar algo? Aponta o que falta e por quê, contradições e erros de escrita. São regras fixas no próprio servidor (sem IA, nada sai dele); não grava nada e não responde pelo analista. Só confere se o assunto foi **anotado**, não se é verdade.

Cada item mostra a origem: um **POP**, **regra do suporte** (pedido do Caio em 26/12) ou **visão do técnico** (bom senso de campo, não está em POP).

| Motivo | Falta se não tiver |
|---|---|
| Todos | o que o cliente relatou; o que foi feito (se o modelo foi usado) |
| Life Guard e câmera | **IP; MAC** (regra do suporte); qual câmera; se aparece no roteador ou no ping; PoE; cabos |
| Alarme e sensor | **nome ou número; localização** (regra do suporte); a falha. O.S. da central não cobra sensor |
| LED LOS | Reports; sinal na ONU |
| Sem acesso à Internet | Reports; luzes; cabos; login; sinal na ONU |
| Sinal atenuado | valor em dBm; só o cliente ou a CTO toda |
| Lentidão e Wi-Fi | onde e em quais aparelhos; velocidade medida; sinal na ONU |
| Quedas | onde e em quais aparelhos; login/desconexão; horário ou frequência |
| TV / controle | sinal, reinício do STB, canais e TVs / pilhas, o que o controle faz |
| Substituição | marca e modelo; teste que mostrou o defeito |
| Telefonia / Life Celular | número, sentido da falha, registro / número, aparelho, chip testado |

- **Escrita** (`ESCRITA`): concordância e grafia mais comuns, com o trecho. Não pega tudo e não conta como informação faltando.
- **Confira** também avisa: motivo LED LOS com equipamento apagado (parece energia) e senha escrita na O.S. (a senha SIP não gera aviso: o técnico usa no local).
- **Modelos de abertura de 31/12/2026**: campo em branco, opção não marcada e "NÃO CONFERIDO" não contam como respondidos. Se um campo do modelo mudar de nome no IXC, ajuste `_CAMPO` em `pre_analise.py`.
- Motivo fora da tabela aparece como "Sem regra" (se nada geral faltar) e não entra na conta.
- "Confira" não conta como incompleta: sinal anotado bom com motivo de sinal ruim, desde quando ocorre, cabos no LED LOS, reincidência não marcada.
- Alarme do monitoramento (PRTG, ticket, CCO) não é cobrado de luz, cabo e tomada: não havia cliente na linha.
- Para mudar, edite `REGRAS`; vale na hora também para as O.S. antigas. Os POPs do N1 não estavam no sistema quando isto foi feito.

## Ligações (`backend/.env`)
| Variável | Para quê |
|---|---|
| `ANALISE_OS_AGENDA_URL` | endereço do Apps Script publicado (termina em `/exec`) |
| `ANALISE_OS_AGENDA_CHAVE` | a mesma chave cadastrada no Apps Script |
| `ANALISE_OS_SCRIPT_USUARIO` | e-mails, separados por vírgula, dos **únicos** usuários que veem e usam "Buscar no IXC" (script). Vazio = ninguém |
| `ANALISE_OS_IXC_TOKEN` | token de API do IXC, só leitura (`id:chave`). Vazio = descrições coladas na tela |
| `ANALISE_OS_IXC_URL` | padrão `https://ixc.life.net.br` |

- A agenda é relida no máximo uma vez por minuto. Se falhar, a tela mostra a última leitura e um aviso.
- O IXC roda às 9h e às 15h. Para mudar: tabela `configuracoes`, chave `analise_os_horarios_ixc`, valor `09:00,15:00`.
- O sistema não consulta a conexão do cliente e não grava login, senha PPPoE, telefone do cadastro nem endereço.

Conferir as ligações (só lê):
```
cd /opt/escala_app/backend && source venv/bin/activate
python -m app.ferramentas.testar_analise_os            # agenda
python -m app.ferramentas.testar_analise_os 1234567    # agenda + uma O.S. finalizada no IXC
```
Os nomes de campos do IXC vieram da API padrão e ainda **não foram testados com o IXC da Life**: rode o segundo comando assim que tiver o token e confira se algum campo aparece VAZIO.

## Importar do IXC (Retorno do técnico)
Uma vez por dia, o administrador baixa e solta na tela:
1. **PDF Detalhado** (Relatórios suporte › Relatórios O.S. › Ordens de serviço): "Abertura" vira a descrição do atendente e o último "Fechamento" vira o texto do técnico (só se a O.S. estiver finalizada).
2. **Lista de O.S.** em CSV ou XLSX, com as colunas ID, Status e Diagnóstico.

3. (Opcional) **Lista de Atendimentos** com ID, Cliente, Assunto, Criado em e Usuário: preenche **quem abriu**, pelo ID do atendimento ou, sem ele, por cliente e dia de abertura (em dúvida entre duas pessoas, fica em branco).

- **Favorito "Enviar O.S."** (`coletorIxc.js`): clicado na página do IXC, faz os mesmos passos pela tela e entrega os dados na prévia, sem baixar arquivo. Só roda com a resposta do sistema, que atende apenas o usuário de `ANALISE_OS_SCRIPT_USUARIO`; aberto por fora, para com um aviso. Antes de buscar, consulta `/importar/falta`: a busca cobre os últimos 5 dias (`DIAS_BUSCA`; se ficou mais tempo sem importar, até 10). O filtro de data é montado na própria tela do IXC, sem salvar: Atendimentos por **Criado em**, assunto "ST - " e processo diferente de 0 (sem processo não gera O.S.); O.S. por **Fechamento** e setor "téc". Os filtros salvos da pessoa só servem de reserva. Autorizado pelo TI em 24/12/2026 (a API não foi liberada por custo). Se o IXC mudar a tela, ele para com um aviso e a importação por arquivo continua valendo.
- A prévia não grava nada. Os arquivos são lidos na memória e **descartados**: não ficam no servidor, no banco nem no log.
- Só entram O.S. que estão na agenda e com o mesmo cliente. Só preenche campo vazio.
- Diagnóstico que começa com "SEM EXECUÇÃO" ou diz "AUSENTE" é um grupo próprio, separado de "Sem intervenção".
- O Painel avisa quando ninguém importou no dia (a partir das 17h).

## Banco e Nginx
- Tabelas novas `ft_os_analises` e `ft_os_contatos`, criadas sozinhas ao reiniciar. Nenhuma tabela existente muda.
- As rotas ficam em `/ferramentas/analise-os`, dentro do bloco `/ferramentas` que já existe no Nginx.
