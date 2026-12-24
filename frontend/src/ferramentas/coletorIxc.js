export const IXC = "https://ixc.life.net.br";

/**
 * Roda DENTRO da página do IXC, quando a pessoa clica no favorito. Faz o que ela faria à mão:
 * lê a lista de O.S. do filtro salvo e gera o relatório Detalhado de ontem e hoje.
 * Não lê telefone, login nem senha, não altera nada no IXC e não grava aqui: abre a prévia.
 * Precisa ser uma função fechada: vira texto no atalho e não enxerga nada deste arquivo.
 */
function coletor(destino) {
  if (window.__coletorOs) return;
  window.__coletorOs = true;
  const FILTROS = ["Retorno técnico", "OS Finalizadas"];
  const espera = (ms) => new Promise((r) => { setTimeout(r, ms); });
  const ate = async (f, seg, erro) => { for (let i = 0; i < seg * 4; i += 1) { const v = f(); if (v) return v; await espera(250); } throw new Error(erro); };
  const faixa = document.createElement("div");
  faixa.style.cssText = "position:fixed;z-index:2147483647;left:50%;top:12px;transform:translateX(-50%);background:#2B2D31;color:#fff;font:600 14px sans-serif;padding:12px 18px;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.4);max-width:80vw";
  document.body.appendChild(faixa);
  const diz = (t) => { faixa.textContent = `Suporte Técnico: ${t}`; };
  const br = (d) => `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}/${d.getFullYear()}`;
  const hoje = new Date();
  const ontem = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() - 1);
  const menu = (n) => { const a = [...document.querySelectorAll("a")].filter((x) => x.textContent.trim() === "Ordens de serviço")[n]; if (!a) throw new Error("não achei o menu Ordens de serviço."); a.click(); };
  const b64 = async (blob) => { const r = new FileReader(); await new Promise((ok, no) => { r.onload = ok; r.onerror = no; r.readAsDataURL(blob); }); return String(r.result).split(",")[1]; };

  const lista = async () => {
    diz("abrindo a lista de O.S…");
    const achar = () => [...document.querySelectorAll(".ixc-grids")].find((x) => x.querySelector('td[abbr="su_oss_chamado.id"]') && x.querySelector(".pPageStat"));
    if (!achar()) menu(0);
    const g = await ate(achar, 30, "a lista de O.S. não abriu.");
    const pos = () => { const m = /^(\d+)\s*-\s*(\d+)\s*\/\s*([\d.]+)$/.exec(g.querySelector(".pPageStat").textContent.trim()); return m && { de: +m[1], total: +m[3].replace(/\./g, "") }; };
    const linhas = () => [...g.querySelectorAll("tr.tableRow")].map((r) => ["su_oss_chamado.id", "su_oss_chamado.status", "cliente.razao", "funcionarios.funcionario", "su_diagnostico.descricao", "su_oss_chamado.data_fechamento"].map((n) => { const c = r.querySelector(`td[abbr="${n}"]`); return c ? c.textContent.trim() : ""; })).filter((l) => /^\d+$/.test(l[0]));
    await ate(pos, 60, "a lista demorou demais.");
    g.querySelector(".savedFiltersListTriggerIcon").click();
    const opcao = await ate(() => FILTROS.map((f) => [...document.querySelectorAll("li.gridFiltersDropdownListItem")].find((li) => li.textContent.trim() === f)).find(Boolean), 10, `não achei o filtro salvo "${FILTROS[0]}" nem "${FILTROS[1]}".`);
    opcao.click();
    await espera(1500);
    await ate(() => pos() && pos().total <= 2000, 60, "o filtro não carregou ou tem mais de 2.000 O.S.");
    const todas = new Map();
    for (let p = 0; p < 100; p += 1) {
      await espera(500);
      linhas().forEach((l) => todas.set(l[0], l));
      const { de, total } = pos();
      diz(`lendo diagnósticos: ${Math.min(todas.size, total)} de ${total}`);
      if (todas.size >= total) break;
      const seguinte = g.querySelector(".pPageButtons .fa-forward");
      seguinte.click();
      await espera(400);
      const andou = await ate(() => pos() && (pos().de !== de ? "sim" : "nao"), 60, "a lista parou de responder.");
      if (andou === "nao") { await espera(2500); if (pos() && pos().de === de) break; }
    }
    if (!todas.size) return null;
    const csv = [["ID", "Status", "Cliente", "Colaborador", "Diagnóstico", "Fechamento"], ...todas.values()].map((l) => l.map((c) => `"${c.replace(/"/g, '""')}"`).join(";")).join("\r\n");
    return { nome: "ixc-diagnosticos.csv", blob: new Blob([csv], { type: "text/csv" }) };
  };

  const relatorio = async (nome, rotulo, campos) => {
    diz(`gerando ${rotulo}…`);
    const form = () => [...document.forms].find((f) => f.elements.data_ini_fechamento && f.elements.status);
    if (!form()) menu(1);
    const f = await ate(form, 30, "o relatório de O.S. não abriu.");
    await espera(800);
    Object.entries({ status: "", data_ini_fechamento: "", data_fin_fechamento: "", data_ini_abertura: "", data_fin_abertura: "", ...campos }).forEach(([n, v]) => {
      const e = f.elements[n];
      e.value = v;
      e.dispatchEvent(new Event("input", { bubbles: true }));
      e.dispatchEvent(new Event("change", { bubbles: true }));
    });
    if (Object.entries(campos).some(([n, v]) => f.elements[n].value !== v)) throw new Error("o IXC não aceitou as datas do relatório.");
    const antes = new Set([...document.querySelectorAll("iframe")]);
    document.getElementById("btn_teste").click();
    const quadro = await ate(() => [...document.querySelectorAll("iframe")].find((x) => !antes.has(x) && x.src && !x.src.startsWith("about:")), 90, "o relatório não abriu.");
    const r = await fetch(quadro.src, { credentials: "include" });
    const blob = await r.blob();
    const fechar = document.querySelector("a.fa.fa-times");
    if (fechar) fechar.click();
    if (!r.ok || !/pdf/i.test(blob.type)) return null; // sem nenhuma O.S. no período
    await espera(600);
    return { nome, blob };
  };

  const baixar = (arqs) => arqs.forEach((a) => { const l = document.createElement("a"); l.href = URL.createObjectURL(a.blob); l.download = a.nome; l.click(); setTimeout(() => URL.revokeObjectURL(l.href), 60000); });
  const entregar = async (janela, arqs) => {
    const arquivos = await Promise.all(arqs.map(async (a) => ({ nome: a.nome, base64: await b64(a.blob) })));
    let estado = "";
    const ouvir = (e) => { if (e.origin === destino && e.data && /^ao-(pronto|recebido)$/.test(e.data.tipo)) estado = e.data.tipo; };
    window.addEventListener("message", ouvir);
    try {
      diz("entregando na Análise de O.S. (entre no sistema, se pedir)…");
      for (let i = 0; i < 180 && !estado; i += 1) { janela.postMessage({ tipo: "ao-ola" }, destino); await espera(1000); }
      if (!estado) return false;
      janela.postMessage({ tipo: "ao-arquivos", arquivos }, destino);
      for (let i = 0; i < 40 && estado !== "ao-recebido"; i += 1) await espera(250);
      return estado === "ao-recebido";
    } finally { window.removeEventListener("message", ouvir); }
  };

  (async () => {
    const janela = window.open(`${destino}/#ft-analise-os`, "suporte_tecnico"); // já no clique, senão o navegador bloqueia
    window.focus();
    try {
      const i = `${br(ontem)} 00:00:00`, f = `${br(hoje)} 23:59:59`;
      const arqs = [await lista(), await relatorio("ixc-finalizadas.pdf", "as finalizadas de ontem e hoje", { status: "F", data_ini_fechamento: i, data_fin_fechamento: f }),
        await relatorio("ixc-abertas.pdf", "as abertas de ontem e hoje", { data_ini_abertura: i, data_fin_abertura: f })].filter(Boolean);
      if (!arqs.length) throw new Error("não encontrei nenhuma O.S. no período.");
      if (janela && !janela.closed && await entregar(janela, arqs)) { diz("pronto! Confira a prévia na aba do Suporte Técnico."); janela.focus(); } else { baixar(arqs); diz("não consegui falar com a outra aba. Baixei os arquivos: arraste em Importar do IXC."); }
    } catch (e) { diz(`parou: ${e.message}`); }
    window.__coletorOs = false;
    setTimeout(() => faixa.remove(), 12000);
  })();
}

/** Texto do favorito (javascript:…), já apontando para o endereço deste sistema. */
export const atalhoIxc = () => `javascript:${encodeURIComponent(`(${coletor.toString()})(${JSON.stringify(window.location.origin)})`)}`;
