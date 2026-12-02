# -*- coding: utf-8 -*-
"""TIFF/RAW acima do teto de tamanho: sai `parcial`, cortado no limite, e nunca some do resultado."""
import struct
import unittest

from test_orf_rw2 import monta

from recuperacao import validar

MIB = 1 << 20
TETO = 256 * MIB


class LeitorDeZeros:
    """Mídia de `tamanho` bytes: o começo é `cabeca` e o resto são zeros (nada de 300 MiB na memória)."""

    def __init__(self, cabeca, tamanho):
        self.cabeca, self.tamanho = cabeca, tamanho

    def ler(self, off, n):
        n = max(0, min(n, self.tamanho - off))
        parte = self.cabeca[off:off + n]
        return parte + bytes(n - len(parte))


def declarado(cab, strip, prox=0):
    """Cabeçalho + IFD de um TIFF/RAW que declara uma tira de `strip` bytes logo depois do IFD."""
    base = 8 + 2 + 5 * 12 + 4
    campos = [(256, 3, 1, 16), (257, 3, 1, 12), (273, 4, 1, base), (279, 4, 1, strip), (258, 3, 1, 16)]
    return monta(cab, campos, b'', prox=prox)


def avaliar(cabeca, tamanho_midia, teto=TETO):
    """Do jeito do Varredor._avaliar: limite = min(teto da assinatura, o que resta na mídia)."""
    a = {'tipo': 'TIFF', 'tamanho_max': teto}
    return validar.tiff(validar.Janela(LeitorDeZeros(cabeca, tamanho_midia)), 0, min(teto, tamanho_midia), a)


class TiffGrande(unittest.TestCase):
    def test_tiff_com_tiras_ate_300_mib_sai_parcial_no_limite(self):
        for cab, tipo in ((b'II*\x00', 'TIFF'), (b'MM\x00*', 'TIFF'), (b'IIRO', 'ORF'), (b'IIU\x00', 'RW2')):
            r = avaliar(declarado(cab, 300 * MIB), 310 * MIB)
            self.assertIsNotNone(r, cab)
            self.assertEqual((r['estado'], r['tamanho'], r['tipo']), ('parcial', TETO, tipo), cab)

    def test_dentro_do_teto_continua_bom(self):
        cab = declarado(b'IIRO', 100 * MIB)
        r = avaliar(cab, 120 * MIB)
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(cab) + 100 * MIB))

    def test_laco_de_ifd_continua_sem_achado(self):
        for cab in (b'II*\x00', b'IIRO'):
            self.assertIsNone(avaliar(declarado(cab, 100 * MIB, prox=8), 120 * MIB), cab)

    def test_ifd_fora_do_teto_continua_sem_achado(self):
        cab = bytearray(declarado(b'II*\x00', 1000))
        cab[4:8] = struct.pack('<I', 300 * MIB)                 # IFD0 declarada além do teto
        self.assertIsNone(avaliar(bytes(cab), 310 * MIB))


if __name__ == '__main__':
    unittest.main()
