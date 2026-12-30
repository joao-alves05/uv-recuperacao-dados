# -*- coding: utf-8 -*-
"""Fase 7: teto de achados por varredura. Disco enorme cheio de lixo pode gerar achados sem fim; o banco não cresce
sem limite. Aqui o teto é baixo (RECDADOS_MAX_ACHADOS) numa imagem pequena com 7 arquivos."""
import os
import unittest
from unittest import mock

import auxiliar  # noqa: F401  (põe a raiz do projeto no sys.path)
from test_varredura import BaseVarredura, montar_imagem

from recuperacao import config


class TestTetoDeAchados(BaseVarredura):
    def varrer_com_teto(self, teto, caminho):
        with mock.patch.dict(os.environ, {'RECDADOS_MAX_ACHADOS': str(teto)}):
            job = self.varrer(caminho, 'rapida', bloco=65536)
            self.esperar_estado(job['id'], 'concluido')
        return job['id']

    def test_varredura_para_no_teto_avisa_e_nao_vira_erro(self):
        caminho, _, _ = montar_imagem(self.trabalho)
        job_id = self.varrer_com_teto(3, caminho)
        self.assertEqual(len(self.achados_do_banco(job_id)), 3)
        j = self.req('GET', '/api/jobs/' + job_id).get_json()
        self.assertEqual(j['estado'], 'concluido')
        self.assertIn('Limite de 3 achados atingido', j['mensagem'])
        eventos = ' '.join(e['texto'] for e in j['eventos'])
        self.assertIn('Limite de 3 achados atingido', eventos)
        self.assertIn('filtrando por tipo', eventos)

    def test_retomada_ja_no_teto_nao_grava_mais(self):
        caminho, _, _ = montar_imagem(self.trabalho)
        job_id = self.varrer_com_teto(3, caminho)
        # retomar com o mesmo teto e achados já lá: nada além do teto
        self.ctx.store.transicao(job_id, ('concluido',), 'pausado')
        with mock.patch.dict(os.environ, {'RECDADOS_MAX_ACHADOS': '3'}):
            self.assertEqual(self.req('POST', '/api/jobs/%s/retomar' % job_id).status_code, 200)
            self.esperar_estado(job_id, 'concluido')
        self.assertEqual(len(self.achados_do_banco(job_id)), 3)

    def test_sem_teto_alcancado_nao_avisa(self):
        caminho, _, _ = montar_imagem(self.trabalho)
        job_id = self.varrer_com_teto(1000, caminho)
        self.assertGreaterEqual(len(self.achados_do_banco(job_id)), 7)
        self.assertNotIn('Limite de', self.req('GET', '/api/jobs/' + job_id).get_json()['mensagem'])

    def test_padrao_alto_e_valor_invalido_volta_ao_padrao(self):
        self.assertEqual(config.max_achados(), 2_000_000)
        with mock.patch.dict(os.environ, {'RECDADOS_MAX_ACHADOS': 'abc'}):
            self.assertEqual(config.max_achados(), 2_000_000)
        with mock.patch.dict(os.environ, {'RECDADOS_MAX_ACHADOS': '5'}):
            self.assertEqual(config.max_achados(), 5)


if __name__ == '__main__':
    unittest.main()
