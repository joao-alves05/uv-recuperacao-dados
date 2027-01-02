# -*- coding: utf-8 -*-
"""SD-A8: AVCHD/M2TS/MTS (192) e TS (188) de câmera: fim decidido pela cadência de sync, com teto e nota quando não confirmado."""
import auxiliar  # noqa: F401
import unittest

import amostras as A
from test_carving import Memoria, com_folga, varrer

from recuperacao import validar

PAT = bytes([0x47, 0x40, 0x00, 0x10])


def pacote(i, passo):
    corpo = bytes(b if b != 0x47 else 0x46 for b in A.aleatorio(184, i + 1))
    cab = PAT if i == 0 else bytes([0x47, 0x01, 0x00, 0x10 | (i & 15)])
    p = cab + corpo
    return (bytes([0, 0, 0, i & 255]) + p) if passo == 192 else p


def arquivo(passo, n=150):
    return b''.join(pacote(i, passo) for i in range(n))


def validar_ts(dados, passo, limite=None):
    a = {'tipo': 'MTS', 'cabecalho_offset': 4} if passo == 192 else {'tipo': 'TS'}
    return validar.ts(validar.Janela(Memoria(dados)), 0, limite or len(dados), a)


class VideoM2ts(unittest.TestCase):
    def test_cortado_no_meio_de_pacote_avisa_fim_nao_confirmado(self):
        for passo in (188, 192):
            r = validar_ts(arquivo(passo)[:passo * 120 + 50], passo)
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', passo * 120), passo)
            self.assertIn('não foi confirmado', r['nota'], passo)

    def test_teto_para_com_cadencia_valendo_e_avisa(self):
        for passo in (188, 192):
            r = validar_ts(arquivo(passo), passo, limite=passo * 100)
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', passo * 100), passo)
            self.assertIn('não foi confirmado', r['nota'], passo)

    def test_inteiro_confirmado_sem_nota(self):
        for passo in (188, 192):
            arq = arquivo(passo)
            r = validar_ts(arq + bytes(500), passo)
            self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)), passo)
            self.assertNotIn('nota', r)

    def test_varredura_acha_m2ts_no_meio_e_ignora_aleatorio(self):
        arq = arquivo(192)
        achados = [a for a in varrer(com_folga(arq, 4096, 8192))[0] if a['tipo'] == 'MTS']
        self.assertEqual([(a['offset'], a['tamanho'], a['estado']) for a in achados], [(4096, len(arq), 'bom')])
        lixo = bytearray(A.aleatorio(300000, 11))
        for i in range(0, len(lixo) - 2, 101):
            lixo[i:i + 3] = b'\x47\x40\x00'
        self.assertEqual([a for a in varrer(bytes(lixo))[0] if a['tipo'] in ('TS', 'MTS')], [])


if __name__ == '__main__':
    unittest.main()
