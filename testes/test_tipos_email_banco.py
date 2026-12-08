# -*- coding: utf-8 -*-
"""Tipos da família e-mail/banco no carving: PST/OST/PAB (e, nos commits seguintes, DBF, MDB/ACCDB, KDBX/KDB)."""
import hashlib
import unittest

import amostras as A
import amostras_email_banco as E
from test_carving import Memoria, com_folga, varrer

from recuperacao import carving, validar


def validar_com(nome, tipo, dados, off=0):
    cat = carving.carregar()
    a = next(x for x in cat.assinaturas if x['tipo'] == tipo and x['validar'] == nome)
    return validar.VALIDADORES[nome](validar.Janela(Memoria(dados)), off, len(dados) - off, a)


def varrido(arq, tipo, modo, antes):
    """Enterra `arq` no meio de lixo e varre: devolve os achados do `tipo`."""
    img = A.aleatorio(antes, 11) + arq + A.aleatorio(5000, 12)
    return [a for a in varrer(img, modo)[0] if a['tipo'] == tipo], img


class Pst(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo(self):
        for cliente, tipo, ext in ((b'SM', 'PST', 'pst'), (b'SO', 'OST', 'ost'), (b'AB', 'PAB', 'pab')):
            for versao in (14, 23, 36):
                arq = E.pst(cliente, versao)
                r = validar_com('pst', 'PST', bytes(100) + arq + bytes(3000), 100)
                self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao']), ('bom', len(arq), tipo, ext), versao)

    def test_cortado_e_parcial_ate_o_ultimo_setor(self):
        arq = E.pst()
        for corte in (0x20000, 0x20000 + 300):
            r = validar_com('pst', 'PST', arq[:corte])
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', 0x20000))
        r = validar_com('pst', 'PST', E.pst(versao=14)[:0x30000])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', 0x30000))

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = E.pst()
        cab = arq[:564]
        self.assertIsNone(validar_com('pst', 'PST', cab + A.aleatorio(300000, 3)))
        self.assertIsNone(validar_com('pst', 'PST', cab + bytes(300000)))
        self.assertIsNone(validar_com('pst', 'PST', b'!BDN' + A.aleatorio(300000, 4)))
        self.assertIsNone(validar_com('pst', 'PST', b'!BDN' + bytes(300000)))
        for versao in (14, 36):
            cab = E.pst(versao=versao)[:564]
            self.assertIsNone(validar_com('pst', 'PST', cab + A.aleatorio(300000, 5)), versao)

    def test_campos_incoerentes_nao_viram_achado(self):
        arq = bytearray(E.pst())
        for pos, valor in ((8, b'XX'), (10, b'\x07\x00'), (14, b'\x00'), (184, b'\x10\x00\x00\x00\x00\x00\x00\x00'),
                           (192, b'\x01\x44\x00\x00\x00\x00\x00\x00')):
            ruim = bytearray(arq)
            ruim[pos:pos + len(valor)] = valor
            self.assertIsNone(validar_com('pst', 'PST', bytes(ruim)), pos)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq = E.pst(b'SO')
        for modo, antes in (('rapida', 4096), ('profunda', 4099)):
            achados, img = varrido(arq, 'OST', modo, antes)
            self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                             [('bom', len(arq), antes, 'documento', 'ost')], modo)
            a = achados[0]
            self.assertEqual(hashlib.sha256(img[a['offset']:a['offset'] + a['tamanho']]).hexdigest(),
                             hashlib.sha256(arq).hexdigest())


if __name__ == '__main__':
    unittest.main()
