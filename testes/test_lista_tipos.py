# -*- coding: utf-8 -*-
"""docs/tipos/*.md é gerado de recuperacao/assinaturas/*.json: mudou o JSON, rode `python -m recuperacao.lista_tipos`."""
import contextlib
import io
import json
import os
import unittest

import auxiliar
from auxiliar import CasoComPasta

from recuperacao import lista_tipos
from recuperacao.validadores import FAMILIAS


class TestListaTipos(CasoComPasta):
    def test_os_md_estao_em_dia_com_os_json(self):
        for nome, esperado in lista_tipos.textos().items():
            caminho = os.path.join(auxiliar.RAIZ, 'docs', 'tipos', nome)
            self.assertTrue(os.path.exists(caminho), '%s não existe: rode python -m recuperacao.lista_tipos' % nome)
            with open(caminho, encoding='utf-8', newline='') as f:
                self.assertEqual(f.read().replace('\r\n', '\n'), esperado,
                                 '%s desatualizado: rode python -m recuperacao.lista_tipos' % nome)

    def test_a_lista_reflete_a_tabela_e_a_nota(self):
        linha = {'tipo': 'XYZ', 'grupo': 'outro', 'extensao': 'xyz', 'cabecalho': '58595A', 'tamanho_max': 10,
                 'validar': 'riff', 'nota': 'so a | prova'}
        for f in FAMILIAS:
            with open(os.path.join(self.pasta, f + '.json'), 'w', encoding='utf-8') as arq:
                json.dump({'assinaturas': [linha] if f == 'imagem' else []}, arq)
        t = lista_tipos.textos(self.pasta)
        self.assertIn('| XYZ | xyz | outro | 58595A | 0 |  | 10 | riff | so a \\| prova |', t['imagem.md'])
        self.assertIn('Nenhum tipo ainda.', t['disco.md'])

    def test_conferir_acusa_md_desatualizado(self):
        antigo = lista_tipos.PASTA_DOCS
        try:
            lista_tipos.PASTA_DOCS = self.pasta
            with contextlib.redirect_stdout(io.StringIO()) as saida:
                self.assertEqual(lista_tipos.main(['--conferir']), 1)
            self.assertIn('desatualizado: imagem.md', saida.getvalue())
        finally:
            lista_tipos.PASTA_DOCS = antigo


if __name__ == '__main__':
    unittest.main()
