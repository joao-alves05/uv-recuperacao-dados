# -*- coding: utf-8 -*-
"""SD-A7: diagnóstico honesto quando a busca num cartão acha pouco ou nada (zerado, embaralhado, não responde).
Sai do que a busca já leu (trechos espalhados de cada bloco), sem leitura extra; fica no checkpoint do job (`diagnostico`)
e na mensagem final. Imagens sintéticas em pasta temporária, banco temporário; nenhum disco real."""
import os
import unittest
from unittest import mock

import auxiliar  # noqa: F401
from auxiliar import CasoComPasta, esperar

import amostras as A
from recuperacao import carving, leitor
from recuperacao.executor import Executor
from recuperacao.jobs import JobStore
from recuperacao.tipos import varredura
from test_sumico_varredura import Cartao
from test_varredura import montar_imagem

BLOCO = 65536
MIB = 1024 * 1024
JARGAO = ('entropia', 'trim', 'setor', 'controlador', 'criptograf', 'bloco', 'carving', 'checkpoint')


class Base(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.store = JobStore(os.path.join(self.dados, 'jobs.db'))
        self.addCleanup(self.store.fechar)
        self.executor = Executor(self.store, {'varredura': varredura})
        self.executor.iniciar()
        self.addCleanup(self.executor.encerrar, 5.0)

    def cartao(self, conteudo, nome='cartao.img'):
        caminho = os.path.join(self.trabalho, nome)
        with open(caminho, 'wb') as f:
            f.write(conteudo)
        return caminho

    def varrer(self, caminho, modo='rapida'):
        j = self.store.criar('varredura', caminho, varredura.destino_de(caminho), {'modo': modo, 'bloco': BLOCO})
        self.executor.submeter(j['id'])
        j = esperar(lambda: (x := self.store.obter(j['id']))['estado'] in ('concluido', 'falhou', 'pausado') and x,
                    60, 0.02, 'job não terminou')
        self.assertEqual(j['estado'], 'concluido', j.get('mensagem'))
        return j, varredura.diagnostico_do_job(self.store, j['id'])

    def confere_texto(self, d):
        for campo in ('codigo', 'titulo', 'o_que_fazer'):
            self.assertTrue(d[campo])
        texto = (d['titulo'] + ' ' + d['o_que_fazer']).lower()
        for p in JARGAO:
            self.assertNotIn(p, texto)


class TestDiagnostico(Base):
    def test_zerado(self):
        j, d = self.varrer(self.cartao(bytes(8 * MIB)))
        self.assertEqual(d['codigo'], 'zerado')
        self.confere_texto(d)
        self.assertIn('laboratório', d['o_que_fazer'])
        self.assertIn('Não grave nada', d['o_que_fazer'])
        self.assertIn(d['titulo'][1:], j['mensagem'])             # aparece para o leigo na mensagem do job

    def test_embaralhado(self):
        j, d = self.varrer(self.cartao(os.urandom(8 * MIB)), 'profunda')
        self.assertEqual(d['codigo'], 'embaralhado')
        self.confere_texto(d)
        self.assertIn('Pode ser', d['o_que_fazer'])
        self.assertIn('celular', d['o_que_fazer'])
        self.assertIn('nuvem', d['o_que_fazer'])

    def test_nao_responde(self):
        caminho = self.cartao(bytes(2 * MIB))
        c = Cartao(caminho, ruins=[s for s in range(2 * MIB // 512) if s % 4])        # 75% dos setores dão erro
        c.original = leitor.abrir
        p = mock.patch.object(leitor, 'abrir', c.abrir)
        p.start()
        self.addCleanup(p.stop)
        j, d = self.varrer(caminho)
        self.assertEqual(d['codigo'], 'nao_responde')
        self.confere_texto(d)
        self.assertIn('outra entrada', d['o_que_fazer'])

    def test_cartao_normal_com_poucas_fotos_nao_recebe_diagnostico(self):
        caminho, info, _ = montar_imagem(self.trabalho)
        j, d = self.varrer(caminho)
        self.assertIsNone(d)
        self.assertEqual(j['mensagem'], 'Concluído.')

    def test_cartao_vazio_com_uma_foto_nao_e_zerado(self):
        img = bytearray(8 * MIB)
        foto = A.jpeg(semente=5)
        img[3 * MIB:3 * MIB + len(foto)] = foto
        j, d = self.varrer(self.cartao(bytes(img)))
        self.assertIsNone(d)

    def test_achado_ruim_em_dado_aleatorio_nao_anula_o_diagnostico(self):
        img = bytearray(os.urandom(8 * MIB))
        cab = b'\xff\xd8\xff\xe0\x00\x04\x00\x00\xff\xc0\x00\x0b\x08\x00\x10\x00\x10\x01\x01\x11\x00\x12'
        img[3 * MIB:3 * MIB + len(cab)] = cab                 # começo de JPG sem imagem depois: o validador diz `ruim`
        j, d = self.varrer(self.cartao(bytes(img)), 'profunda')
        estados = [l['estado'] for l in self.store._con().execute('SELECT estado FROM achados WHERE job_id=?', (j['id'],))]
        self.assertIn('ruim', estados)
        self.assertNotIn('bom', estados)
        self.assertEqual(d['codigo'], 'embaralhado')

    def test_cartao_cheio_de_dado_alheio_com_uma_foto_nao_e_embaralhado(self):
        img = bytearray(os.urandom(8 * MIB))
        foto = A.jpeg(semente=5)
        img[3 * MIB:3 * MIB + len(foto)] = foto
        j, d = self.varrer(self.cartao(bytes(img)), 'profunda')
        self.assertIsNone(d)

    def test_cartao_novo_de_fabrica_nao_se_distingue_de_zerado_e_o_texto_nao_afirma_apagamento(self):
        img = bytearray(8 * MIB)
        img[0:512] = (b'\xeb\x58\x90MSDOS5.0' + bytes(500) + b'\x55\xaa')        # só o começo de um sistema de arquivos novo
        j, d = self.varrer(self.cartao(bytes(img)))
        self.assertEqual(d['codigo'], 'zerado')                  # o conteúdo é igual ao de um cartão apagado: não dá para separar
        self.assertIn('Se o cartão já teve', d['o_que_fazer'])   # por isso o texto é condicional...
        self.assertIn('novo e nunca foi usado', d['o_que_fazer'])    # ...e diz que cartão novo está certo

    def test_cartao_minusculo_nao_tem_base_para_diagnosticar(self):
        j, d = self.varrer(self.cartao(bytes(64 * 1024)))
        self.assertIsNone(d)

    def test_amostragem_de_trechos(self):
        self.assertEqual(carving.amostrar(bytes(8192), 8192), (8, 8, 0))
        self.assertEqual(carving.amostrar(b'\x00' * 100, 100), (0, 0, 0))
        self.assertEqual(carving.amostrar(b'hello world ' * 400, 4800)[2], 0)      # texto não é "embaralhado"


if __name__ == '__main__':
    unittest.main()
