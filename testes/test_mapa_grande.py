# -*- coding: utf-8 -*-
"""Mapa de imagem com milhões de faixas (disco grande e muito danificado): o checkpoint, a marcação de blocos e a rota
do mapa têm de continuar rápidos. Medido em 16/12 no HEAD anterior, com 2 milhões de faixas alternadas (boa/ruim, 61 MB):
gravar o mapa 12,1 s, marcar um bloco 2,1 s, resumir para a tela 5,1 s a cada pergunta do painel."""
import json
import os
import random
import tempfile
import time
import unittest

import auxiliar  # noqa: F401  (põe a raiz no caminho)

from recuperacao.tipos import imagem

N = 2000000
SETOR = 512
LIMITE_GRAVAR_S = 10.0         # medido depois: ~1,9 s (folga para disco lento ou antivírus)
LIMITE_MARCAR_S = 0.05         # medido depois: ~0,005 s
LIMITE_MB = 70                 # medido: ~56 MB
MAX_FAIXAS_TELA = 2000


def marcar_antigo(faixas, ini, fim, estado):
    """Versão linear original, só para conferir que a nova dá o mesmo resultado."""
    novo, posto = [], False
    for a, b, e in faixas:
        if b <= ini or a >= fim:
            if a >= fim and not posto:
                novo.append([ini, fim, estado])
                posto = True
            novo.append([a, b, e])
            continue
        if a < ini:
            novo.append([a, ini, e])
        if not posto:
            novo.append([ini, fim, estado])
            posto = True
        if b > fim:
            novo.append([fim, b, e])
    if not posto:
        novo.append([ini, fim, estado])
    juntas = []
    for f in novo:
        if juntas and juntas[-1][2] == f[2] and juntas[-1][1] == f[0]:
            juntas[-1][1] = f[1]
        else:
            juntas.append(f)
    faixas[:] = juntas


class TestMapaGrande(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faixas = [[i * SETOR, (i + 1) * SETOR, 'ok' if i % 2 == 0 else 'ruim'] for i in range(N)]
        cls.tamanho = N * SETOR
        cls.pasta = tempfile.TemporaryDirectory()
        cls.destino = os.path.join(cls.pasta.name, 'disco.img')
        cls.mapa = imagem.caminho_mapa(cls.destino)
        t = time.monotonic()
        imagem.salvar_mapa(cls.mapa, cls.faixas, 'origem', cls.tamanho)
        cls.gravar_s = time.monotonic() - t

    @classmethod
    def tearDownClass(cls):
        cls.pasta.cleanup()

    def test_checkpoint_rapido_e_pequeno(self):
        mb = os.path.getsize(self.mapa) / 1e6
        print('\n  gravar mapa de %d faixas: %.2f s, %.1f MB' % (N, self.gravar_s, mb))
        self.assertLess(self.gravar_s, LIMITE_GRAVAR_S)
        self.assertLess(mb, LIMITE_MB)

    def test_mapa_gravado_volta_igual(self):
        self.assertEqual(imagem.carregar_mapa(self.mapa, self.tamanho, 'origem'), self.faixas)

    def test_marcar_bloco_nao_percorre_a_lista(self):
        f = [list(x) for x in self.faixas]
        t = time.monotonic()
        for k in range(20):
            imagem.marcar(f, (1000 + k) * SETOR, (1001 + k) * SETOR, 'ok')
        s = (time.monotonic() - t) / 20
        print('\n  marcar um bloco: %.6f s' % s)
        self.assertLess(s, LIMITE_MARCAR_S)

    def test_marcar_igual_a_versao_linear(self):
        rnd = random.Random(7)
        a = [[0, 4000, 'pendente']]
        b = [[0, 4000, 'pendente']]
        for _ in range(600):
            ini = rnd.randrange(0, 3990)
            fim = min(4000, ini + rnd.randrange(1, 300))
            est = rnd.choice(['ok', 'ruim', 'suspeito', 'pulado', 'pendente'])
            imagem.marcar(a, ini, fim, est)
            marcar_antigo(b, ini, fim, est)
            self.assertEqual(a, b)

    def test_rota_do_mapa_resume_sem_perder_ruins(self):
        t = time.monotonic()
        r = imagem.resumir_mapa(self.destino)
        primeira_s = time.monotonic() - t
        t = time.monotonic()
        r2 = imagem.resumir_mapa(self.destino)
        segunda_s = time.monotonic() - t
        print('\n  resumir: 1a %.2f s, 2a (mesmo arquivo) %.4f s, %d bytes de JSON'
              % (primeira_s, segunda_s, len(json.dumps(r))))
        self.assertLessEqual(len(r['faixas']), MAX_FAIXAS_TELA)
        self.assertLess(len(json.dumps(r)), 200 * 1024)
        self.assertEqual(r['totais']['ruim'], self.tamanho // 2)
        self.assertEqual(r['totais']['ok'], self.tamanho // 2)
        self.assertTrue(r['resumido'])
        self.assertIn('ruim', {x['estado'] for x in r['faixas']})
        self.assertLess(segunda_s, 0.1)          # o painel pergunta toda hora: sem reler 2 milhões de faixas
        self.assertEqual(r2, r)

    def test_resumo_acompanha_mudanca_do_mapa(self):
        d = os.path.join(self.pasta.name, 'outro.img')
        m = imagem.caminho_mapa(d)
        imagem.salvar_mapa(m, [[0, 100, 'ok']], 'o', 100)
        self.assertEqual(imagem.resumir_mapa(d)['totais']['ruim'], 0)
        imagem.salvar_mapa(m, [[0, 40, 'ok'], [40, 100, 'ruim']], 'o', 100)
        self.assertEqual(imagem.resumir_mapa(d)['totais']['ruim'], 60)


if __name__ == '__main__':
    unittest.main()
