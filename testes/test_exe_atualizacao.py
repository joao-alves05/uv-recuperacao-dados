# -*- coding: utf-8 -*-
"""Trocar o .exe: o serviço velho (de outro executável) continua no ar na porta e o iniciar o reaproveitava."""
import io
import json
import os
import sys
import unittest
from unittest import mock

from auxiliar import CasoComPasta, porta_livre

import iniciar
from recuperacao import servico


def exe_falso(pasta, nome='RecuperacaoDeDados.exe', conteudo=b'versao 1'):
    caminho = os.path.join(pasta, nome)
    with open(caminho, 'wb') as f:
        f.write(conteudo)
    return caminho


def resposta_saude(dados):
    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    return R(json.dumps(dados).encode())


class TestSaudeDoServico(CasoComPasta):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {'RECDADOS_DADOS': self.dados, 'RECDADOS_PORTA': str(porta_livre())})
        p.start()
        self.addCleanup(p.stop)
        self.ctx = servico.Contexto()
        self.app = servico.criar_app(self.ctx)
        self.ctx.iniciar()
        self.addCleanup(self.ctx.store.fechar)
        self.addCleanup(self.ctx.executor.encerrar, 5.0)

    def saude(self):
        return self.app.test_client().get('/api/saude', base_url='http://127.0.0.1:%s' % os.environ['RECDADOS_PORTA']).get_json()

    def test_em_python_a_saude_nao_traz_a_identidade_do_executavel(self):
        self.assertNotIn('exe', self.saude())

    def test_no_exe_a_saude_traz_caminho_tamanho_e_data_do_executavel(self):
        exe = exe_falso(self.trabalho)
        with mock.patch.object(sys, 'frozen', True, create=True), mock.patch.object(sys, 'executable', exe):
            dados = self.saude()
        info = os.stat(exe)
        self.assertEqual(dados['exe'], {'caminho': os.path.abspath(exe), 'tamanho': info.st_size,
                                        'mtime_ns': info.st_mtime_ns})

    def test_identidade_do_servico_e_a_do_iniciar_sao_a_mesma(self):
        exe = exe_falso(self.trabalho)
        with mock.patch.object(sys, 'executable', exe):
            self.assertEqual(servico.identidade_exe(), iniciar.identidade_exe())


class TestServicoDesatualizado(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.exe = exe_falso(self.trabalho)
        for p in (mock.patch.object(sys, 'frozen', True, create=True), mock.patch.object(sys, 'executable', self.exe)):
            p.start()
            self.addCleanup(p.stop)

    def com_saude(self, dados):
        return mock.patch.object(iniciar.urllib.request, 'urlopen', return_value=resposta_saude(dados))

    def test_mesma_identidade_nao_esta_desatualizado(self):
        with self.com_saude({'ok': True, 'versao': 'x', 'exe': iniciar.identidade_exe()}):
            self.assertFalse(iniciar.servico_desatualizado(1))

    def test_outro_arquivo_outro_tamanho_ou_outra_data_esta_desatualizado(self):
        meu = iniciar.identidade_exe()
        for mudanca in ({'caminho': os.path.join(self.trabalho, 'outro.exe')}, {'tamanho': meu['tamanho'] + 1},
                        {'mtime_ns': meu['mtime_ns'] + 1}):
            with self.com_saude({'ok': True, 'versao': 'x', 'exe': dict(meu, **mudanca)}):
                self.assertTrue(iniciar.servico_desatualizado(1), mudanca)

    def test_servico_velho_sem_o_campo_esta_desatualizado(self):
        with self.com_saude({'ok': True, 'versao': '1.0.0-fase1'}):
            self.assertTrue(iniciar.servico_desatualizado(1))

    def test_fora_do_exe_nao_compara_nem_consulta(self):
        with mock.patch.object(sys, 'frozen', False), mock.patch.object(iniciar.urllib.request, 'urlopen') as abrir:
            self.assertFalse(iniciar.servico_desatualizado(1))
        abrir.assert_not_called()


class TestPrincipalTrocaOServico(unittest.TestCase):
    def rodar(self, desatualizado, desligar_ok=True, no_ar=True):
        estado = {'no_ar': no_ar, 'subidas': 0, 'desligadas': 0, 'abertas': []}

        def desligar(porta):
            estado['desligadas'] += 1
            estado['no_ar'] = not desligar_ok
            return desligar_ok

        def subir():
            estado['subidas'] += 1
            estado['no_ar'] = True

        erro = io.StringIO()
        saida = io.StringIO()
        with mock.patch.object(sys, 'stderr', erro), mock.patch.object(sys, 'stdout', saida), \
                mock.patch.object(iniciar.config, 'garantir_pastas'):
            codigo = iniciar.principal(no_ar=lambda p: estado['no_ar'], subir=subir, esperar=lambda p: True,
                                       abrir=estado['abertas'].append, trava=lambda: True, identidade=lambda p: True,
                                       ticket=lambda p: 'T', desligar=desligar, desatualizado=lambda p: desatualizado)
        return codigo, estado, saida.getvalue(), erro.getvalue()

    def test_identidade_igual_reaproveita_o_servico(self):
        codigo, estado, saida, _ = self.rodar(False)
        self.assertEqual((codigo, estado['desligadas'], estado['subidas'], len(estado['abertas'])), (0, 0, 0, 1))
        self.assertNotIn('Atualizando', saida)

    def test_identidade_diferente_desliga_sobe_e_abre(self):
        codigo, estado, saida, _ = self.rodar(True)
        self.assertEqual((codigo, estado['desligadas'], estado['subidas'], len(estado['abertas'])), (0, 1, 1, 1))
        self.assertIn('Atualizando o programa', saida)
        self.assertIn('continua de onde parou', saida)

    def test_porta_que_nao_libera_da_mensagem_e_nao_sobe_segundo_servico(self):
        codigo, estado, _, erro = self.rodar(True, desligar_ok=False)
        self.assertEqual((codigo, estado['subidas'], estado['abertas']), (1, 0, []))
        self.assertIn('Não consegui fechar a versão antiga', erro)

    def test_sem_servico_no_ar_nao_consulta_a_identidade(self):
        chamado = []
        with mock.patch.object(iniciar.config, 'garantir_pastas'):
            iniciar.principal(no_ar=lambda p: False, subir=lambda: None, esperar=lambda p: True, abrir=lambda u: None,
                              trava=lambda: True, identidade=lambda p: True, ticket=lambda p: 'T',
                              desatualizado=lambda p: chamado.append(1))
        self.assertEqual(chamado, [])


class TestDesligarPedeComOToken(unittest.TestCase):
    def test_desligar_envia_o_token_e_espera_a_porta_liberar(self):
        pedidos = []

        def abrir(req, timeout=None):
            pedidos.append((req.full_url, req.get_method(), req.headers.get('X-recdados-token')))
            return resposta_saude({})

        with mock.patch.object(iniciar.urllib.request, 'urlopen', abrir), \
                mock.patch.object(iniciar.config, 'obter_token', return_value='tok'), \
                mock.patch.object(iniciar, 'servico_no_ar', return_value=False):
            self.assertTrue(iniciar.desligar_servico(1234))
        self.assertEqual(pedidos[0][1:], ('POST', 'tok'))
        self.assertTrue(pedidos[0][0].endswith('/api/desligar'))

    def test_porta_que_nao_libera_no_prazo_devolve_falso(self):
        with mock.patch.object(iniciar.urllib.request, 'urlopen', return_value=resposta_saude({})), \
                mock.patch.object(iniciar.config, 'obter_token', return_value='tok'), \
                mock.patch.object(iniciar, 'servico_no_ar', return_value=True):
            self.assertFalse(iniciar.desligar_servico(1234, espera=0.3))


if __name__ == '__main__':
    unittest.main()
