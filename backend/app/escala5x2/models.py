from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, String, Text, UniqueConstraint

from app.db.models import gen_id
from app.db.session import Base


class EscalaDia(Base):
    """Escala dia a dia (T, F, P, FC, FS, FE, FÉR...). Vem da planilha 5x2, do gerador
    automático ou de ajuste manual. Tabela nova: o create_all do startup cria sozinho."""
    __tablename__ = "escala_dia"
    __table_args__ = (UniqueConstraint("colaborador_id", "data", name="uq_escala_dia"),)
    id = Column(String, primary_key=True, default=gen_id)
    colaborador_id = Column(String, ForeignKey("colaboradores.id"), nullable=False, index=True)
    data = Column(Date, nullable=False, index=True)
    codigo = Column(String, nullable=False)
    origem = Column(String, nullable=False, default="manual")  # planilha | gerada | manual
    status = Column(String, nullable=False, default="publicada")  # rascunho (só supervisor vê) | publicada
    codigo_publicado = Column(String, nullable=True)  # o que valia antes do rascunho, enquanto ele não é publicado
    created_at = Column(DateTime, default=datetime.utcnow)


class FeriasAnalise(Base):
    """Resultado da checagem de cobertura feita quando a férias é solicitada (o supervisor lê isso)."""
    __tablename__ = "ferias_analise"
    ferias_id = Column(String, ForeignKey("ferias.id"), primary_key=True)
    nivel = Column(String, nullable=False)  # ok | atencao | inviavel | sem_escala
    resumo = Column(Text, nullable=False)
    detalhes = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class EscalaRevisao(Base):
    """Pendência: férias aprovada (ou outra mudança) exige rever a escala do período."""
    __tablename__ = "escala_revisao"
    id = Column(String, primary_key=True, default=gen_id)
    equipe = Column(String, nullable=False)
    data_inicio = Column(Date, nullable=False)
    data_fim = Column(Date, nullable=False)
    motivo = Column(Text, nullable=False)
    ferias_id = Column(String, nullable=True)
    status = Column(String, nullable=False, default="pendente")  # pendente | resolvida
    created_at = Column(DateTime, default=datetime.utcnow)
    resolvida_em = Column(DateTime, nullable=True)
