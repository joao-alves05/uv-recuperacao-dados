# -*- coding: utf-8 -*-
"""ZIP com os dados danificados (resto zerado, byte trocado) mas a estrutura coerente: a validação confere o CRC-32."""
import io
import unittest
import zipfile
from unittest import mock

import amostras as A
from test_carving import Memoria

from recuperacao import validar
from recuperacao.validadores import compactado

ASSIN = {'tipo': 'ZIP'}


def zipar(metodo):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', metodo) as z:
        z.writestr('a.bin', A.aleatorio(6000, 3))
        z.writestr('b.txt', b'ola mundo ' * 3000)
        z.writestr('c.bin', A.aleatorio(9000, 4))
    return b.getvalue()


def validar_zip(dados, off=0):
    return validar.zip_(validar.Janela(Memoria(dados)), off, len(dados) - off, ASSIN)


class ZipZerado(unittest.TestCase):
    def test_inteiro_continua_bom(self):
        for m in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            z = zipar(m)
            r = validar_zip(bytes(100) + z, 100)
            self.assertEqual(r['estado'], 'bom', m)
            self.assertEqual(r['tamanho'], len(z))

    def test_dados_zerados_com_diretorio_central_intacto_vira_parcial(self):
        for m in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            z = zipar(m)
            i = z.find(b'PK\x01\x02')
            ruim = z[:i - 5000] + bytes(5000) + z[i:]       # fim dos dados da última entrada virou zeros
            self.assertEqual(len(ruim), len(z))
            self.assertEqual(validar_zip(ruim)['estado'], 'parcial', m)

    def test_truncado_com_resto_zerado_vira_parcial(self):
        z = zipar(zipfile.ZIP_STORED)
        ruim = z[:len(z) // 2] + bytes(len(z) - len(z) // 2)
        self.assertEqual(validar_zip(ruim)['estado'], 'parcial')

    def test_um_byte_trocado_no_meio_vira_parcial(self):
        for m in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            z = bytearray(zipar(m))
            meio = z.find(b'PK\x01\x02') // 2
            z[meio] ^= 0xFF
            self.assertEqual(validar_zip(bytes(z))['estado'], 'parcial', m)

    # M5: entrada que não dá para conferir (bzip2, lzma, cifrada, teto) não pode sair bom 100 como se fosse conferida
    def test_bzip2_e_lzma_com_zeros_no_meio_nao_saem_bom_100(self):
        for m in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            z = zipar(m)
            ruim = bytearray(z)
            meio = z.find(b'PK') // 2
            ruim[meio:meio + 40] = bytes(40)                     # dano no meio dos dados compactados
            r = validar_zip(bytes(ruim))
            self.assertEqual(r['estado'], 'bom', m)              # a estrutura fecha; os dados não dá para conferir
            self.assertLess(r['pontuacao'], 100, m)
            self.assertEqual(r['pontuacao'], 85, m)
            self.assertIn('não conferidos', r['nota'], m)
            self.assertIn('bzip2' if m == zipfile.ZIP_BZIP2 else 'lzma', r['nota'], m)

    def test_bzip2_e_lzma_inteiros_tambem_dizem_que_nao_conferiram(self):
        for m in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            r = validar_zip(zipar(m))
            self.assertEqual((r['estado'], r['pontuacao']), ('bom', 85))
            self.assertIn('3 entradas', r['nota'])

    def test_deflate_com_zeros_continua_parcial_e_inteiro_continua_bom_100(self):
        z = zipar(zipfile.ZIP_DEFLATED)
        i = z.find(b'PK')
        self.assertEqual(validar_zip(z[:i - 5000] + bytes(5000) + z[i:])['estado'], 'parcial')
        r = validar_zip(z)
        self.assertEqual((r['estado'], r['pontuacao']), ('bom', 100))
        self.assertNotIn('nota', r)

    def test_entrada_cifrada_nao_e_conferida(self):
        z = bytearray(zipar(zipfile.ZIP_DEFLATED))
        for assin, desl in ((b'PK', 6), (b'PK', 8)):       # bit 0 dos flags, no local e no central
            p = 0
            while (p := z.find(assin, p)) >= 0:
                z[p + desl] |= 1
                p += 4
        r = validar_zip(bytes(z))
        self.assertEqual((r['estado'], r['pontuacao']), ('bom', 85))
        self.assertIn('cifrada', r['nota'])

    def test_passar_do_teto_deixa_o_resto_sem_conferir(self):
        z = zipar(zipfile.ZIP_DEFLATED)
        with mock.patch.object(compactado, '_ZIP_CONFERIR_MAX', 7000):    # cabem a.bin e b.txt; c.bin passa do teto
            r = validar_zip(z)
        self.assertEqual((r['estado'], r['pontuacao']), ('bom', 85))
        self.assertIn('teto', r['nota'])
        self.assertIn('1 entradas', r['nota'])         # só a última entrada passa do teto


if __name__ == '__main__':
    unittest.main()
