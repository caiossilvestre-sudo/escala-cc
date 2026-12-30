import { useCallback, useEffect, useRef, useState } from "react";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { useIdleLogout } from "./lib/hooks";
import { api } from "./api/client";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import RelatorioEquipe from "./pages/RelatorioEquipe";
import CronogramaAdmin from "./pages/CronogramaAdmin";
import Colaboradores from "./pages/Colaboradores";
import Intervalos from "./pages/Intervalos";
import Plantoes from "./pages/Plantoes";
import Feriados from "./pages/Feriados";
import Aprovacoes from "./pages/Aprovacoes";
import MinhasFerias, { FeriasAdmin } from "./pages/Ferias";
import MeusAtestados, { AtestadosAdmin } from "./pages/Atestados";
import PainelAvisos, { AvisosAdmin } from "./pages/Avisos";
import MeusPlantoes from "./pages/MeusPlantoes";
import CronogramaEquipe from "./pages/CronogramaEquipe";
import SolicitarFolga from "./pages/SolicitarFolga";
import ChangePassword from "./pages/ChangePassword";
import Custos from "./pages/Custos";
import EscalaAuto from "./pages/EscalaAuto";
import { FerramentasPagina, MenuFerramentas, PAGINAS_LIFEGUARD, useFerramentasAcesso } from "./ferramentas";

const NAV_ADMIN = [
  { grupo: "Visão geral", itens: [
    { id: "dashboard", label: "Dashboard" },
    { id: "relatorio", label: "Relatório da equipe" },
  ] },
  { grupo: "Operação", itens: [
    { id: "cronograma", label: "Cronograma" },
    { id: "plantoes", label: "Plantões" },
    { id: "feriados", label: "Feriados" },
  ] },
  { grupo: "Solicitações", itens: [
    { id: "aprovacoes", label: "Aprovações" },
    { id: "ferias", label: "Férias" },
    { id: "atestados", label: "Atestados" },
  ] },
  { grupo: "Gestão", itens: [{ id: "colaboradores", label: "Colaboradores" }, { id: "intervalos", label: "Intervalos" }, { id: "escala-auto", label: "Escala automática" }] },
  { grupo: "Comunicação", itens: [{ id: "avisos", label: "Avisos" }] },
];
// Supervisor: só o operacional do próprio setor. Sem Feriados (política da
// empresa inteira) e sem a aba de Avisos administrativa (rotina global).
// Além de aprovar/gerenciar a própria equipe, líder/supervisor/coordenador
// também tem as próprias solicitações (folga sindicato e férias) — assim
// como um colaborador comum, só que sem "plantão" costuma ter menos opções
// disponíveis na tela de solicitar folga.
const NAV_SUPERVISOR = [
  { grupo: "Visão geral", itens: [
    { id: "dashboard", label: "Dashboard" },
    { id: "relatorio", label: "Relatório da equipe" },
  ] },
  { grupo: "Operação", itens: [
    { id: "cronograma", label: "Cronograma" },
    { id: "plantoes", label: "Plantões" },
  ] },
  { grupo: "Solicitações", itens: [
    { id: "aprovacoes", label: "Aprovações" },
    { id: "ferias", label: "Férias" },
    { id: "atestados", label: "Atestados" },
  ] },
  { grupo: "Gestão", itens: [{ id: "colaboradores", label: "Colaboradores" }, { id: "intervalos", label: "Intervalos" }, { id: "escala-auto", label: "Escala automática" }] },
  { grupo: "Minhas solicitações", itens: [
    { id: "solicitar-folga", label: "Solicitar folga" },
    { id: "minhas-ferias", label: "Minhas férias" },
  ] },
];
const NAV_COLAB = [
  { grupo: "Meu dia a dia", itens: [
    { id: "meus-plantoes", label: "Meus plantões" },
    { id: "cronograma-equipe", label: "Cronograma do setor" },
  ] },
  { grupo: "Solicitações", itens: [
    { id: "solicitar-folga", label: "Solicitar folga" },
    { id: "ferias", label: "Minhas férias" },
    { id: "atestados", label: "Meus atestados" },
  ] },
  { grupo: "Comunicação", itens: [{ id: "avisos", label: "Painel de avisos" }] },
];

// Gestão de Custos: só aparece para quem está liberado no backend (por e-mail), seja qual for o perfil.
const NAV_CUSTOS = { grupo: "Gestão de custos", itens: [
  { id: "gc-visao", label: "Visão geral dos custos" },
  { id: "gc-capacidade", label: "Capacidade e volume" },
  { id: "gc-desligamento", label: "Desligamento e reposição" },
  { id: "gc-ausencias", label: "Ausências e folgas CCT" },
  { id: "gc-cadastro", label: "Cadastro de custos" },
  { id: "gc-config", label: "Acessos e parâmetros" },
] };

// Produtividade: para a gestão é um submenu de "Gestão"; para o colaborador, um grupo próprio acima de Ferramentas.
const PROD_GESTAO = { id: "produtividade", label: "Produtividade", sub: [
  { id: "ft-produtividade", label: "Individual" },
  { id: "ft-produtividade-equipe", label: "Equipe" },
  { id: "ft-produtividade-dados", label: "Atualizar dados", so: "ft.admin" },
] };
const NAV_MINHA_PROD = { grupo: "Produtividade", itens: [{ id: "ft-produtividade", label: "Minha produtividade" }] };

// Grupos que abrem/fecham (menu suspenso). "Visão geral" / "Meu dia a dia" ficam sempre abertos
// e "Comunicação" fica fixa no rodapé da barra lateral.
const GRUPOS_FIXOS = ["Visão geral", "Meu dia a dia", "Produtividade"];
const GRUPO_RODAPE = "Comunicação";

/** Item do menu que abre outras páginas (ex.: Gestão › Produtividade › Individual, Equipe). */
function ItemComSub({ item, activeTab, onIr }) {
  const temAtivo = item.sub.some((i) => i.id === activeTab);
  const [aberto, setAberto] = useState(temAtivo);
  useEffect(() => { if (temAtivo) setAberto(true); }, [temAtivo]);
  return (
    <>
      <button type="button" className="nav-sub-pai" aria-expanded={aberto} onClick={() => setAberto((a) => !a)}>
        {item.label}
        <svg className={"seta" + (aberto ? " aberta" : "")} width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {aberto && (
        <div className="ft-menu-filhos">
          {item.sub.map((i) => <button key={i.id} type="button" className={activeTab === i.id ? "active" : ""} aria-current={activeTab === i.id ? "page" : undefined} onClick={() => onIr(i.id)}>{i.label}</button>)}
        </div>
      )}
    </>
  );
}

function GrupoNav({ secao, activeTab, onIr }) {
  const fixo = GRUPOS_FIXOS.includes(secao.grupo);
  const temAtivo = secao.itens.some((i) => i.id === activeTab || i.sub?.some((x) => x.id === activeTab));
  const [aberto, setAberto] = useState(temAtivo);
  // ao navegar para uma página do grupo (ex.: pelo Dashboard), ele abre sozinho
  useEffect(() => { if (temAtivo) setAberto(true); }, [temAtivo]);
  const mostrar = fixo || aberto;
  return (
    <div className="nav-group">
      {fixo ? (
        <div className="nav-group-label">{secao.grupo}</div>
      ) : (
        <button type="button" className="nav-group-toggle" aria-expanded={aberto} onClick={() => setAberto((a) => !a)}>
          {secao.grupo}
          <svg className={"seta" + (aberto ? " aberta" : "")} width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
        </button>
      )}
      {mostrar && secao.itens.map((item) => (item.sub ? (
        <ItemComSub key={item.id} item={item} activeTab={activeTab} onIr={onIr} />
      ) : (
        <button key={item.id} className={activeTab === item.id ? "active" : ""} onClick={() => onIr(item.id)}>{item.label}</button>
      )))}
    </div>
  );
}

const ROLE_LABEL = { admin: "Administrador", visualizador: "Visualizador (só leitura)", supervisor: "Supervisor", colaborador: "Colaborador", ferramentas: "Somente Ferramentas" };
const TIPO_ICONE = { aniversario: "🎉", aniversario_trabalho: "🎊", mensal: "📅", semanal: "📌", cobranca: "⏰", passagem_entrada: "📋", produtividade_atualizacao: "📊", produtividade_semana: "📈", produtividade_semana_teste: "📈" };

/** Mostra os avisos ainda não lidos assim que a pessoa loga — em vez de ela
 * precisar lembrar de abrir a aba "Avisos". Fica fora do <fieldset> pra
 * funcionar mesmo pro visualizador (marcar como lido é uma ação inofensiva,
 * não uma edição de dado operacional). */
function AvisosPopup({ userId }) {
  const [avisos, setAvisos] = useState([]);
  const [mostrar, setMostrar] = useState(false);
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    if (!userId) return;
    let cancelado = false;
    api.get("/avisos").then((lista) => {
      if (cancelado) return;
      // Importante: admin recebe TODOS os avisos nessa rota (pra gerenciar em
      // Avisos), mas o popup é sobre "avisos que EU preciso ler" — então
      // filtra sempre pelo próprio id, senão o admin veria (e marcaria como
      // lido) o aviso de outra pessoa sem ela nunca ter visto de verdade.
      const meusNaoLidos = (lista || []).filter((a) => a.colaborador_id === userId && !a.lido);
      if (meusNaoLidos.length > 0) {
        setAvisos(meusNaoLidos);
        setMostrar(true);
        // Cada aviso que efetivamente aparece aqui conta como "1 exibição" —
        // depois de 3 exibições sem a pessoa marcar como lido manualmente, o
        // sistema considera lido sozinho e para de mostrar.
        meusNaoLidos.forEach((a) => { api.post(`/avisos/${a.id}/marcar-exibido`).catch(() => {}); });
      }
    }).catch(() => {});
    return () => { cancelado = true; };
  }, [userId]);

  if (!mostrar || avisos.length === 0) return null;

  const marcarTodosLidos = async () => {
    setEnviando(true);
    for (const a of avisos) {
      try { await api.post(`/avisos/${a.id}/marcar-lido`); } catch (e) { /* segue mesmo se uma falhar */ }
    }
    setEnviando(false);
    setMostrar(false);
  };

  return (
    <div style={{ position: "fixed", inset: 0, background: "rgba(20,22,28,.5)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 200, padding: 16 }}>
      <div style={{ background: "white", borderRadius: 14, padding: 22, maxWidth: 440, width: "100%", maxHeight: "80vh", overflowY: "auto", boxShadow: "0 20px 60px rgba(0,0,0,.25)" }}>
        <div style={{ fontWeight: 700, fontSize: 15 }}>
          {avisos.length === 1 ? "Você tem 1 aviso novo" : `Você tem ${avisos.length} avisos novos`}
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 10, margin: "14px 0" }}>
          {avisos.map((a) => (
            <div key={a.id} style={{ border: "1px solid var(--border)", borderRadius: 10, padding: 12, background: a.tipo === "aniversario" ? "#FFF7F0" : "#FAFBFC" }}>
              <div style={{ fontSize: 13, lineHeight: 1.5, whiteSpace: "pre-line" }}>{TIPO_ICONE[a.tipo] || "🔔"} {a.mensagem}</div>
            </div>
          ))}
        </div>
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
          <button className="btn btn-ghost" onClick={() => setMostrar(false)}>Ver depois</button>
          <button className="btn btn-primary" disabled={enviando} onClick={marcarTodosLidos}>Marcar como lidos</button>
        </div>
      </div>
    </div>
  );
}

// A aba aberta fica no endereço (ex.: .../#lg-documentacao): atualizar a
// página (F5) continua na mesma aba, e o "voltar" do navegador também funciona.
const lerAbaDoEndereco = () => decodeURIComponent(window.location.hash.replace(/^#/, "")) || null;

function Shell() {
  const { user, loading, logout } = useAuth();
  const [tab, setTabState] = useState(lerAbaDoEndereco);
  const setTab = useCallback((t) => {
    if (t) {
      if (lerAbaDoEndereco() === t) setTabState(t);
      else window.location.hash = t; // o hashchange abaixo atualiza a aba
    } else {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      setTabState(null);
    }
  }, []);
  useEffect(() => {
    const aoMudar = () => setTabState(lerAbaDoEndereco());
    window.addEventListener("hashchange", aoMudar);
    return () => window.removeEventListener("hashchange", aoMudar);
  }, []);

  const isAdmin = user?.role === "admin";
  const isViewer = user?.role === "visualizador";
  const isSupervisor = user?.role === "supervisor";
  const isFerr = user?.role === "ferramentas"; // só o módulo Ferramentas, sem nada da escala
  // Visualizador enxerga as mesmas telas do admin — só não consegue submeter nada.
  const showAdminPages = isAdmin || isViewer;

  // Só volta para a página inicial quando o perfil muda (sair/entrar com outro
  // usuário) — não no carregamento da página, para o F5 manter a aba.
  const perfilAnterior = useRef(undefined);
  useEffect(() => {
    const atual = user?.role;
    if (perfilAnterior.current !== undefined && perfilAnterior.current !== atual) setTab(null);
    perfilAnterior.current = atual;
  }, [user?.role, setTab]);
  useIdleLogout(logout, 15 * 60 * 1000, !!user);
  const ft = useFerramentasAcesso(user?.colaborador_id);
  const [custosOk, setCustosOk] = useState(false);
  useEffect(() => {
    if (!user || user.role === "ferramentas") { setCustosOk(false); return; }
    api.get("/custos/acesso").then((r) => setCustosOk(!!r.permitido)).catch(() => setCustosOk(false));
  }, [user?.colaborador_id, user?.role]);

  if (loading) return null;
  if (!user) return <Login />;

  const navPerfil = isFerr ? [] : showAdminPages ? NAV_ADMIN : isSupervisor ? NAV_SUPERVISOR : NAV_COLAB;
  const gereProd = ft.tem("produtividade.gerenciar");
  const prodGestao = { ...PROD_GESTAO, sub: PROD_GESTAO.sub.filter((i) => !i.so || ft.tem(i.so)) };
  const navBase = !ft.tem("produtividade.ver") ? navPerfil
    : !gereProd ? [...navPerfil, NAV_MINHA_PROD]
      : navPerfil.some((g) => g.grupo === "Gestão")
        ? navPerfil.map((g) => (g.grupo === "Gestão" ? { ...g, itens: [...g.itens, prodGestao] } : g))
        : [...navPerfil, { grupo: "Produtividade", itens: prodGestao.sub }];
  // As telas de custos entram dentro do grupo "Gestão" (ou viram o grupo, se o perfil não tiver um).
  const nav = !custosOk ? navBase
    : navBase.some((g) => g.grupo === "Gestão")
      ? navBase.map((g) => (g.grupo === "Gestão" ? { ...g, itens: [...g.itens, ...NAV_CUSTOS.itens] } : g))
      : [...navBase, NAV_CUSTOS];
  const primeiroItem = isFerr ? PAGINAS_LIFEGUARD.find((p) => ft.tem(p.permissao))?.id : nav[0]?.itens[0]?.id;
  // Aba do endereço que não existe para este perfil -> página inicial
  const abaValida = tab && (tab === "senha" || tab.startsWith("lg-") || tab.startsWith("ft-") || nav.some((s) => s.itens.some((i) => i.id === tab)));
  const activeTab = abaValida ? tab : (primeiroItem || (isFerr ? "senha" : "dashboard"));

  return (
    <div className="app-shell">
      {!isFerr && <AvisosPopup userId={user.colaborador_id} />}
      <aside className="sidebar">
        <div className="sidebar-logo">
          <div className="mark">ST</div>
          <div><div className="name display">Suporte Técnico</div><div className="sub">Sistemas</div></div>
        </div>
        <div className="sidebar-user">
          <div className="name">{user.nome}</div>
          <div className="role">{ROLE_LABEL[user.role] || user.role}{user.equipe ? ` · ${user.equipe}` : ""}</div>
        </div>
        <nav className="nav">
          {nav.filter((g) => g.grupo !== GRUPO_RODAPE).map((secao) => (
            <GrupoNav key={secao.grupo} secao={secao} activeTab={activeTab} onIr={setTab} />
          ))}
          <MenuFerramentas acesso={ft} ativo={activeTab} onIr={setTab} />
        </nav>
        <div className="sidebar-footer">
          {nav.filter((g) => g.grupo === GRUPO_RODAPE).map((secao) => (
            <div key={secao.grupo} className="nav nav-rodape">
              <div className="nav-group-label">{secao.grupo}</div>
              {secao.itens.map((item) => (
                <button key={item.id} className={activeTab === item.id ? "active" : ""} onClick={() => setTab(item.id)}>{item.label}</button>
              ))}
            </div>
          ))}
          <div className="nav-footnote">
            {isAdmin && "Você cadastra pessoas, plantões, aprova folgas, férias e atestados — em todos os setores."}
            {isViewer && "Você enxerga tudo, mas não consegue cadastrar, aprovar ou alterar nada — acesso só de leitura."}
            {isSupervisor && `Você gerencia colaboradores, plantões, folgas, férias e atestados — só ${user.equipes_gerenciadas?.length > 1 ? `dos setores: ${user.equipes_gerenciadas.join(", ")}` : `do seu setor (${user.equipe})`}. Em "Minhas solicitações" você também pede sua própria folga (sindicato) e férias.`}
            {isFerr && "Você tem acesso apenas às Ferramentas liberadas para o seu usuário."}
            {!isAdmin && !isViewer && !isSupervisor && !isFerr && "Você consulta seus plantões e solicita folgas/férias — a aprovação é do admin."}
          </div>
          <button className={activeTab === "senha" ? "active" : ""} onClick={() => setTab("senha")}>Trocar senha</button>
          <button onClick={logout} className="sair">Sair</button>
        </div>
      </aside>

      <main className="main">
        {isViewer && (
          <div style={{ background: "#EEF0F3", borderBottom: "1px solid var(--border)", padding: "8px 26px", fontSize: 12, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
            👁️ Modo somente leitura — você pode ver tudo, mas os campos e botões de ação estão desabilitados.
          </div>
        )}
        {isSupervisor && (
          <div style={{ background: "#F0F4FF", borderBottom: "1px solid #DCE1FB", padding: "8px 26px", fontSize: 12, color: "#2A4FA0", display: "flex", alignItems: "center", gap: 6 }}>
            🧭 Acesso de supervisor — as ações valem só para {user.equipes_gerenciadas?.length > 1 ? `os setores ${user.equipes_gerenciadas.join(", ")}` : `o setor ${user.equipe}`}.
          </div>
        )}
        {/* fieldset desabilita todo input/select/textarea/button descendente de uma vez,
            sem precisar mexer em cada tela individualmente — só pro visualizador. */}
        <fieldset disabled={isViewer} style={{ border: "none", margin: 0, padding: 0 }}>
          {activeTab === "dashboard" && (showAdminPages || isSupervisor) && <Dashboard onNavigate={setTab} />}
          {activeTab === "relatorio" && (showAdminPages || isSupervisor) && <RelatorioEquipe />}
          {activeTab === "cronograma" && (showAdminPages || isSupervisor) && <CronogramaAdmin />}
          {activeTab === "colaboradores" && (showAdminPages || isSupervisor) && <Colaboradores user={user} />}
          {activeTab === "intervalos" && (showAdminPages || isSupervisor) && <Intervalos user={user} />}
          {activeTab === "escala-auto" && (showAdminPages || isSupervisor) && <EscalaAuto user={user} />}
          {activeTab === "plantoes" && (showAdminPages || isSupervisor) && <Plantoes />}
          {activeTab === "feriados" && showAdminPages && <Feriados />}
          {activeTab === "aprovacoes" && (showAdminPages || isSupervisor) && <Aprovacoes />}
          {activeTab === "ferias" && ((showAdminPages || isSupervisor) ? <FeriasAdmin /> : <MinhasFerias user={user} />)}
          {activeTab === "atestados" && ((showAdminPages || isSupervisor) ? <AtestadosAdmin /> : <MeusAtestados user={user} />)}
          {activeTab === "avisos" && (showAdminPages ? <AvisosAdmin /> : <PainelAvisos />)}
          {activeTab === "meus-plantoes" && !showAdminPages && !isSupervisor && <MeusPlantoes user={user} />}
          {activeTab === "cronograma-equipe" && !showAdminPages && !isSupervisor && <CronogramaEquipe user={user} />}
          {activeTab === "solicitar-folga" && !showAdminPages && <SolicitarFolga user={user} />}
          {activeTab === "minhas-ferias" && isSupervisor && <MinhasFerias user={user} />}
          {custosOk && activeTab.startsWith("gc-") && <Custos tab={activeTab} />}
          {activeTab === "senha" && <ChangePassword />}
          <FerramentasPagina tab={activeTab} acesso={ft} />
          {isFerr && !PAGINAS_LIFEGUARD.some((p) => ft.tem(p.permissao)) && activeTab !== "senha" && (
            <div className="content"><div className="info-box">Nenhuma ferramenta foi liberada para o seu usuário ainda. Peça a um administrador.</div></div>
          )}
        </fieldset>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}
