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
from recuperacao.validadores._base import Janela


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


class Espiao:
    """Mídia virtual: dados reais em regiões, zeros no resto; conta bytes lidos e a maior leitura."""

    def __init__(self, tamanho, regioes):
        self.tamanho, self.setor, self.regioes = tamanho, 512, regioes
        self.lido = self.maior = 0

    def ler(self, off, n):
        n = max(0, min(n, self.tamanho - off))
        self.lido += n
        self.maior = max(self.maior, n)
        out = bytearray(n)
        for o, b in self.regioes.items():
            lo, hi = max(o, off), min(o + len(b), off + n)
            if lo < hi:
                out[lo - off:hi - off] = b[lo - o:hi - o]
        return bytes(out)


def rodar(tipo, esp):
    a = [x for x in carving.carregar().assinaturas if x['tipo'] == tipo][0]
    return a['_funcao'](Janela(esp), 0, esp.tamanho, a), esp


def pilha_alternada(fmt, n, a, b):
    return b''.join(struct.pack(fmt, a if k % 2 else b) for k in range(n))


class TestLeituraDeTabelas(unittest.TestCase):
    """Tabelas enormes e repetidas não podem virar gigabytes lidos nem blocos de memória."""

    def test_vmdk_com_diretorio_que_alterna_duas_tabelas_le_cada_uma_uma_vez(self):
        n_gt = 16384
        h = bytearray(512)
        h[:4] = b'KDMV'
        struct.pack_into('<I', h, 4, 1)
        struct.pack_into('<QQ', h, 12, n_gt * 128 * 512, 128)
        struct.pack_into('<I', h, 44, 512)
        struct.pack_into('<Q', h, 56, 1)
        h[73:77] = b'\n \r\n'
        gd = pilha_alternada('<I', n_gt, 1000, 5000)
        r, esp = rodar('VMDK', Espiao(64 << 20, {0: bytes(h), 512: gd}))
        self.assertIsNotNone(r)
        self.assertLess(esp.lido, 2 << 20, esp.lido)

    def test_qcow2_com_l1_que_alterna_dois_l2_le_cada_um_uma_vez(self):
        l1n = 16384
        h = bytearray(104)
        h[:4] = b'QFI\xfb'
        struct.pack_into('>I', h, 4, 2)
        struct.pack_into('>I', h, 20, 9)
        struct.pack_into('>Q', h, 24, 1 << 20)
        struct.pack_into('>IQQI', h, 36, l1n, 512, 1 << 24, 1)
        l1 = pilha_alternada('>Q', l1n, 1 << 20, 4 << 20)
        r, esp = rodar('QCOW2', Espiao(64 << 20, {0: bytes(h), 512: l1}))
        self.assertIsNotNone(r)
        self.assertLess(esp.lido, 2 << 20, esp.lido)

    def test_vdi_com_mapa_de_16_mb_le_em_fatias(self):
        n = 1 << 22
        h = bytearray(M.vdi()[:1024])
        struct.pack_into('<II', h, 340, 512, 512 + 4 * n)
        struct.pack_into('<QII', h, 368, n * 8192, 8192, 0)
        struct.pack_into('<II', h, 384, n, 0)
        mapa = bytes([255]) * (4 * n)
        r, esp = rodar('VDI', Espiao(512 + 4 * n + 4096, {0: bytes(h[:512]), 512: mapa}))
        self.assertEqual(r['estado'], 'bom')
        self.assertLessEqual(esp.maior, 1 << 20)

    def test_qcow2_com_refcount_e_l1_grandes_le_em_fatias(self):
        cl, rc_cl, l1n = 4096, 4096, 1 << 19
        h = bytearray(104)
        h[:4] = b'QFI\xfb'
        struct.pack_into('>I', h, 4, 2)
        struct.pack_into('>I', h, 20, 12)
        struct.pack_into('>Q', h, 24, 1 << 20)
        struct.pack_into('>IQQI', h, 36, l1n, 4096, 4096 + 8 * l1n, rc_cl)
        r, esp = rodar('QCOW2', Espiao(4096 + 8 * l1n + rc_cl * cl + cl, {0: bytes(h)}))
        self.assertEqual(r['estado'], 'bom')
        self.assertLessEqual(esp.maior, 1 << 20)

    def test_vhdx_com_bat_de_16_mb_le_em_fatias(self):
        a = bytearray(M.vhdx(1))
        reg = bytearray(a[196608:262144])
        struct.pack_into('<QII', reg, 32, 2 * M.MB, 16 * M.MB, 1)
        struct.pack_into('<QII', reg, 64, 18 * M.MB, M.MB, 1)
        struct.pack_into('<I', reg, 4, 0)
        struct.pack_into('<I', reg, 4, M._crc32c(bytes(reg)))
        meta = bytes(a[3 * M.MB:4 * M.MB])
        r, esp = rodar('VHDX', Espiao(19 * M.MB, {0: bytes(a[:196608]), 196608: bytes(reg), 18 * M.MB: meta}))
        self.assertEqual(r['estado'], 'bom')
        self.assertLessEqual(esp.maior, 1 << 20)


class TestParcialDaFamiliaDisco(unittest.TestCase):
    """O parcial vai só até o fim da última estrutura conferida, não até o resto da mídia."""

    def parcial(self, tipo, dados):
        r = so(tipo, dados)
        self.assertEqual(len(r), 1, r)
        self.assertEqual(r[0]['estado'], 'parcial')
        return r[0]['tamanho']

    def test_vhdx_cortado_nos_metadados(self):
        self.assertEqual(self.parcial('VHDX', M.vhdx(2)[:3 * M.MB + 7]), 262144)

    def test_vhdx_cortado_no_primeiro_bloco_de_dados(self):
        self.assertEqual(self.parcial('VHDX', M.vhdx(2)[:4 * M.MB + 2000]), 3 * M.MB + 65536)

    def test_vmdk_cortado_no_meio_de_um_grao(self):
        self.assertEqual(self.parcial('VMDK', M.vmdk()[:16384 + 3 * 4096 + 100]), 16384 + 3 * 4096)

    def test_qcow2_cortado_no_meio_de_um_cluster_de_dados(self):
        self.assertEqual(self.parcial('QCOW2', M.qcow2()[:5 * 4096 + 100]), 5 * 4096)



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
