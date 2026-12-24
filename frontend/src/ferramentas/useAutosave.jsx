import { useCallback, useEffect, useRef, useState } from "react";

// Rascunho só desta aba do navegador: cobre recarregar a página ou a internet cair.
// Some assim que o servidor confirma.
const guardarLocal = (k, v) => { try { if (v === null) sessionStorage.removeItem(k); else sessionStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* sem armazenamento */ } };
const lerLocal = (k) => { try { return JSON.parse(sessionStorage.getItem(k)); } catch (_) { return null; } };
const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Salva sozinho 0,8 s depois da última tecla, ao sair do campo e ao trocar de O.S.
 * salvar(novo, anterior) devolve { ok } ou { ok: false, motivo, repetir }.
 */
export default function useAutosave({ chave, inicial, salvar, ativo = true }) {
  const k = `ao:${chave}`;
  const [v, setV] = useState(() => (ativo ? lerLocal(k) : null) ?? inicial);
  const [estado, setEstado] = useState(""); // "" | digitando | salvando | salvo | erro
  const [erro, setErro] = useState("");
  const r = useRef(null);
  if (!r.current) r.current = { v, salvo: inicial, timer: null, indo: null, vivo: true };
  r.current.salvar = salvar;
  const mostrar = (e, m = "") => { if (r.current.vivo) { setEstado(e); setErro(m); } };

  const enviar = useCallback(async () => {
    const s = r.current;
    clearTimeout(s.timer);
    while (s.indo) await s.indo;
    if (igual(s.v, s.salvo)) { guardarLocal(k, null); return true; }
    const alvo = s.v;
    mostrar("salvando");
    s.indo = s.salvar(alvo, s.salvo);
    const res = await s.indo;
    s.indo = null;
    if (!res.ok) {
      mostrar("erro", res.motivo);
      if (res.repetir && s.vivo) s.timer = setTimeout(enviar, 5000);
      return false;
    }
    s.salvo = alvo;
    if (!igual(s.v, alvo)) return enviar(); // digitou mais enquanto salvava
    guardarLocal(k, null);
    mostrar("salvo");
    return true;
  }, [k]);

  const mudar = (novo) => {
    const s = r.current;
    s.v = novo;
    setV(novo);
    guardarLocal(k, novo);
    mostrar("digitando");
    clearTimeout(s.timer);
    s.timer = setTimeout(enviar, 800);
  };

  useEffect(() => {
    r.current.vivo = true;
    if (ativo && !igual(r.current.v, r.current.salvo)) enviar(); // havia rascunho que não chegou ao servidor
    return () => { r.current.vivo = false; if (!igual(r.current.v, r.current.salvo)) enviar(); clearTimeout(r.current.timer); };
  }, [enviar]); // eslint-disable-line react-hooks/exhaustive-deps

  // enquanto não é editável, acompanha o que veio do servidor (sem apagar texto que não foi salvo)
  useEffect(() => {
    const s = r.current;
    if (!ativo && igual(s.v, s.salvo) && !igual(s.v, inicial)) { s.v = s.salvo = inicial; setV(inicial); }
  }, [ativo, inicial]);

  return { v, mudar, estado, erro, salvarJa: enviar };
}

export function EstadoSalvo({ estado, erro }) {
  const texto = { digitando: "Digitando…", salvando: "Salvando…", salvo: "Salvo", erro: `Não salvou: ${erro}` }[estado] || "Salva sozinho";
  return <span role="status" className={`pp-dica${estado === "erro" ? " ao-naosalvo" : ""}`}>{texto}</span>;
}
