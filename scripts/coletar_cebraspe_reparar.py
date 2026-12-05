#!/usr/bin/env python3
"""Reparo das provas Cebraspe de itens Certo/Errado já ingeridas (DF 2019 e RS 2022): enunciado completo, texto de apoio ligado e situação.

Por que existe (03/12/2026): a 1.ª leitura (`lib_cebraspe` versão antiga) cortava o item em frases com ponto no meio ("Situação hipotética: ... Assertiva: ..."),
perdia o começo do comando quando ele quebrava de coluna, e deixava o TEXTO DE APOIO do bloco (a situação hipotética ou o texto de Língua
Portuguesa) preso na justificativa do item anterior; 95 itens ficaram `revisar_texto` e dezenas de itens `valida` sem o texto de que dependem.
A leitura nova (`lib_cebraspe.ler_prova_completa`) separa a justificativa pela FONTE do PDF (pdftohtml) e devolve o bloco de apoio de cada grupo de itens.

O que faz, por prova do manifesto com `tipo_item: certo_errado` que já esteja no banco:
  1. relê o caderno e compara, item a item, com a questão do banco (chave: prova + número);
  2. atualiza só `enunciado`, `situacao`, `motivo_situacao` e `texto_bruto` (id, gabarito, disciplina e classificação NÃO mudam; item anulado continua anulado);
  3. grava os textos de apoio em `dados/coleta/textos_base.json` (o `coletar_textos_base.py` leva ao banco).

Uso:  python -I scripts/coletar_cebraspe_reparar.py            # simulação (padrão): só relata
      python -I scripts/coletar_cebraspe_reparar.py --aplicar   # grava (cópia do banco antes) e atualiza o JSON; depois rodar coletar_textos_base.py
"""
import datetime
import json
import shutil
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib_cebraspe as LCB  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "banco" / "estudos.db"
JSON_TB = RAIZ / "dados" / "coleta" / "textos_base.json"
TEXTO = RAIZ / "banco" / "fontes" / "texto-bruto"
FONTE = "texto do caderno oficial da Cebraspe (pdftotext; justificativa separada pela fonte do PDF), bloco de apoio dos itens Certo/Errado, 03/12/2026"


def main():
    aplicar = "--aplicar" in sys.argv
    manifesto = json.loads((RAIZ / "dados" / "coleta" / "provas_cebraspe_manifesto.json").read_text(encoding="utf-8"))
    con = sqlite3.connect(BANCO)
    plano, textos, avisos = [], {}, []
    for p in manifesto:
        if p.get("tipo_item") != "certo_errado":
            continue
        pr = con.execute("select id from provas where nome=?", (p["nome"],)).fetchone()
        if not pr:
            continue
        saida, av, problemas, _, apoios = LCB.ler_prova_completa(RAIZ, p, None)
        avisos += [f"{p['nome']}: {a}" for a in av]
        if len(saida) != p["n_questoes"]:
            sys.exit(f"{p['nome']}: li {len(saida)} itens, esperado {p['n_questoes']}; nada foi gravado.")
        for (n, _disc, enun, _alts, gab, sit, motivo, bruto) in saida:
            r = con.execute("select id,enunciado,situacao,motivo_situacao,gabarito from questoes where prova_id=? and numero=?", (pr[0], n)).fetchone()
            if not r:
                avisos.append(f"{p['nome']} item {n}: não existe no banco")
                continue
            if r[4] != gab:
                avisos.append(f"{p['nome']} item {n}: gabarito do banco ({r[4]}) difere do lido ({gab}); mantido o do banco")
            if r[2] in ("anulada", "desatualizada"):
                sit = r[2]             # a situação do banco manda (anulação conferida na ingestão; desatualizada marcada pelo usuário)
                motivo = r[3]
            plano.append((r[0], p["nome"], n, r[1], enun, r[2], sit, r[3], motivo, bruto))
        textos[p["nome"]] = [{"ordem": i + 1, "autoria": b["autoria"], "q_ini": b["q_ini"], "q_fim": b["q_fim"], "texto": b["texto"], "fonte": FONTE}
                             for i, b in enumerate(apoios)]
    mud_enun = sum(1 for x in plano if x[3] != x[4])
    mud_sit = sum(1 for x in plano if x[5] != x[6])
    print(f"{len(plano)} itens relidos; enunciado muda em {mud_enun}; situação muda em {mud_sit}")
    for nome, bl in textos.items():
        print(f"  {nome}: {len(bl)} textos de apoio ({sum(b['q_fim'] - b['q_ini'] + 1 for b in bl)} itens ligados)")
    for a in avisos:
        print("  AVISO:", a)
    resumo = {}
    for x in plano:
        resumo[(x[5], x[6])] = resumo.get((x[5], x[6]), 0) + 1
    for k, v in sorted(resumo.items()):
        print(f"  situação {k[0]} -> {k[1]}: {v}")
    if not aplicar:
        print("(simulação: nada foi gravado)")
        return
    dst = RAIZ / "banco" / "backup" / f"estudos_antes_reparar_cebraspe_{datetime.date.today().isoformat()}_{datetime.datetime.now().strftime('%H%M')}.db"
    shutil.copy(BANCO, dst)
    print("cópia de segurança:", dst.name)
    for qid, _nome, _n, _e0, enun, _s0, sit, _m0, motivo, bruto in plano:
        con.execute("update questoes set enunciado=?, situacao=?, motivo_situacao=?, texto_bruto=? where id=?", (enun, sit, motivo, bruto, qid))
    con.execute("insert into log_alteracoes(quem,o_que) values('coletar_cebraspe_reparar', ?)",
                (f"{len(plano)} itens Certo/Errado relidos (enunciado em {mud_enun}, situação em {mud_sit}); {sum(len(v) for v in textos.values())} textos de apoio",))
    con.commit()
    dados = json.loads(JSON_TB.read_text(encoding="utf-8"))
    dados.update(textos)
    JSON_TB.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    print("GRAVADO. Agora: python -I scripts/coletar_textos_base.py")


if __name__ == "__main__":
    main()
