# -*- coding: utf-8 -*-
"""A `nota` que o validador devolve (ZIP não conferido, PE com overlay...) chega ao achado gravado, nos dois modos."""
import unittest
from unittest import mock

import amostras as A
from test_carving import Memoria, com_folga
from test_varredura import BaseVarredura, montar_imagem

from recuperacao import carving, validar


def com_nota(texto):
    original = validar.VALIDADORES['gif']

    def validador(j, off, limite, a):
        r = original(j, off, limite, a)
        if r is not None and texto is not None:
            r['nota'] = texto
        return r
    return validador


def varrer_gif(texto, modo):
    with mock.patch.dict(validar.VALIDADORES, {'gif': com_nota(texto)}):
        cat = carving.carregar()
    v = carving.Varredor(Memoria(com_folga(A.gif())), cat, modo, 4096, trabalhadores=0)
    achados = []
    for _, novos, _r in v.blocos(0):
        achados += novos
    return achados


class TestNotaNoCarving(unittest.TestCase):
    def test_a_nota_do_validador_chega_ao_achado_nos_dois_modos(self):
        for modo in ('rapida', 'profunda'):
            r = varrer_gif('conferido só em parte', modo)
            self.assertEqual(len(r), 1, modo)
            self.assertEqual(r[0]['nota'], 'conferido só em parte', modo)

    def test_sem_nota_ou_nota_vazia_o_achado_nao_leva_o_campo(self):
        for texto in (None, ''):
            self.assertNotIn('nota', varrer_gif(texto, 'profunda')[0])


class TestNotaNoBanco(BaseVarredura):
    def test_a_nota_chega_ao_banco_na_rapida_e_na_profunda(self):
        caminho, _, _ = montar_imagem(self.trabalho)
        original = validar.VALIDADORES['png']

        def png(j, off, limite, a):
            r = original(j, off, limite, a)
            if r is not None:
                r['nota'] = 'nota de teste'
            return r
        with mock.patch.dict(validar.VALIDADORES, {'png': png}):
            for modo in ('rapida', 'profunda'):
                job = self.varrer(caminho, modo, bloco=65536)
                self.esperar_estado(job['id'], 'concluido')
                pngs = [a for a in self.achados_do_banco(job['id']) if a['tipo'] == 'PNG']
                self.assertTrue(pngs, modo)
                self.assertEqual({a['nota'] for a in pngs}, {'nota de teste'}, modo)


if __name__ == '__main__':
    unittest.main()
