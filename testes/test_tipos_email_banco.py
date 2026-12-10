# -*- coding: utf-8 -*-
"""Tipos da família e-mail/banco no carving: PST/OST/PAB e DBF, MDB/ACCDB (e, no commit seguinte, KDBX/KDB)."""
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


class Dbf(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo(self):
        for versao, costas in ((0x03, 0), (0x83, 0), (0x30, 263), (0xF5, 0)):
            arq = E.dbf(versao=versao, costas=costas)
            r = validar_com('dbf', 'DBF', bytes(100) + arq + bytes(3000), 100)
            self.assertEqual((r['estado'], r['tamanho'], r['data']), ('bom', len(arq), '2024-05-17 00:00:00'), versao)

    def test_tabela_vazia_com_o_1a_e_bom(self):
        arq = E.dbf(n=0)
        self.assertEqual(validar_com('dbf', 'DBF', arq + bytes(900))['tamanho'], len(arq))
        self.assertIsNone(validar_com('dbf', 'DBF', E.dbf(n=0, fim=False) + bytes(900)))

    def test_cortado_e_parcial_ate_o_ultimo_registro_inteiro(self):
        arq = E.dbf()
        cab, reg = 32 + 32 * 4 + 1, 1 + 20 + 10 + 8 + 1
        r = validar_com('dbf', 'DBF', arq[:cab + 29 * reg + 17])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', cab + 29 * reg))

    def test_registros_zerados_no_meio_sao_parcial_ate_ali(self):
        arq = bytearray(E.dbf())
        cab, reg = 32 + 32 * 4 + 1, 1 + 20 + 10 + 8 + 1
        arq[cab + 20 * reg:-1] = bytes(len(arq) - 1 - cab - 20 * reg)
        r = validar_com('dbf', 'DBF', bytes(arq))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', cab + 20 * reg))

    def test_sem_a_marca_1a_nao_fecha(self):
        arq = E.dbf(fim=False)
        r = validar_com('dbf', 'DBF', arq + bytes(500))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', len(arq)))

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = E.dbf()
        cab = arq[:32 + 32 * 4 + 1]
        for i in range(30):
            self.assertIsNone(validar_com('dbf', 'DBF', cab + A.aleatorio(5000, i)), i)
        self.assertIsNone(validar_com('dbf', 'DBF', cab + bytes(5000)))
        for versao in (0x03, 0x30, 0x83, 0xF5):
            self.assertIsNone(validar_com('dbf', 'DBF', bytes([versao]) + A.aleatorio(9000, versao)))
            self.assertIsNone(validar_com('dbf', 'DBF', bytes([versao]) + bytes(9000)))

    def test_cabecalho_incoerente_nao_vira_achado(self):
        arq = bytearray(E.dbf())
        for pos, valor in ((2, 13), (3, 32), (8, 99), (10, 7), (32, ord('1')), (32 + 11, ord('Z')), (32 + 16, 0), (12, 1)):
            ruim = bytearray(arq)
            ruim[pos] = valor
            self.assertIsNone(validar_com('dbf', 'DBF', bytes(ruim)), pos)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq = E.dbf(versao=0x83)
        for modo, antes in (('rapida', 4096), ('profunda', 4099)):
            achados, img = varrido(arq, 'DBF', modo, antes)
            self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                             [('bom', len(arq), antes, 'banco', 'dbf')], modo)
            a = achados[0]
            self.assertEqual(hashlib.sha256(img[a['offset']:a['offset'] + a['tamanho']]).hexdigest(),
                             hashlib.sha256(arq).hexdigest())


class Mdb(unittest.TestCase):
    def test_inteiro_seguido_de_zeros_ou_lixo_e_bom_com_o_tamanho_certo(self):
        for versao, tipo, ext in ((0, 'MDB', 'mdb'), (1, 'MDB', 'mdb'), (2, 'ACCDB', 'accdb'), (4, 'ACCDB', 'accdb')):
            arq = E.mdb(versao=versao)
            for depois in (bytes(9000), A.aleatorio(9000, 5)):
                r = validar_com('mdb', tipo, bytes(100) + arq + depois, 100)
                self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao']), ('bom', len(arq), tipo, ext), versao)

    def test_cortado_e_parcial_ate_a_ultima_pagina_inteira(self):
        arq = E.mdb()
        for corte in (4096 * 25 + 1500, 4096 * 25):
            r = validar_com('mdb', 'MDB', arq[:corte])
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', 4096 * 25), corte)

    def test_pagina_zerada_ou_sobrescrita_no_meio_termina_o_banco_ali(self):
        arq = bytearray(E.mdb())
        arq[4096 * 12:4096 * 13] = bytes(4096)
        r = validar_com('mdb', 'MDB', bytes(arq))
        self.assertEqual((r['estado'], r['tamanho']), ('bom', 4096 * 12))

    def test_lixo_ou_zeros_depois_da_marca_nao_viram_achado(self):
        cab = E.mdb()[:4096]
        for versao in (0, 1, 2):
            cab = E.mdb(versao=versao)[:4096 if versao else 2048]
            self.assertIsNone(validar_com('mdb', 'ACCDB' if versao == 2 else 'MDB', cab + A.aleatorio(60000, 8)), versao)
            self.assertIsNone(validar_com('mdb', 'ACCDB' if versao == 2 else 'MDB', cab + bytes(60000)), versao)
        self.assertIsNone(validar_com('mdb', 'MDB', E.mdb(paginas=2)))        # poucas páginas para ser um banco

    def test_marca_incoerente_nao_vira_achado(self):
        arq = bytearray(E.mdb())
        for pos, valor in ((0, 7), (20, 2), (20, 9), (4, ord('X'))):
            ruim = bytearray(arq)
            ruim[pos] = valor
            self.assertIsNone(validar_com('mdb', 'MDB', bytes(ruim)), pos)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for versao, tipo, ext in ((1, 'MDB', 'mdb'), (3, 'ACCDB', 'accdb')):
            arq = E.mdb(versao=versao)
            for modo, antes in (('rapida', 4096), ('profunda', 4099)):
                achados, img = varrido(arq, tipo, modo, antes)
                self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                                 [('bom', len(arq), antes, 'banco', ext)], (versao, modo))
                a = achados[0]
                self.assertEqual(hashlib.sha256(img[a['offset']:a['offset'] + a['tamanho']]).hexdigest(),
                                 hashlib.sha256(arq).hexdigest())


if __name__ == '__main__':
    unittest.main()
