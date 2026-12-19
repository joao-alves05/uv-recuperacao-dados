# -*- coding: utf-8 -*-
"""B9: o que acontece quando um validador levanta exceção.

OSError é erro de leitura (entra na conta dos setores ilegíveis); MemoryError é contado à parte e vai para o log com o
tipo e o offset; o resto é `erros_validador`, com o log do primeiro de cada validador. A conta vai para o checkpoint
(pausar e retomar não a zera) e o aviso final do job diz, em português simples, que não é defeito do disco."""
import os
import unittest
from unittest import mock

import amostras as A
from auxiliar import esperar
from test_carving import varrer, com_folga
from test_varredura import BaseVarredura, montar_imagem

from recuperacao import carving, validar
from recuperacao.tipos import varredura


def catalogo_com_gif_quebrado(erro):
    cat = carving.carregar()
    for a in cat.assinaturas:
        if a['tipo'] == 'GIF':
            def quebrado(j, off, limite, assin, erro=erro):
                raise erro
            a['_funcao'] = quebrado
    return cat


def varrer_gif(erro, **kw):
    log = []
    cat = catalogo_com_gif_quebrado(erro)
    imagem = com_folga(A.gif()) + A.png()
    from test_carving import Memoria
    v = carving.Varredor(Memoria(imagem), cat, 'profunda', 4096, trabalhadores=0)
    v.registrar = log.append
    achados, ruins = [], 0
    for _, novos, r in v.blocos(0):
        achados += novos
        ruins += r
    return v, achados, ruins, log


class TestExcecaoDoValidador(unittest.TestCase):
    def test_oserror_e_erro_de_leitura_e_nao_de_validador(self):
        v, achados, ruins, log = varrer_gif(OSError(5, 'I/O error'))
        self.assertEqual((v.erros_validador, v.erros_memoria, ruins), (0, 0, 1))
        self.assertEqual([a['tipo'] for a in achados], ['PNG'])

    def test_memoryerror_e_contado_a_parte_e_vai_para_o_log_com_tipo_e_offset(self):
        v, achados, ruins, log = varrer_gif(MemoryError())
        self.assertEqual((v.erros_validador, v.erros_memoria, ruins), (0, 1, 0))
        self.assertEqual(len(log), 1)
        self.assertIn('GIF', log[0])
        self.assertIn('1024', log[0])
        self.assertEqual([a['tipo'] for a in achados], ['PNG'])

    def test_outras_excecoes_contam_e_so_a_primeira_de_cada_validador_vai_para_o_log(self):
        cat = carving.carregar()
        chamadas = []

        def quebrado(j, off, limite, assin):
            chamadas.append(off)
            raise ValueError('dado maluco')
        for a in cat.assinaturas:
            if a['tipo'] == 'GIF':
                a['_funcao'] = quebrado
        from test_carving import Memoria
        gif = A.gif()
        v = carving.Varredor(Memoria(com_folga(gif) + gif + bytes(2000) + gif), cat, 'profunda', 4096, trabalhadores=0)
        log = []
        v.registrar = log.append
        for _ in v.blocos(0):
            pass
        self.assertEqual(v.erros_validador, len(chamadas))
        self.assertGreaterEqual(v.erros_validador, 3)
        self.assertEqual(v.erros_memoria, 0)
        self.assertEqual(len(log), 1, log)
        self.assertIn('ValueError', log[0])


class TestAvisoFinal(unittest.TestCase):
    def test_sem_erro_nao_ha_aviso(self):
        self.assertIsNone(varredura.aviso_erros_internos(0, 0))

    def test_com_erro_interno_diz_quantos_e_que_nao_e_defeito_do_disco(self):
        t = varredura.aviso_erros_internos(7, 0)
        self.assertIn('7 trechos', t)
        self.assertIn('erro interno do programa', t)
        self.assertIn('não é defeito do disco', t)

    def test_com_falta_de_memoria_cita_a_memoria(self):
        self.assertIn('2 por falta de memória', varredura.aviso_erros_internos(7, 2))
        self.assertIn('falta de memória', varredura.aviso_erros_internos(0, 2))


class TestCheckpointEJob(BaseVarredura):
    def quebrar_jpg(self):
        def quebrado(j, off, limite, a):
            raise RuntimeError('bug')
        p = mock.patch.dict(validar.VALIDADORES, {'jpg': quebrado})
        p.start()
        self.addCleanup(p.stop)

    def test_pausar_e_retomar_mantem_o_contador_e_o_aviso_final_aparece(self):
        caminho, _, _ = montar_imagem(self.trabalho)
        self.quebrar_jpg()
        with mock.patch.dict(os.environ, {'RECDADOS_ATRASO_BLOCO': '0.03'}):
            job = self.varrer(caminho, bloco=65536)
            esperar(lambda: (self.ctx.store.obter_checkpoint(job['id']) or {}).get('erros_validador', 0) > 0, 30, 0.02)
            self.assertEqual(self.req('POST', '/api/jobs/%s/pausar' % job['id']).status_code, 200)
            self.esperar_estado(job['id'], 'pausado')
            antes = self.ctx.store.obter_checkpoint(job['id'])['erros_validador']
            self.assertGreater(antes, 0)
            self.assertEqual(self.req('POST', '/api/jobs/%s/retomar' % job['id']).status_code, 200)
            self.esperar_estado(job['id'], 'concluido')
        depois = self.ctx.store.obter_checkpoint(job['id'])['erros_validador']
        self.assertGreaterEqual(depois, antes)
        msg = self.req('GET', '/api/jobs/' + job['id']).get_json()['mensagem']
        self.assertIn('erro interno do programa', msg)
        self.assertIn('não é defeito do disco', msg)

    def test_sem_erro_o_job_conclui_sem_aviso(self):
        caminho, _, _ = montar_imagem(self.trabalho)
        job = self.varrer(caminho, bloco=65536)
        self.esperar_estado(job['id'], 'concluido')
        msg = self.req('GET', '/api/jobs/' + job['id']).get_json()['mensagem']
        self.assertNotIn('erro interno', msg)
        self.assertEqual(self.ctx.store.obter_checkpoint(job['id'])['erros_validador'], 0)


if __name__ == '__main__':
    unittest.main()
