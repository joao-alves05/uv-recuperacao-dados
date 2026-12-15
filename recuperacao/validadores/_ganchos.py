# -*- coding: utf-8 -*-
"""Pontos de extensão dos validadores genéricos, só registro (sem lógica): uma família que reconhece um subtipo de
um contêiner registra aqui a função dela, em vez de mexer no validador do contêiner.

    @zip_subtipo      subtipos de ZIP (por nomes e conteúdo do diretório central)
    @ole2_subtipo     subtipos de OLE2 (por nomes dos fluxos)
    @marca_tiff       RAW por marca dentro de um TIFF (Make)
    @marca_iso        subtipos de caixa ISO (marca do ftyp)
    @pdf_subtipo      subtipos de PDF (por conteúdo)

Consultado hoje: @marca_iso, pelo validador `iso` (família video), que passa a marca e as marcas compatíveis do ftyp;
o gancho devolve None ou {'tipo', 'extensao', 'grupo', 'exige'} (a caixa que o torna completo). O AVIF, na família
imagem, é o primeiro. Os demais ganchos ainda não são consultados pelos validadores: quem acrescentar o primeiro
subtipo liga o gancho no validador do contêiner, no mesmo commit.
"""

ZIP_SUBTIPOS = []
OLE2_SUBTIPOS = []
MARCAS_TIFF = []
MARCAS_ISO = []
PDF_SUBTIPOS = []


def _gancho(lista):
    def decorador(funcao):
        lista.append(funcao)
        return funcao
    return decorador


zip_subtipo = _gancho(ZIP_SUBTIPOS)
ole2_subtipo = _gancho(OLE2_SUBTIPOS)
marca_tiff = _gancho(MARCAS_TIFF)
marca_iso = _gancho(MARCAS_ISO)
pdf_subtipo = _gancho(PDF_SUBTIPOS)
