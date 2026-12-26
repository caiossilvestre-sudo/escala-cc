# Análise de O.S. (Ferramentas › Setor)

O suporte valida a O.S. **antes** da visita. Se o cliente normalizou e confirmou no teste, a visita não precisa acontecer.

> Este repositório é público: nunca coloque aqui o endereço da agenda, chaves, tokens nem dados de clientes. Tudo isso fica só no `.env` do servidor.

## Telas
- **Painel**: visitas evitadas, analisadas, pendentes, aberturas incorretas e visitas sem intervenção (por motivo e por quem abriu).
- **Fila**: O.S. da agenda, de hoje em diante. Abre só com O.S. de **ST** (nomenclatura em branco também aparece; COP, CGR e O.S. de outros setores ficam em "Todos os tipos"). **Em análise** mostra "Apenas minhas" ou "Toda a equipe". **Mesmo FTTH** junta pendentes, em análise e concluídas da mesma caixa.
- Respostas e textos são **salvos sozinhos**. Análise começada e não concluída fica na fila mesmo depois do dia da visita.
- **Retorno do técnico**: motivo, quem abriu, descrição do atendente, análise do suporte (respostas, observação e contatos), descrição do técnico, quem executou e diagnóstico.

## Permissão
Em qualquer tela com o botão **Permissões** (admin): colunas **Análise de O.S. › Consultar** e **Analisar**. Admin já tem tudo. Os demais começam sem acesso.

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
- **Painel** (`AnaliseOsVisao.jsx`): `/painel` devolve uma linha leve por O.S. e a tela filtra e soma; todo número ou barra abre a lista das O.S. "Visita evitada" só é confirmada quando o IXC mostra a O.S. encerrada sem o técnico ir ("SEM EXECUÇÃO - ..."). "Auditoria" é grupo próprio.
- Com **texto do técnico e diagnóstico**, a O.S. vale como **Executada** (ou "Baixada sem execução", se o diagnóstico for sem execução/ausente) mesmo que a planilha ainda não diga: sai das pendentes e dos avisos.
- "Resolvida sem visita" **não altera a planilha**. Enquanto ela não disser "Normalizada", o sistema avisa que falta marcar.
- "Sem intervenção" = diagnóstico do técnico com NORMALIZ…, SEM INTERVEN… ou IMPRODUTIV… (`_SEM_INTERVENCAO` em `analise_os.py`).
- Assumir, concluir, contato, reabrir, massiva e textos colados ficam no `audit_log`.

## Pré-análise automática (`pre_analise.py`)
Lê a descrição do atendente e aponta o que o procedimento pede e não aparece no texto. É feita por regras fixas no próprio servidor (sem IA, nada sai dele), não grava nada e não responde pelo analista. Só confere se o assunto foi **anotado**, não se é verdade.

| Motivo | Falta se não tiver | Fonte |
|---|---|---|
| Todos | o que o cliente relatou; o que foi feito (se o modelo foi usado) | campo Descrição da O.S. nos POPs |
| LED LOS | Reports; sinal na ONU (cabos: só "confira") | PG-ST141 p. 4 e 7 |
| Sem acesso à Internet | Reports; luzes; cabos; login; sinal na ONU | PG-ST141 p. 4, 6 e 7 |
| Sinal atenuado | valor em dBm; só o cliente ou a CTO toda | PG-ST144 p. 4, PG-ST141 p. 9 |
| Lentidão | Wi-Fi/cabo e aparelhos; sinal na ONU | PG-ST144 p. 3 e 4 |
| Quedas | Wi-Fi/cabo e aparelhos; login/desconexão | PG-ST143 p. 6 |
| Life Guard sem imagem | fonte ou switch PoE; cabos | PG-ST076 p. 14 |
| TV | sinal na ONU; reinício do STB | PG-ST151 p. 2 |

- Motivo fora da tabela aparece como "Sem regra" (se nada geral faltar) e não entra na conta.
- "Confira" não conta como incompleta: sinal anotado bom com motivo de sinal ruim, reincidência não marcada.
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
Uma vez por dia, quem tem **Analisar** baixa e solta na tela:
1. **PDF Detalhado** (Relatórios suporte › Relatórios O.S. › Ordens de serviço): "Abertura" vira a descrição do atendente e o último "Fechamento" vira o texto do técnico (só se a O.S. estiver finalizada).
2. **Lista de O.S.** em CSV ou XLSX, com as colunas ID, Status e Diagnóstico.

3. (Opcional) **Lista de Atendimentos** com ID, Cliente, Assunto, Criado em e Usuário: preenche **quem abriu**, pelo ID do atendimento ou, sem ele, por cliente e dia de abertura (em dúvida entre duas pessoas, fica em branco).

- **Favorito "Enviar O.S."** (`coletorIxc.js`): clicado na página do IXC, faz os mesmos passos pela tela e entrega os dados na prévia, sem baixar arquivo. Só roda com a resposta do sistema, que atende apenas o usuário de `ANALISE_OS_SCRIPT_USUARIO`; aberto por fora, para com um aviso. Antes de buscar, consulta `/importar/falta` e lê só o que falta desde a última importação (com 2 h de folga). Autorizado pelo TI em 24/12/2026 (a API não foi liberada por custo). Se o IXC mudar a tela, ele para com um aviso e a importação por arquivo continua valendo.
- A prévia não grava nada. Os arquivos são lidos na memória e **descartados**: não ficam no servidor, no banco nem no log.
- Só entram O.S. que estão na agenda e com o mesmo cliente. Só preenche campo vazio.
- Diagnóstico que começa com "SEM EXECUÇÃO" ou diz "AUSENTE" é um grupo próprio, separado de "Sem intervenção".
- O Painel avisa quando ninguém importou no dia (a partir das 17h).

## Banco e Nginx
- Tabelas novas `ft_os_analises` e `ft_os_contatos`, criadas sozinhas ao reiniciar. Nenhuma tabela existente muda.
- As rotas ficam em `/ferramentas/analise-os`, dentro do bloco `/ferramentas` que já existe no Nginx.
