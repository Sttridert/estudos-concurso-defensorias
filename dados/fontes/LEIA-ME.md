# Fontes oficiais (grupo E)
Aqui ficam os **textos oficiais** (lei seca, súmula, tema do STF) copiados de site oficial, um arquivo `.txt` por norma ou tema, com a URL e a data da consulta na primeira linha. O `comentar_gravar.py` só aceita como conferido um dispositivo cujo **trecho literal** exista num destes arquivos. Nada aqui é inventado nem resumido: é cópia. Arquivo com dúvida de atualização leva "confirmar" na primeira linha.
Nome sugerido: `<sigla>_<ano>.txt` (ex.: `cf88.txt`, `lc_am_01_1990.txt`, `sumula_stf_xx.txt`).

## Onde pesquisar (padrão, indicado pelo usuário em 04/12/2026)
Se o que falta não aparecer nestes caminhos, **avisar o usuário**: ele pode indicar outros.
- **STF, teses de repercussão geral:** https://portal.stf.jus.br/repercussaogeral/teses.asp (clicar em "Teses Com Repercussão Geral"; a página carrega a lista inteira, que fica na variável `todasTeses.com`).
- **STF, súmulas:** https://jurisprudencia.stf.jus.br/pages/search?base=sumulas&queryString=TERMOS (o link com `classeNumeroIncidente=não vinculante` traz só as não vinculantes; sem o filtro vêm também as vinculantes).
- **STF, jurisprudência (acórdãos):** https://jurisprudencia.stf.jus.br/pages/search?base=acordaos&queryString=TERMOS . Escolher poucos termos e específicos, com a expressão-chave entre aspas (ex.: `defensoria "proposta orçamentária" governador redução`).
- **Planalto (leis):** o `curl` é recusado; usar Python (`urllib`) com cabeçalhos de navegador (`User-Agent`, `Accept`, `Accept-Language`), texto em `windows-1252`.
- **Leis e constituições estaduais:** https://leisestaduais.com.br/ (escolher o estado; link "Constituição Estadual"). É um site **não oficial**: dizer isso na 1.ª linha do arquivo-fonte e, se o ponto for sensível (redação recente, ação direta contra o dispositivo), confirmar em fonte oficial do estado.
- **Normas sobre pessoa idosa (indicadas em 04/12/2026):** Portaria MS 1.395/1999 em https://www.atohosp.com.br/uploads/files/20170328010442.pdf (site não oficial); Decreto 9.921/2019 no Planalto.
- **STJ:** https://scon.stj.jus.br/SCON/ . **Preferir julgados de informativos** (pedido do usuário em 04/12/2026), tanto no STJ quanto no STF (no STF: `base=informativos` na pesquisa de jurisprudência).
- **STJ, informativos:** https://processo.stj.jus.br/jurisprudencia/externo/informativo/ (é aqui que se pesquisam os informativos; o link `scon.stj.jus.br/SCON/` é a pesquisa de jurisprudência em geral).

## Fontes achadas na internet e aceitas pelo usuário como confiáveis (04/12/2026)
- **Assembleia Legislativa de Sergipe** (oficial): https://aleselegis.al.se.leg.br/Arquivo/Documents/legislacao/html/ (leis consolidadas).
- **Defensoria Pública de Sergipe** (oficial): https://www.defensoria.se.def.br/?page_id=1000 (PDF consolidado da LC 183/2010, que guarda redações anteriores).
- **Biblioteca virtual do Ministério da Saúde** (oficial): https://bvsms.saude.gov.br/bvs/saudelegis/ (portarias).
- **MDS, regulação da assistência social** (oficial): https://aplicacoes.mds.gov.br/snas/regulacao/visualizar.php?codigo=NNNN (registro das portarias).
- **SBGG** (sociedade médica, **não oficial**): https://sbgg.org.br/ reproduz a Portaria 73/2001 com o anexo das modalidades.
- Normas revogadas ou alteradas depois da prova: dizer isso na 1.ª linha do arquivo e no comentário.
- **Normas estaduais achadas em 04/12/2026 (aceitas como confiáveis):** Defensoria do Piauí https://www.defensoria.pi.def.br/institucional/legislacao/legislacao-da-dpe/ (o Python recusa o certificado; o `curl.exe` do Windows baixa, sem desligar a verificação); Defensoria do RS https://www.defensoria.rs.def.br/criterios-de-atendimento ; Assembleia do Tocantins https://al.to.leg.br/arquivo/NNNN ; Tribunal de Justiça do Acre (LC 39/1993).
- **Links indicados pelo usuário (04/12/2026):** resoluções da Defensoria do RS em https://www.defensoria.rs.def.br/upload/arquivos/ ; resoluções e regimento da Defensoria do Tocantins em https://static.defensoria.to.def.br/ (o link do regimento é temporário).
- **Cofre pessoal do usuário (Obsidian), indicado em 04/12/2026 para leis e tratados:** `C:\Users\paulo\Documents\Obsidian Vault` (pasta "1. Legislação para concursos", um arquivo .md por norma). Usar antes de baixar; os arquivos têm blocos de questões no meio (não citar esses blocos). Se um texto estiver desatualizado, atualizar no cofre (autorizado), com cópia do arquivo antes.

## Súmulas (STF, vinculantes e STJ)

`sumulas_stf_stj_compilacao_usuario.txt`: 1.433 enunciados da compilação do usuário ("Súmulas STF e STJ por matéria - DPE-AM.docx", atualizada em 29/11/2026), sem canceladas e superadas. Procurar aqui primeiro para citar súmula. Não é o site do tribunal.

## Temas repetitivos (STJ) e repercussão geral (STF)

Exportações feitas pelo usuário nos sites, em 05/12/2026. Uma linha por tema, com a situação entre colchetes. Procurar aqui antes de pesquisar na internet.

- `stj_temas_repetitivos.txt`: 1.472 temas do STJ (de `relatorio (2).csv`); 1.162 com tese.
- `stf_repercussao_geral_completa.txt`: 1.507 temas do STF (de `RepercussaoGeral.xls`); 1.320 com tese.

Conferir a situação: tema "Cancelado" ou "Revisado" não se cita como vigente. Linha "SEM TESE" não serve de fundamento. Não cobrem ADI, ADPF nem julgados fora desses regimes.
