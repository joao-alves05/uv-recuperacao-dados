# -*- coding: utf-8 -*-
"""M6: se o TOC da unidade falha (OSError), o UDF multissessão avisa que a lista pode ser de uma sessão antiga."""
import unittest

import auxiliar  # noqa: F401  (ajusta o sys.path)
import imagens_udf as iu
from recuperacao.sa import udf


class Mem:
    def __init__(self, d, sessoes=None, falha_toc=False):
        self.d, self.tamanho, self.ruins = d, len(d), []
        if falha_toc:
            def quebra():
                raise OSError('ioctl do TOC falhou')
            self.sessoes = quebra
        elif sessoes is not None:
            self.sessoes = lambda: sessoes

    def ler(self, off, n):
        return bytes(self.d[off:off + n])


def disco():
    antiga = iu.Sessao({'antigo.txt': b'a' * 300}, 0, rotulo='SESSAO1')
    nova = iu.Sessao({'novo.txt': b'n' * 300, 'antigo.txt': b'a' * 300}, 600, rotulo='SESSAO2')
    return iu.disco_udf([antiga, nova], 1500)


nomes = lambda v: sorted(e.caminho for e in v.varrer())


class TestTocFalha(unittest.TestCase):
    def test_toc_que_falha_avisa_que_a_lista_pode_ser_de_sessao_antiga(self):
        v = udf.reconhecer(Mem(disco(), falha_toc=True))
        self.assertEqual((v.rotulo, nomes(v)), ('SESSAO1', ['/antigo.txt']))       # abre pela sessão antiga, como antes
        self.assertIn('AVISO', v.limitacao)
        self.assertIn('TOC', v.limitacao)
        self.assertIn('Procurar em todas as sessões', v.limitacao)

    def test_toc_que_funciona_nao_ganha_aviso(self):
        v = udf.reconhecer(Mem(disco(), sessoes=[0, 600]))
        self.assertEqual(v.rotulo, 'SESSAO2')
        self.assertNotIn('AVISO', v.limitacao)

    def test_imagem_sem_metodo_sessoes_nao_ganha_aviso(self):
        v = udf.reconhecer(Mem(disco()))
        self.assertNotIn('AVISO', v.limitacao)

    def test_com_todas_as_sessoes_a_varredura_acha_a_nova_e_nao_avisa(self):
        v = udf.reconhecer(Mem(disco(), falha_toc=True), todas_sessoes=True)
        self.assertEqual(v.rotulo, 'SESSAO2')
        self.assertNotIn('AVISO', v.limitacao)


if __name__ == '__main__':
    unittest.main()
