# -*- coding: utf-8 -*-
"""SD-A6: MP4/MOV de câmera. mdat sem tamanho ou absurdo não engole o disco; sem moov avisa; caixas de câmera não cortam."""
import auxiliar  # noqa: F401
import struct
import unittest
from unittest import mock

import amostras as A
from test_carving import Memoria

from recuperacao import validar
from recuperacao.validadores import video

ASSIN = {'tipo': 'MP4', 'tamanho_max': 1 << 33}
C = A._caixa


def iso(dados, off=0):
    return validar.iso(validar.Janela(Memoria(dados)), off, len(dados) - off, ASSIN)


def mdat_sem_tamanho(corpo):
    return struct.pack('>I', 0) + b'mdat' + corpo


class Mp4Camera(unittest.TestCase):
    def test_mdat_tamanho_zero_respeita_o_teto(self):
        pre = A.mp4(mdat=0)[:-8]
        dados = pre + mdat_sem_tamanho(A.aleatorio(50000, 7))
        with mock.patch.object(video, '_TETO_CAIXA', 3000):
            r = iso(dados)
        self.assertEqual(r['estado'], 'parcial')
        self.assertLessEqual(r['tamanho'], len(pre) + 3000 + 8)
        self.assertIn('incompleto', r['nota'])

    def test_mdat_tamanho_absurdo_respeita_o_teto(self):
        pre = A.mp4(mdat=0)[:-8]
        dados = pre + struct.pack('>I', 1) + b'mdat' + struct.pack('>Q', 1 << 60) + A.aleatorio(50000, 8)
        with mock.patch.object(video, '_TETO_CAIXA', 3000):
            r = iso(dados)
        self.assertLessEqual(r['tamanho'], len(pre) + 16 + 3000)
        self.assertEqual(r['estado'], 'parcial')
        self.assertIn('incompleto', r['nota'])

    def test_mdat_sem_tamanho_para_no_proximo_video(self):
        pre = A.mp4(mdat=0)[:-8]
        primeiro = pre + mdat_sem_tamanho(A.aleatorio(4000, 9))
        dados = primeiro + A.mp4(mdat=3000) + bytes(2000)
        r = iso(dados)
        self.assertEqual(r['tamanho'], len(primeiro))
        self.assertEqual(r['estado'], 'parcial')

    def test_sem_moov_continua_e_avisa(self):
        arq = A.mp4(mdat=3000, com_moov=False)
        r = iso(arq + bytes(1000))
        self.assertEqual(r['estado'], 'parcial')
        self.assertEqual(r['tamanho'], len(arq))
        self.assertIn('pode não abrir', r['nota'])

    def test_com_moov_nao_tem_nota(self):
        r = iso(A.mp4(mdat=3000) + bytes(1000))
        self.assertEqual(r['estado'], 'bom')
        self.assertNotIn('nota', r)

    def test_udta_antes_do_mdat_nao_corta(self):
        base = A.mp4(mdat=0)[:-8]
        arq = base + C(b'udta', bytes(40)) + C(b'mdat', A.aleatorio(3000, 3))
        r = iso(arq + bytes(500))
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)))

    def test_free_skip_wide_uuid_antes_do_mdat(self):
        base = A.mp4(mdat=0)[:-8]
        meio = C(b'free', bytes(20)) + C(b'skip', bytes(8)) + C(b'wide', b'') + C(b'uuid', bytes(40))
        arq = base + meio + C(b'mdat', A.aleatorio(3000, 3))
        r = iso(arq + bytes(500))
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)))


if __name__ == '__main__':
    unittest.main()
