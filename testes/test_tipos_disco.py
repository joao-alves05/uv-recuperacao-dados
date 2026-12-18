# -*- coding: utf-8 -*-
"""Tipos de imagem de disco acrescentados ao carving: ISO9660, VHD, VHDX, VDI, VMDK, QCOW2 e WIM.

Para cada tipo: inteiro sai bom com o tamanho exato; cortado sai parcial; cabeçalho com lixo ou com zeros não vira
achado; varrer uma imagem com o arquivo no meio de lixo acha no offset e com o SHA-256 certos, nos dois modos."""
import hashlib
import struct
import unittest

import amostras_disco as M
import auxiliar  # noqa: F401  (põe a raiz no caminho)

from recuperacao import carving


class Memoria:
    def __init__(self, dados, setor=512):
        self.dados, self.tamanho, self.setor = dados, len(dados), setor

    def ler(self, off, n):
        if off < 0 or n < 0:
            raise ValueError
        return self.dados[off:off + n]


def varrer(dados, modo='rapida', bloco=4096):
    v = carving.Varredor(Memoria(dados), carving.carregar(), modo, bloco)
    achados = []
    for _, novos, _r in v.blocos(0):
        achados += novos
    return achados


def lixo(n, semente=99):
    return M.aleatorio(n, semente)


def so(tipo, dados, modo='profunda'):
    return [x for x in varrer(dados, modo) if x['tipo'] == tipo]


class Tipo:
    """Os cinco testes de todo tipo. `tipo`/`ext` da subclasse; `amostras()` devolve arquivos inteiros."""
    tipo = ext = None
    grupo = 'outro'
    cabecalho_lixo = 16
    modos = ('rapida', 'profunda')

    def amostras(self):
        raise NotImplementedError

    def corte(self, a):
        return len(a) // 2 + 7

    def test_inteiro_sai_bom_com_o_tamanho_exato(self):
        for a in self.amostras():
            for modo in self.modos:
                r = so(self.tipo, a, modo)
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual((r[0]['extensao'], r[0]['grupo']), (self.ext, self.grupo))
                self.assertEqual((r[0]['estado'], r[0]['tamanho'], r[0]['offset']), ('bom', len(a), 0))

    def test_cortado_sai_parcial(self):
        for a in self.amostras():
            c = self.corte(a)
            for modo in self.modos:
                r = so(self.tipo, a[:c], modo)
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual(r[0]['estado'], 'parcial')
                self.assertLessEqual(r[0]['tamanho'], c)

    def test_cabecalho_com_lixo_ou_zeros_nao_vira_achado(self):
        for a in self.amostras():
            n = self.cabecalho_lixo
            for resto in (lixo(4000), bytes(4000)):
                for modo in self.modos:
                    self.assertEqual(so(self.tipo, a[:n] + resto, modo), [], (self.tipo, modo))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for a in self.amostras():
            for modo in self.modos:
                antes = 512 * 5
                img = lixo(antes, 3) + a + lixo(3000, 4)
                r = so(self.tipo, img, modo)
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual((r[0]['offset'], r[0]['estado'], r[0]['tamanho']), (antes, 'bom', len(a)))
                seu = img[r[0]['offset']:r[0]['offset'] + r[0]['tamanho']]
                self.assertEqual(hashlib.sha256(seu).hexdigest(), hashlib.sha256(a).hexdigest())


class TestIso(Tipo, unittest.TestCase):
    tipo, ext = 'ISO', 'iso'
    cabecalho_lixo = 32768 + 7

    def amostras(self):
        return [M.iso(), M.iso(40, 3)]

    def test_sem_terminador_de_descritores_nao_passa(self):
        a = bytearray(M.iso())
        a[34816:34816 + 6] = lixo(6, 5)
        self.assertEqual(so('ISO', bytes(a) + lixo(3000)), [])

    def test_campos_duplos_que_nao_batem_nao_passam(self):
        a = bytearray(M.iso())
        a[32768 + 84] ^= 1
        self.assertEqual(so('ISO', bytes(a) + lixo(3000)), [])


class TestVhd(Tipo, unittest.TestCase):
    tipo, ext = 'VHD', 'vhd'
    cabecalho_lixo = 512

    def amostras(self):
        return [M.vhd(), M.vhd(2, 4096, 4, 7)]

    def test_checksum_do_rodape_errado_nao_passa(self):
        a = bytearray(M.vhd())
        a[100] ^= 1
        self.assertEqual(so('VHD', bytes(a) + lixo(3000)), [])

    def test_sem_o_rodape_final_sai_parcial(self):
        a = M.vhd()
        r = so('VHD', a[:-512] + lixo(3000))
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', len(a) - 512))


class TestVhdx(Tipo, unittest.TestCase):
    tipo, ext = 'VHDX', 'vhdx'
    cabecalho_lixo = 16

    def amostras(self):
        return [M.vhdx(2), M.vhdx(1)]

    def corte(self, a):
        return 3 * 1048576 + 7                 # corta dentro da região de metadados

    def test_crc_do_cabecalho_errado_nao_passa(self):
        a = bytearray(M.vhdx())
        a[65536 + 100] ^= 1
        a[131072 + 100] ^= 1
        self.assertEqual(so('VHDX', bytes(a) + lixo(3000)), [])

    def test_disco_diferencial_perde_pontos(self):
        r = so('VHDX', M.vhdx(1, pai=True))
        self.assertEqual((r[0]['estado'], r[0]['pontuacao']), ('bom', 80))


class TestVdi(Tipo, unittest.TestCase):
    tipo, ext = 'VDI', 'vdi'
    cabecalho_lixo = 128

    def amostras(self):
        return [M.vdi(), M.vdi(4096, (1, 0, 2, 3, 0xFFFFFFFF), 4)]

    def test_mapa_com_indice_fora_dos_alocados_nao_passa(self):
        self.assertEqual(so('VDI', M.vdi(mapa=(0, 9, 1, 0xFFFFFFFE)) + lixo(3000)), [])

    def test_mapa_que_nao_soma_os_alocados_nao_passa(self):
        a = bytearray(M.vdi())
        struct.pack_into('<I', a, 388, 3)
        self.assertEqual(so('VDI', bytes(a) + lixo(3000)), [])


class TestVmdk(Tipo, unittest.TestCase):
    tipo, ext = 'VMDK', 'vmdk'
    cabecalho_lixo = 40

    def amostras(self):
        return [M.vmdk(), M.vmdk(3, 8)]

    def test_compressao_nao_vira_achado(self):
        a = bytearray(M.vmdk())
        a[77] = 1
        self.assertEqual(so('VMDK', bytes(a) + lixo(3000)), [])

    def test_terminadores_de_linha_do_cabecalho_errados_nao_passam(self):
        a = bytearray(M.vmdk())
        a[75] = 0x20
        self.assertEqual(so('VMDK', bytes(a) + lixo(3000)), [])


class TestQcow2(Tipo, unittest.TestCase):
    tipo, ext = 'QCOW2', 'qcow2'
    cabecalho_lixo = 40

    def amostras(self):
        return [M.qcow2(), M.qcow2(2, 9)]

    def test_cluster_bits_fora_da_faixa_nao_passa(self):
        a = bytearray(M.qcow2())
        a[23] = 30
        self.assertEqual(so('QCOW2', bytes(a) + lixo(3000)), [])


class TestWim(Tipo, unittest.TestCase):
    tipo, ext = 'WIM', 'wim'
    cabecalho_lixo = 40

    def amostras(self):
        return [M.wim(), M.wim(4)]

    def test_xml_que_nao_e_utf16_wim_nao_passa(self):
        a = bytearray(M.wim())
        i = a.index(b'\xff\xfe<\0W')
        a[i:i + 8] = lixo(8, 8)
        self.assertEqual(so('WIM', bytes(a) + lixo(3000)), [])


if __name__ == '__main__':
    unittest.main()
