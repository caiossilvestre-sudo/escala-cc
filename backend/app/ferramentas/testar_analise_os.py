"""Confere as ligações da Análise de O.S. (agenda e IXC). Só lê, não grava nada.

Uso (dentro de backend/, com o venv ativo):
    python -m app.ferramentas.testar_analise_os              # agenda
    python -m app.ferramentas.testar_analise_os 2921868      # agenda + uma O.S. no IXC
"""
import sys
from collections import Counter

from dotenv import load_dotenv

load_dotenv()

from app.ferramentas import analise_os as A  # noqa: E402


def main():
    if not A.agenda_configurada():
        print("- agenda: falta ANALISE_OS_AGENDA_URL e/ou ANALISE_OS_AGENDA_CHAVE no .env")
    else:
        try:
            fichas = A.baixar_agenda(A.hoje())
            print(f"- agenda: ok, {len(fichas)} O.S. de hoje em diante {dict(Counter(f['regiao'] for f in fichas))}")
        except Exception as e:  # noqa: BLE001
            print(f"- agenda: FALHOU\n    {type(e).__name__}: {e}")
    if not A.ixc_configurado():
        print("- IXC: sem ANALISE_OS_IXC_TOKEN (a tela funciona colando as descrições)")
    elif len(sys.argv) < 2:
        print("- IXC: informe o número de uma O.S. finalizada para testar")
    else:
        try:
            d = A.LeitorIxc().ler(sys.argv[1])
            print("- IXC: O.S. não encontrada" if not d else "- IXC: ok")
            for k, v in (d or {}).items():
                print(f"    {k:16} {str(v or 'VAZIO')[:90]!r}")
        except Exception as e:  # noqa: BLE001
            print(f"- IXC: FALHOU\n    {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
