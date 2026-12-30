"""Tabelas do módulo Ferramentas (LifeGuard · Documentação).

Tudo com prefixo "ft_" para ficar separado das tabelas da escala. O
Base.metadata.create_all() que o Escala já roda no startup cria estas
tabelas sozinho na primeira vez — nada nas tabelas existentes é alterado.

Cliente e contrato ficam como campos na câmera/gravador (o IXC continua
sendo a fonte oficial de clientes; aqui é só a referência para busca).
"""
from datetime import datetime

from sqlalchemy import (
    JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
)

from app.db.models import gen_id
from app.db.session import Base


class FtAcesso(Base):
    """Permissões de cada colaborador em Ferramentas, por página/tópico.

    `permissoes` é uma lista de códigos (ver seguranca.PERMISSOES), ex.:
    ["doc.ver", "doc.editar", "referencia", "diagnostico"].
    Independe do perfil na escala. Admin do Escala sempre tem tudo.
    (Substitui a antiga tabela ft_permissoes, por nível — que pode ser
    apagada do banco, não é mais usada.)
    """
    __tablename__ = "ft_acessos"
    colaborador_id = Column(String, ForeignKey("colaboradores.id"), primary_key=True)
    permissoes = Column(JSON, nullable=False, default=list)
    atualizado_em = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    atualizado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)


class FtGravador(Base):
    __tablename__ = "ft_gravadores"
    id = Column(String, primary_key=True, default=gen_id)
    nome = Column(String, nullable=False, unique=True, index=True)  # ex: "PREF DE MARÍLIA - NVR12"
    # Onde o gravador está fisicamente:
    #   life    -> NVR Life: instalado na Life; as câmeras do cliente chegam
    #              pelo PPPoE dele até o NVR (usa porta pública por câmera)
    #   cliente -> NVR externo: instalado no cliente; acesso pelo PPPoE/IP
    #              do próprio cliente
    origem = Column(String, nullable=False, default="life", index=True)
    url_acesso = Column(String, nullable=True)
    porta_servico = Column(String, nullable=True)
    porta_publica = Column(String, nullable=True)
    dias_gravacao = Column(Integer, nullable=True)
    id_cliente_ixc = Column(String, nullable=True, index=True)
    nome_cliente = Column(String, nullable=True)
    contrato_ixc = Column(String, nullable=True, index=True)
    cidade = Column(String, nullable=True)
    pppoe = Column(String, nullable=True)
    ip_pppoe = Column(String, nullable=True)
    observacoes = Column(Text, nullable=True)
    # Gerenciamento (colunas novas — entram sozinhas pelo migracao.py)
    ativo = Column(Boolean, nullable=False, default=True, server_default="true")  # False = retirado de operação
    total_canais = Column(Integer, nullable=True)   # capacidade do NVR (16, 32, 64, 128...)
    marca = Column(String, nullable=True)           # intelbras | hikvision | outra
    url_https = Column(String, nullable=True)       # url_acesso continua sendo o acesso HTTP
    porta_rtsp = Column(String, nullable=True)      # porta pública que leva à 554 do NVR
    criado_em = Column(DateTime, default=datetime.utcnow)
    atualizado_em = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class FtCamera(Base):
    __tablename__ = "ft_cameras"
    __table_args__ = (UniqueConstraint("gravador_id", "canal", name="uq_ft_camera_gravador_canal"),)

    id = Column(String, primary_key=True, default=gen_id)
    tipo = Column(String, nullable=False)  # nvr | lifeguard

    # NVR
    gravador_id = Column(String, ForeignKey("ft_gravadores.id"), nullable=True, index=True)
    canal = Column(Integer, nullable=True)
    numero_cam = Column(String, nullable=True)

    # LifeGuard
    lg_id = Column(String, nullable=True, unique=True, index=True)
    porta_lifeguard = Column(String, nullable=True)
    porta_monitoramento = Column(String, nullable=True)
    link_provisionamento = Column(String, nullable=True)

    nome = Column(String, nullable=False)
    descricao_local = Column(String, nullable=True)

    id_cliente_ixc = Column(String, nullable=True, index=True)
    nome_cliente = Column(String, nullable=True, index=True)
    contrato_ixc = Column(String, nullable=True, index=True)
    cidade = Column(String, nullable=True, index=True)
    pppoe = Column(String, nullable=True)
    ip_pppoe = Column(String, nullable=True)
    porta_publica = Column(String, nullable=True)

    ip = Column(String, nullable=True, index=True)
    porta = Column(String, nullable=True)
    mac = Column(String, nullable=True, index=True)  # sempre AA:BB:CC:DD:EE:FF
    modelo = Column(String, nullable=True)
    compressao = Column(String, nullable=True)
    firmware = Column(String, nullable=True)
    dias_gravacao = Column(Integer, nullable=True)
    # Situação da câmera: online | offline | desconhecido. Vem do diagnóstico
    # do LifeGuard (ou de quem editar). Obs.: o "STATUS CANAL" da planilha
    # significava canal ocupado/livre, não câmera funcionando — por isso a
    # importação entra tudo como "desconhecido". Canal livre é calculado.
    status = Column(String, nullable=False, default="desconhecido")
    observacoes = Column(Text, nullable=True)

    # Foto da documentação — UMA por câmera. Atualizar substitui o arquivo.
    foto_arquivo = Column(String, nullable=True)
    foto_em = Column(DateTime, nullable=True)
    foto_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    foto_bytes = Column(Integer, nullable=True)

    origem_importacao = Column(String, nullable=True)  # aba da planilha de onde veio
    criado_em = Column(DateTime, default=datetime.utcnow)
    atualizado_em = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    atualizado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)


class FtCredencial(Base):
    """Usuário/senha de acesso a um gravador (ou a uma câmera LifeGuard).
    A senha é guardada CIFRADA (Fernet) — dá para ler de volta só com a
    chave do .env, e cada leitura entra no audit_log."""
    __tablename__ = "ft_credenciais"
    id = Column(String, primary_key=True, default=gen_id)
    gravador_id = Column(String, ForeignKey("ft_gravadores.id"), nullable=True, index=True)
    camera_id = Column(String, ForeignKey("ft_cameras.id"), nullable=True, index=True)
    usuario = Column(String, nullable=False)
    # Em NVR Life (compartilhado por vários clientes) cada cliente tem o
    # próprio usuário: aqui fica de qual cliente é. Vazio = usuário geral
    # do gravador (ex.: monitoramento), mostrado em todas as câmeras dele.
    nome_cliente = Column(String, nullable=True)
    senha_cifrada = Column(Text, nullable=True)
    ordem = Column(Integer, nullable=False, default=0)
    criado_em = Column(DateTime, default=datetime.utcnow)


# ------------------------------------------------------ Acessos do setor

class FtAcessoSecao(Base):
    """Seção da página Acessos do setor (Suporte geral, Telefonia, Equipamentos...).
    tipo "equipamentos" muda só a exibição: usuários possíveis + senhas para tentar."""
    __tablename__ = "ft_acesso_secoes"
    id = Column(String, primary_key=True, default=gen_id)
    nome = Column(String, nullable=False, unique=True)
    tipo = Column(String, nullable=False, default="links")   # links | equipamentos
    ordem = Column(Integer, nullable=False, default=0)
    criado_em = Column(DateTime, default=datetime.utcnow)


class FtAcessoItem(Base):
    """Sistema, link ou tipo de equipamento. Link e descrição são opcionais.
    Quem criou edita/exclui; os demais só com "acessos.gerenciar" (ou admin)."""
    __tablename__ = "ft_acesso_itens"
    id = Column(String, primary_key=True, default=gen_id)
    secao_id = Column(String, ForeignKey("ft_acesso_secoes.id"), nullable=True, index=True)  # vazio só em item excluído de seção apagada
    nome = Column(String, nullable=False)
    link = Column(String, nullable=True)
    descricao = Column(Text, nullable=True)
    ordem = Column(Integer, nullable=False, default=0)
    criado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow)
    atualizado_em = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    atualizado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    excluido_em = Column(DateTime, nullable=True, index=True)
    excluido_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)


class FtAcessoCred(Base):
    """Uma linha de acesso dentro do item: usuário e/ou senha + observação
    (ex.: "Usuário N2", "Intelbras W5"). A senha fica CIFRADA (Fernet, mesma
    chave das senhas dos gravadores) e só sai por /revelar, com auditoria.
    Posse POR LINHA: qualquer um acrescenta; cada um altera as suas."""
    __tablename__ = "ft_acesso_creds"
    id = Column(String, primary_key=True, default=gen_id)
    item_id = Column(String, ForeignKey("ft_acesso_itens.id"), nullable=False, index=True)
    usuario = Column(String, nullable=True)
    senha_cifrada = Column(Text, nullable=True)
    rotulo = Column(String, nullable=True)
    ordem = Column(Integer, nullable=False, default=0)
    criado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow)
    atualizado_em = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    atualizado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    excluido_em = Column(DateTime, nullable=True, index=True)
    excluido_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)


# ------------------------------------------------- Passagem de plantão (12x36)

class FtPassagem(Base):
    """Passagem de bastão de um plantão (ex.: Monitoramento 12x36, 07–19 / 19–07).

    Quem sai registra o que houve e o que ficou pendente; quem entra dá
    "ciência". As pendências ficam em FtPendencia e continuam abertas de um
    plantão para o outro até alguém dar baixa — não é preciso repetir.
    """
    __tablename__ = "ft_passagens"
    __table_args__ = (UniqueConstraint("autor_id", "data", "turno", name="uq_ft_passagem_autor_data_turno"),)

    id = Column(String, primary_key=True, default=gen_id)
    autor_id = Column(String, ForeignKey("colaboradores.id"), nullable=False, index=True)
    equipe = Column(String, nullable=True, index=True)          # setor do autor no momento do registro
    data = Column(Date, nullable=False, index=True)              # dia em que o plantão COMEÇOU
    turno = Column(String, nullable=False, default="diurno")     # diurno | noturno
    horario_inicio = Column(String, nullable=False, default="07:00")
    horario_fim = Column(String, nullable=False, default="19:00")
    resumo = Column(Text, nullable=False)                        # o que aconteceu no plantão
    recados = Column(Text, nullable=True)                        # recado geral para o próximo plantão
    # Categorias em que a pessoa confirmou "nada pendente" (ex.: ["prtg", "zammad"])
    sem_pendencia = Column(JSON, nullable=False, default=list)
    enviado_em = Column(DateTime, default=datetime.utcnow, index=True)
    editado_em = Column(DateTime, nullable=True)
    ciencia_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    ciencia_em = Column(DateTime, nullable=True)


class FtPendencia(Base):
    """Item que ficou para o próximo plantão ou para o horário comercial."""
    __tablename__ = "ft_pendencias"

    id = Column(String, primary_key=True, default=gen_id)
    passagem_id = Column(String, ForeignKey("ft_passagens.id"), nullable=False, index=True)
    categoria = Column(String, nullable=False, index=True)       # prtg | ixc | zammad | projeto | outro
    referencia = Column(String, nullable=True)                   # sensor, nº do atendimento, nº do ticket, projeto
    descricao = Column(Text, nullable=False)
    para = Column(String, nullable=False, default="horario_comercial")  # horario_comercial | proximo_plantao
    prioridade = Column(String, nullable=False, default="normal")       # normal | alta
    link = Column(String, nullable=True)
    status = Column(String, nullable=False, default="aberta", index=True)  # aberta | resolvida
    # Acompanhamento: [{"em": iso, "por_id": "...", "texto": "..."}]
    historico = Column(JSON, nullable=False, default=list)
    criada_em = Column(DateTime, default=datetime.utcnow)
    criada_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    resolvida_em = Column(DateTime, nullable=True)
    resolvida_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    resolucao = Column(Text, nullable=True)


class FtAnexo(Base):
    """Imagem/print anexado na passagem, numa pendência, num comentário ou na
    baixa. O arquivo fica no disco (pasta de fotos/passagem); aqui só o nome.
    Sobe antes de a passagem ser enviada (fica "solto", sem vínculo) e é
    vinculado ao salvar; solto há mais de 1 dia é apagado sozinho."""
    __tablename__ = "ft_anexos"

    id = Column(String, primary_key=True, default=gen_id)
    passagem_id = Column(String, ForeignKey("ft_passagens.id"), nullable=True, index=True)
    pendencia_id = Column(String, ForeignKey("ft_pendencias.id"), nullable=True, index=True)
    contexto = Column(String, nullable=True)   # passagem | pendencia | comentario | resolucao (None = solto)
    arquivo = Column(String, nullable=False)
    nome = Column(String, nullable=True)       # nome original do arquivo (ou "print")
    bytes = Column(Integer, nullable=True)
    largura = Column(Integer, nullable=True)
    altura = Column(Integer, nullable=True)
    criado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow)


class FtSolicitacao(Base):
    """Pedido de técnico (só leitura) para o N2: alteração de dados ou foto
    nova. Nada muda na documentação até o N2 tratar o pedido."""
    __tablename__ = "ft_solicitacoes"
    id = Column(String, primary_key=True, default=gen_id)
    camera_id = Column(String, ForeignKey("ft_cameras.id"), nullable=True, index=True)  # vazio se a câmera foi excluída
    camera_nome = Column(String, nullable=True)       # "foto" do nome no momento do pedido
    tipo = Column(String, nullable=False)              # dados | trocada | removida | foto | outro
    texto = Column(Text, nullable=True)
    foto_arquivo = Column(String, nullable=True)       # foto anexada pelo técnico (não é a da documentação)
    status = Column(String, nullable=False, default="aberta", index=True)  # aberta | resolvida | recusada
    resposta = Column(Text, nullable=True)
    criado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True, index=True)
    criado_em = Column(DateTime, default=datetime.utcnow, index=True)
    tratado_por_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    tratado_em = Column(DateTime, nullable=True)


# ------------------------------------------------------ Procedimentos (POPs)
class FtPop(Base):
    """Um PDF de procedimento, enviado pelo PC do Caio a partir da pasta do
    OneDrive (que espelha o SharePoint). "caminho" é relativo à pasta
    "03 - Procedimentos Operacionais" e é a chave da sincronização."""
    __tablename__ = "ft_pops"
    id = Column(String, primary_key=True, default=gen_id)
    caminho = Column(String, nullable=False, unique=True, index=True)
    pasta = Column(String, nullable=True)
    codigo = Column(String, nullable=True, index=True)
    titulo = Column(String, nullable=False)
    versao = Column(String, nullable=True)
    tamanho = Column(Integer, nullable=True)
    modificado = Column(String, nullable=True)   # data do arquivo no PC (segundos Unix, como texto)
    sha256 = Column(String, nullable=True)
    paginas = Column(Integer, nullable=True)
    erro = Column(Text, nullable=True)           # falha na leitura do PDF (o arquivo fica, sem trechos)
    sincronizado_em = Column(DateTime, default=datetime.utcnow)


class FtPopTrecho(Base):
    """Pedaço de um POP (uma seção ou parte dela) com os prints daquela parte."""
    __tablename__ = "ft_pop_trechos"
    id = Column(String, primary_key=True, default=gen_id)
    pop_id = Column(String, ForeignKey("ft_pops.id"), nullable=False, index=True)
    ordem = Column(Integer, nullable=False)
    pagina = Column(Integer, nullable=True)
    secao = Column(String, nullable=True)
    texto = Column(Text, nullable=False)
    imagens = Column(JSON, nullable=True)        # nomes dos arquivos .jpg na pasta dos POPs


class FtPopSync(Base):
    """Registro de cada rodada de sincronização (9h no PC)."""
    __tablename__ = "ft_pop_syncs"
    id = Column(String, primary_key=True, default=gen_id)
    em = Column(DateTime, default=datetime.utcnow)
    maquina = Column(String, nullable=True)
    total = Column(Integer, nullable=True)
    enviados = Column(Integer, nullable=True)
    removidos = Column(Integer, nullable=True)
    erros = Column(JSON, nullable=True)


class FtPopBusca(Base):
    """Perguntas feitas na busca: as que não acham nada mostram que POP falta."""
    __tablename__ = "ft_pop_buscas"
    id = Column(String, primary_key=True, default=gen_id)
    colaborador_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    termo = Column(String, nullable=False)
    resultados = Column(Integer, nullable=False, default=0)
    em = Column(DateTime, default=datetime.utcnow)


# ------------------------------------------------------ Análise de O.S.
class FtOsAnalise(Base):
    """Uma O.S. da agenda da assistência técnica: retrato da planilha, textos do
    IXC e a análise do suporte antes da visita. A chave é o número da O.S., que é
    o mesmo na planilha e no IXC."""
    __tablename__ = "ft_os_analises"
    id = Column(String, primary_key=True, default=gen_id)
    os_id = Column(String, nullable=False, unique=True, index=True)
    # agenda (planilha) — atualizado a cada consulta
    regiao = Column(String, nullable=False)                 # aba: MIA | GAR | PPA
    cliente = Column(String, nullable=True)
    ftth = Column(String, nullable=True)
    ftth_chave = Column(String, nullable=True, index=True)  # "MIA FTTH 120": mesma caixa
    nomenclatura = Column(String, nullable=True)
    data_visita = Column(Date, nullable=False, index=True)
    periodo = Column(String, nullable=True)
    data_abertura = Column(Date, nullable=True)
    tecnico_agenda = Column(String, nullable=True)
    reincidencia = Column(String, nullable=True)
    observacao_agenda = Column(Text, nullable=True)
    status_cop = Column(String, nullable=True)
    # IXC — só texto (automático às 9h e 15h, ou colado à mão)
    abertura_desc = Column(Text, nullable=True)
    abertura_por = Column(String, nullable=True)
    abertura_motivo = Column(String, nullable=True)
    tec_desc = Column(Text, nullable=True)
    tec_por = Column(String, nullable=True)
    tec_diag = Column(String, nullable=True)
    baixada_em = Column(Date, nullable=True, index=True)
    ixc_em = Column(DateTime, nullable=True)
    # análise do suporte
    situacao = Column(String, nullable=False, default="pendente", index=True)  # pendente | em_analise | concluida
    analista_id = Column(String, ForeignKey("colaboradores.id"), nullable=True)
    assumida_em = Column(DateTime, nullable=True)
    preenchimento = Column(String, nullable=True)           # sim | nao
    normalizou = Column(String, nullable=True)              # sim | nao | duvida
    massiva = Column(String, nullable=True)                 # sim | nao | duvida
    contato = Column(String, nullable=True)                 # normal | com_problema | sem_contato
    observacao = Column(Text, nullable=True)
    resultado = Column(String, nullable=True)               # sem_visita | manter_visita | massiva
    concluida_em = Column(DateTime, nullable=True, index=True)
    criado_em = Column(DateTime, default=datetime.utcnow)


class FtOsContato(Base):
    """Contato com o cliente de uma O.S. analisada. Fica separado da análise porque
    pode ser outra pessoa: a madrugada valida e o pessoal do dia liga."""
    __tablename__ = "ft_os_contatos"
    id = Column(String, primary_key=True, default=gen_id)
    os_id = Column(String, nullable=False, index=True)
    colaborador_id = Column(String, ForeignKey("colaboradores.id"), nullable=False)
    resultado = Column(String, nullable=False)              # normal | insatisfeito | com_problema | sem_contato
    observacao = Column(Text, nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow, index=True)


# ------------------------------------------------------- Produtividade
class FtProdAnotacao(Base):
    """Informação que a supervisão registra na produtividade de uma pessoa, ligada a um dia.
    Cada uma gera um aviso (painel + Teams individual); a leitura é a do próprio aviso."""
    __tablename__ = "ft_prod_anotacoes"
    id = Column(String, primary_key=True, default=gen_id)
    colaborador_id = Column(String, ForeignKey("colaboradores.id"), nullable=False, index=True)
    data = Column(Date, nullable=False, index=True)
    texto = Column(Text, nullable=False)
    autor_id = Column(String, ForeignKey("colaboradores.id"), nullable=False)
    aviso_id = Column(String, nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow)


class FtProdAtendimento(Base):
    """Um atendimento do Comunica (favorito "Enviar produtividade"). Do cliente fica só o código, que
    é o que permite ver se ele voltou em 30 dias: sem nome, telefone ou conversa. 0/1 em vez de
    booleano porque a tela só soma. Horários no fuso de São Paulo."""
    __tablename__ = "ft_prod_atendimentos"
    protocolo = Column(String, primary_key=True)
    dia = Column(Date, nullable=False, index=True)
    hora = Column(Integer, nullable=False)
    inicio = Column(DateTime, nullable=False)
    fim = Column(DateTime, nullable=True)
    atendente = Column(String, nullable=True, index=True)   # como está no Comunica; ligado ao cadastro na leitura
    canal = Column(String, nullable=False)                  # tel | wa (WhatsApp e webchat)
    recebido = Column(Integer, nullable=False, default=0)   # 1 = o cliente abriu; 0 = o atendente abriu (ativo)
    tecnico = Column(Integer, nullable=False, default=0)    # 1 = técnico ou instalador em campo
    encerrado = Column(Integer, nullable=False, default=0)
    com_motivo = Column(Integer, nullable=False, default=0)
    avaliado = Column(Integer, nullable=False, default=0)
    nota_boa = Column(Integer, nullable=False, default=0)   # 4 ou 5
    espera = Column(Integer, nullable=True)                 # segundos na última fila
    duracao = Column(Integer, nullable=True)                # segundos do atendimento
    cliente = Column(String, nullable=True, index=True)     # código no IXC
    assuntos = Column(Text, nullable=True)                  # motivos, sem os que não dizem o problema
    suporte = Column(Integer, nullable=False, default=0)    # 1 = entra na conta do retorno em 30 dias
    voltou_mesmo = Column(Integer, nullable=False, default=0)
    voltou_outro = Column(Integer, nullable=False, default=0)


class FtProdChamado(Base):
    """Um chamado do grupo N2 do Zammad (favorito "Enviar produtividade"). Sem título, solicitante nem texto de
    e-mail: só número, dono e tempos. Horários no fuso de São Paulo."""
    __tablename__ = "ft_prod_chamados"
    numero = Column(String, primary_key=True)
    dia = Column(Date, nullable=False, index=True)
    inicio = Column(DateTime, nullable=False)
    dono = Column(String, nullable=True)                    # e-mail do responsável, o mesmo do cadastro
    primeira = Column(Integer, nullable=True)               # segundos até a 1ª resposta (ou até fechar, se não houve resposta)
    fechamento = Column(Integer, nullable=True)             # segundos até fechar
    aberto = Column(Integer, nullable=False, default=0)


class FtProdOs(Base):
    """O.S. do IXC de antes da Análise de O.S. (01/01 a 22/12/2026), importada uma vez para completar o ano na
    Produtividade. Sem cliente: só número, dia, motivo, quem abriu, quem baixou e o diagnóstico."""
    __tablename__ = "ft_prod_os"
    os_id = Column(String, primary_key=True)
    dia = Column(Date, nullable=False, index=True)
    por = Column(String, nullable=True)
    motivo = Column(String, nullable=True)
    executor = Column(String, nullable=True)
    diagnostico = Column(String, nullable=True)
