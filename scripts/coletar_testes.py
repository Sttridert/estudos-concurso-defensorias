#!/usr/bin/env python3
"""Testes do grupo A (Coletar): arquivo de dados da FCC, leitura de gabaritos e do TEC, situação do gabarito.
Rodar: python -I scripts/coletar_testes.py
Só leem o banco real (somente leitura) e arquivos já existentes; não gravam nada fora de pastas temporárias."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coletar_gabaritos as G  # noqa: E402
import lib_conferencia as C  # noqa: E402
import lib_cebraspe as CB  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


class TestArquivoFcc(unittest.TestCase):
    def test_estrutura_do_arquivo_de_dados(self):
        d = json.loads((RAIZ / "dados" / "coleta" / "fcc_concursos.json").read_text(encoding="utf-8"))
        cods = d["concursos"]
        self.assertTrue(cods)
        self.assertEqual(len(cods), len(set(cods)), "código de concurso repetido")
        for c in cods:
            self.assertRegex(c, r"^[a-z]{3,6}\d{3}$")
        for arq, v in d["relatorios_alteracao"].items():
            self.assertIn("prova", v)
            self.assertIn(int(v["tipo_caderno"]), range(1, 10))

    def test_carregar_devolve_o_que_o_script_usa(self):
        cods, rels = G.carregar_fcc()
        self.assertEqual(cods, G.CODIGOS_FCC)
        self.assertEqual(rels, G.RELATORIOS_FCC)
        for arq, (prova, tipo) in rels.items():
            self.assertIsInstance(prova, str)
            self.assertIsInstance(tipo, int)

    def test_provas_dos_relatorios_existem_no_banco(self):
        con = sqlite3.connect(f"file:{G.BANCO}?mode=ro", uri=True)
        try:
            for arq, (prova, _) in G.RELATORIOS_FCC.items():
                self.assertTrue(con.execute("select 1 from provas where nome=?", (prova,)).fetchone(), f"{arq}: prova não está no banco: {prova}")
        finally:
            con.close()

    def test_arquivo_de_dados_alternativo_e_arquivo_ausente(self):
        with tempfile.TemporaryDirectory() as t:
            arq = Path(t) / "x.json"
            arq.write_text(json.dumps({"concursos": ["abc123"], "relatorios_alteracao": {"r": {"prova": "P", "tipo_caderno": 2}}}), encoding="utf-8")
            self.assertEqual(G.carregar_fcc(arq), (["abc123"], {"r": ("P", 2)}))
            with self.assertRaises(SystemExit):
                G.carregar_fcc(Path(t) / "nao_existe.json")

    def test_ajustes_fcc_reproduz_o_arquivo_gravado(self):
        """Regressão da mudança para arquivo de dados: regerar os ajustes dá exatamente o `banco/ajustes_gabarito.json` existente."""
        with tempfile.TemporaryDirectory() as t:
            saida = Path(t) / "ajustes.json"
            G.ajustes_fcc(str(saida))
            novo = json.loads(saida.read_text(encoding="utf-8"))
        atual = json.loads((RAIZ / "banco" / "ajustes_gabarito.json").read_text(encoding="utf-8"))
        self.assertEqual(novo, atual)


class TestLeituraDeGabaritos(unittest.TestCase):
    def test_parse_ajustes_atribuicao_e_alteracao(self):
        txt = """Atribuição
Questão 5 tipo 1
Questão 7 tipo 2
-----
Questão 9 tipo 1
Questão 3 tipo 2
-----
Alterações
Questão 11 tipo 1 B
Questão 2 tipo 2 C
-----
"""
        g = G._parse_ajustes(txt)
        self.assertEqual(g[0], ("atribuicao", [(5, 1, None), (7, 2, None)]))
        self.assertEqual(g[1], ("atribuicao", [(9, 1, None), (3, 2, None)]))
        self.assertEqual(g[2], ("alteracao", [(11, 1, "B"), (2, 2, "C")]))

    def test_parse_ajustes_tipo_reiniciado_abre_novo_grupo_sem_separador(self):
        g = G._parse_ajustes("Alterações\nQuestão 1 tipo 1 A\nQuestão 4 tipo 2 B\nQuestão 8 tipo 1 C\nQuestão 6 tipo 2 D\n")
        self.assertEqual([x[1] for x in g], [[(1, 1, "A"), (4, 2, "B")], [(8, 1, "C"), (6, 2, "D")]])

    def test_parse_tec(self):
        # formato real do TEC (conferido em banco/fontes/fonte_tec/recebidos): "Questão N de T", Matéria, Assunto, linha "#id banca - ano - cargo", enunciado e alternativas
        txt = ("Questão 12 de 100\nMatéria: Direito Penal\nAssunto:\nCrimes contra a pessoa\n   \n28\n    \n #123456 FCC - 2023 - Defensor Público\n  \n\n"
               "Enunciado da questão aqui\n\n\nA\n\tprimeira alternativa\n\n\nB\n\tsegunda alternativa\n")
        n, r = G._parse_tec(txt)
        self.assertEqual((n, r["tec_id"], r["materia"], r["assunto"]), (12, "123456", "Direito Penal", "Crimes contra a pessoa"))
        self.assertEqual(r["enunciado"], "Enunciado da questão aqui")
        self.assertEqual(r["alternativas"], {"A": "primeira alternativa", "B": "segunda alternativa"})


class TestSituacaoDoGabarito(unittest.TestCase):
    def test_situacao_do_status(self):
        for texto, esperado in (("preliminar (FCC)", "preliminar"), ("Preliminar", "preliminar"), ("a confirmar", "a_confirmar"), ("a_confirmar", "a_confirmar"),
                                ("definitivo", "definitivo"), ("oficial FCC", "definitivo"), ("conferido no site", "definitivo"), ("qualquer coisa", None), ("", None)):
            self.assertEqual(C.situacao_do_status(texto), esperado, texto)

    def test_situacao_das_provas_do_banco_bate_com_o_texto(self):
        con = sqlite3.connect(f"file:{G.BANCO}?mode=ro", uri=True)
        try:
            ruins = [(n, st, sit) for n, st, sit in con.execute("select nome,gabarito_status,gabarito_situacao from provas")
                     if C.situacao_do_status(st) not in (None, sit)]
        finally:
            con.close()
        self.assertEqual(ruins, [], "gabarito_situacao diverge do texto de gabarito_status")


MANIFESTO_CEBRASPE = RAIZ / "dados" / "coleta" / "provas_cebraspe_manifesto.json"


class TestLeitorCebraspe(unittest.TestCase):
    def test_item_cortado_no_pe_da_coluna_nao_vira_texto_de_apoio(self):
        linhas = ["Com base na lei, julgue os seguintes itens.",
                  "1 Camilo foi denunciado por furto.",
                  "Ainda na fase policial, foi preso. Nesse caso, o juiz",
                  "poderá descontar o tempo.", "",
                  "A respeito de incidentes, julgue os seguintes itens.",
                  "2 Carlos foi denunciado por roubo.",
                  "Durante a instrução, houve sequestro. Nessa situação, cabem",
                  "embargos.",
                  "3 O sequestro corre em autos apartados."]
        itens = CB.separar_certo_errado(linhas, 3)
        self.assertTrue(itens[0]["item"].endswith("poderá descontar o tempo."))
        self.assertTrue(itens[1]["item"].endswith("cabem embargos."))
        self.assertEqual(itens[1]["comando"], "A respeito de incidentes, julgue os seguintes itens.")
        self.assertEqual((itens[1]["apoio"], itens[2]["apoio"]), ("", ""))

    def test_gabarito_com_letras_coladas_e_anulada(self):
        txt = ("Questão   1  2 3 4 5 6 7 8 9 10 11 12\nGabarito  E  ACBDBEEDABX\n"
               "Questão   13 14 15 16 17 18 19 20 21 22 23 24\nGabarito\n          C  EDCCDDEDDCD\n")
        gab, anul = CB.ler_gabarito(txt)
        self.assertEqual([gab[i] for i in range(1, 13)], list("EACBDBEEDAB") + ["*"])
        self.assertEqual(anul, {12})
        self.assertEqual(gab[13], "C")
        self.assertEqual(gab[24], "D")

    def test_gabarito_certo_errado_vira_a_b(self):
        gab, anul = CB.ler_gabarito("Item 1 2 3 4 5 6 7 8 9 10\nGabarito C E C X E C C E E C\n", certo_errado=True)
        self.assertEqual(gab[1], "A")
        self.assertEqual(gab[2], "B")
        self.assertEqual(gab[4], "*")
        self.assertEqual(anul, {4})

    def test_alternativas_na_mesma_linha_e_enunciado_que_comeca_com_a(self):
        txt = ("A respeito do tema, a decisao pode ser impugnada mediante\n"
               "A agravo interno, somente. B reclamacao, somente. C agravo em recurso especial e reclamacao,\n"
               "respectivamente. D agravo em recurso especial e agravo interno, respectivamente. E agravo, somente.")
        enun, alts, ok = CB.partir_alternativas(txt)
        self.assertTrue(ok)
        self.assertTrue(enun.startswith("A respeito do tema"))
        self.assertEqual(alts[0], "agravo interno, somente.")
        self.assertEqual(alts[2], "agravo em recurso especial e reclamacao, respectivamente.")
        self.assertEqual(alts[4], "agravo, somente.")

    def test_alternativas_incompletas_nao_inventam(self):
        enun, alts, ok = CB.partir_alternativas("Enunciado sem alternativas.\nA so uma.")
        self.assertFalse(ok)
        self.assertEqual(alts, ["", "", "", "", ""])

    def test_marcador_com_cabecalho_e_com_resto_de_banner(self):
        linhas = ["DIREITO CIVIL Questão 26", "texto da 26", "A a", "CRITA OBJETIVA -Questão 3", "texto da 3", "GRUPO III Questão 51", "texto 51"]
        b = CB.separar_multipla(linhas)
        self.assertEqual([x["numero"] for x in b], [26, 3, 51])
        self.assertEqual(b[0]["cabecalho"], "DIREITO CIVIL")
        self.assertEqual(b[1]["cabecalho"], "DIREITO CIVIL")      # o banner cortado não vira cabeçalho
        self.assertEqual(b[2]["cabecalho"], "GRUPO III")
        self.assertEqual(CB.disciplina_do_cabecalho("DIREITO CIVIL"), "Direito Civil")
        self.assertIsNone(CB.disciplina_do_cabecalho("GRUPO III"))

    def test_itens_certo_errado_fora_de_ordem_comando_e_justificativa(self):
        linhas = ["Com relacao ao tema, julgue os itens a seguir.", "1 Primeiro item completo.", "JUSTIFICATIVA - CERTO. Porque sim.",
                  "3 Terceiro item completo.", "2 Segundo item que continua", "na linha seguinte."]
        it = CB.separar_certo_errado(linhas, 3)
        self.assertEqual([x["numero"] for x in it], [1, 2, 3])
        self.assertTrue(it[0]["comando"].startswith("Com relacao ao tema"))
        self.assertIn("JUSTIFICATIVA - CERTO", it[0]["justificativa"])
        self.assertEqual(it[1]["item"], "Segundo item que continua na linha seguinte.")

    def test_provas_reais_todas_as_questoes_e_respostas(self):
        man = json.loads(MANIFESTO_CEBRASPE.read_text(encoding="utf-8"))
        feitas = 0
        for p in man:
            if not (RAIZ / p["caderno"]).exists():
                continue
            q, avisos, problemas, _ = CB.ler_prova(RAIZ, p)
            feitas += 1
            self.assertEqual(len(q), p["n_questoes"], p["nome"])
            self.assertEqual(avisos, [], p["nome"])
            self.assertEqual(sorted(x[0] for x in q), list(range(1, p["n_questoes"] + 1)), p["nome"])
            self.assertTrue(all(x[4] for x in q), p["nome"] + ": questão sem gabarito")
            if p["tipo_item"] == "multipla":
                self.assertTrue(all(all(x[3]) for x in q), p["nome"] + ": alternativa vazia")
                self.assertEqual(problemas, [], p["nome"])
        if not feitas:
            self.skipTest("PDFs de provas/ ausentes (ficam só locais)")

    def test_df2019_gabarito_concorda_com_a_justificativa_do_caderno(self):
        import re
        man = {p["nome"]: p for p in json.loads(MANIFESTO_CEBRASPE.read_text(encoding="utf-8"))}
        p = man["2019 - DPE-DF - Defensor Público"]
        if not (RAIZ / p["caderno"]).exists():
            self.skipTest("PDF ausente")
        q, _, _, _ = CB.ler_prova(RAIZ, p)
        ok = dif = 0
        for x in q:
            m = re.search(r"JUSTIFICATIVA\s*-\s*(CERTO|ERRADO)", x[7])
            if m and x[4] != "*":
                if x[4] == ("A" if m.group(1) == "CERTO" else "B"):
                    ok += 1
                else:
                    dif += 1
        self.assertGreater(ok, 180)
        self.assertLessEqual(dif, 3, "gabarito e justificativa divergem demais: leitura desalinhada?")


class TestCertoErradoApoio(unittest.TestCase):
    """Parser dos itens Certo/Errado (reparo de 03/12/2026): item inteiro, comando inteiro, apoio ligado ao bloco."""

    def test_item_com_ponto_no_meio_e_comando_longo(self):
        linhas = ["Texto de abertura da situação que serve ao bloco inteiro.", "Com referência a essa situação hipotética, julgue os itens que se",
                  "seguem, tendo em vista o STF.", "1 Situação hipotética: Fulano fez X.", "Assertiva: Nesse caso, Y é possível.",
                  "JUSTIFICATIVA - CERTO. Porque sim.", "2 Outro item completo."]
        eh = lambda l: l.startswith("JUSTIFICATIVA") or l == "Porque sim."
        it = {i["numero"]: i for i in CB.separar_certo_errado(linhas, 5, eh)}
        self.assertIn("Assertiva: Nesse caso, Y é possível.", it[1]["item"])
        self.assertTrue(it[1]["comando"].endswith("tendo em vista o STF."))
        self.assertIn("Texto de abertura", it[1]["apoio"])

    def test_justificativa_sem_rotulo_nao_vira_apoio(self):
        linhas = ["1 Item um.", "JUSTIFICATIVA - ERRADO. Razão curta aqui.", "continuação da razão em minúscula.",
                  "Uma empresa fez algo na situação do bloco seguinte.", "Com base nessa situação hipotética, julgue os itens a seguir.", "2 Item dois."]
        eh = lambda l: l.startswith("JUSTIFICATIVA") or l.startswith("continuação")
        it = {i["numero"]: i for i in CB.separar_certo_errado(linhas, 5, eh)}
        self.assertEqual(it[2]["apoio"], "Uma empresa fez algo na situação do bloco seguinte.")
        self.assertNotIn("continuação", it[2]["apoio"])

    def test_ultima_linha_curta_do_item_nao_vira_justificativa(self):
        linhas = ["1 Não se deve compreender a hierarquização linear do sistema", "jurídico.", "JUSTIFICATIVA - CERTO. Porque sim.", "2 Outro item."]
        eh = lambda l: l.startswith("JUSTIFICATIVA") or l == "jurídico."    # a mesma linha existe dentro de uma justificativa
        it = {i["numero"]: i for i in CB.separar_certo_errado(linhas, 5, eh)}
        self.assertEqual(it[1]["item"], "Não se deve compreender a hierarquização linear do sistema jurídico.")

    def test_credito_do_texto_vira_autoria(self):
        texto, aut = CB.formatar_apoio(["Primeira linha do texto.", "Segunda frase do texto, que termina aqui.",
                                        "Fulano de Tal. Título da obra. São Paulo: Editora, 2002, p. 1 (com adaptações)."])
        self.assertTrue(aut.startswith("Fulano de Tal."))
        self.assertNotIn("Fulano", texto)


if __name__ == "__main__":
    unittest.main(verbosity=1)
