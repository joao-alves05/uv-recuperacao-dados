# -*- coding: utf-8 -*-
"""Tipos de documento acrescentados ao carving: DWG, CDR, AI, EPS/PS, INDD, subtipos de OLE2 (MSG, MSI, VSD, PUB, RVT),
DXF, DJVU e SKP.

Para cada tipo: inteiro sai bom com o tamanho exato; cortado sai parcial; cabeçalho com lixo ou com zeros não vira
achado; varrer uma imagem com o arquivo no meio de lixo acha no offset e com o SHA-256 certos, nos dois modos."""
import hashlib
import unittest

import amostras_documento as M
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
    """Os cinco testes de todo tipo. `amostras()` devolve arquivos inteiros."""
    tipo = ext = None
    grupo = 'documento'
    cabecalho_lixo = 16
    estado = 'bom'

    def amostras(self):
        raise NotImplementedError

    def corte(self, a):
        return len(a) // 2 + 7

    def test_inteiro_sai_bom_com_o_tamanho_exato(self):
        for a in self.amostras():
            for modo in ('rapida', 'profunda'):
                r = so(self.tipo, a, modo)
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual((r[0]['extensao'], r[0]['grupo']), (self.ext, self.grupo))
                self.assertEqual((r[0]['estado'], r[0]['offset']), (self.estado, 0))
                if self.estado == 'bom':
                    self.assertEqual(r[0]['tamanho'], len(a))

    def test_cortado_sai_parcial(self):
        for a in self.amostras():
            c = self.corte(a)
            for modo in ('rapida', 'profunda'):
                r = so(self.tipo, a[:c], modo)
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual(r[0]['estado'], 'parcial')
                self.assertLessEqual(r[0]['tamanho'], c)

    def test_cabecalho_com_lixo_ou_zeros_nao_vira_achado(self):
        for a in self.amostras():
            n = self.cabecalho_lixo
            for resto in (lixo(4000), bytes(4000)):
                for modo in ('rapida', 'profunda'):
                    self.assertEqual(so(self.tipo, a[:n] + resto, modo), [], (self.tipo, modo))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for a in self.amostras():
            for modo in ('rapida', 'profunda'):
                antes = 512 * 5
                img = lixo(antes, 3) + a + lixo(3000, 4) if self.estado == 'bom' else lixo(antes, 3) + a
                r = so(self.tipo, img, modo)
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual((r[0]['offset'], r[0]['estado']), (antes, self.estado))
                if self.estado == 'bom':
                    self.assertEqual(r[0]['tamanho'], len(a))
                    seu = img[antes:antes + r[0]['tamanho']]
                    self.assertEqual(hashlib.sha256(seu).hexdigest(), hashlib.sha256(a).hexdigest())


class TestDwg(Tipo, unittest.TestCase):
    tipo, ext = 'DWG', 'dwg'

    def amostras(self):
        return [M.dwg(b'AC1015'), M.dwg(b'AC1014', 4), M.dwg(b'AC1018'), M.dwg(b'AC1032', 6)]

    def test_localizador_sem_o_sentinela_da_secao_nao_passa(self):
        a = bytearray(M.dwg(b'AC1015'))
        a[0x100] ^= 0xFF
        self.assertEqual(so('DWG', bytes(a) + lixo(3000)), [])


class TestCdr(Tipo, unittest.TestCase):
    tipo, ext = 'CDR', 'cdr'

    def amostras(self):
        return [M.cdr(b'CDR6'), M.cdr(b'CDRB', 3)]

    def test_x5_em_diante_e_zip_com_riffdata(self):
        a = M.cdr_zip()
        r = so('CDR', a + lixo(3000))
        self.assertEqual((r[0]['estado'], r[0]['tamanho'], r[0]['extensao']), ('bom', len(a), 'cdr'))

    def test_pedaco_que_estoura_o_riff_sai_parcial(self):
        a = bytearray(M.cdr())
        a[338:342] = (10 ** 6).to_bytes(4, 'little')      # tamanho do 3o pedaço (o 2o LIST)
        r = so('CDR', bytes(a) + lixo(3000))
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', 334))

    def test_riff_de_outra_forma_nao_vira_cdr(self):
        import amostras as A
        self.assertEqual(so('CDR', A.avi() + A.wav()), [])


class TestAi(Tipo, unittest.TestCase):
    tipo, ext = 'AI', 'ai'

    def amostras(self):
        return [M.ai(), M.ai().replace(b'26.0', b'27.1')]

    def test_pdf_de_outro_programa_continua_pdf(self):
        r = varrer(M.pdf_comum() + lixo(3000))
        self.assertEqual([x['tipo'] for x in r], ['PDF'])


class TestEps(Tipo, unittest.TestCase):
    tipo, ext = 'EPS', 'eps'

    def amostras(self):
        return [M.eps(), M.eps(aninhado=True)]

    def test_o_eof_de_um_documento_aninhado_nao_fecha_o_arquivo(self):
        a = M.eps(aninhado=True)
        r = so('EPS', a + lixo(3000))
        self.assertEqual(r[0]['tamanho'], len(a))

    def test_postscript_sem_epsf_sai_ps(self):
        a = M.eps(epsf=False)
        r = so('PS', a + lixo(3000))
        self.assertEqual((r[0]['extensao'], r[0]['tamanho']), ('ps', len(a)))


class TestIndd(Tipo, unittest.TestCase):
    tipo, ext = 'INDD', 'indd'

    def amostras(self):
        return [M.indd(), M.indd(4, little=False), M.indd(8, semente=3)]

    def test_segunda_pagina_mestra_sem_o_guid_nao_passa(self):
        a = bytearray(M.indd())
        a[4096] ^= 0xFF
        self.assertEqual(so('INDD', bytes(a) + lixo(3000)), [])


class Ole2(Tipo):
    """OLE2 com subtipo: cortado depois do diretório, para o subtipo ainda se reconhecer."""
    def corte(self, a):
        return len(a) - 100

    def test_ole2_comum_continua_doc(self):
        import amostras as A
        r = [x for x in varrer(A.ole2() + lixo(3000)) if x['tipo'] != self.tipo]
        self.assertEqual([x['tipo'] for x in r], ['DOC'])


class TestMsg(Ole2, unittest.TestCase):
    tipo, ext = 'MSG', 'msg'

    def amostras(self):
        return [M.msg()]


class TestMsi(Ole2, unittest.TestCase):
    tipo, ext, grupo = 'MSI', 'msi', 'outro'

    def amostras(self):
        return [M.msi()]


class TestVsd(Ole2, unittest.TestCase):
    tipo, ext = 'VSD', 'vsd'

    def amostras(self):
        return [M.vsd()]


class TestPub(Ole2, unittest.TestCase):
    tipo, ext = 'PUB', 'pub'

    def amostras(self):
        return [M.pub()]


class TestRvt(Ole2, unittest.TestCase):
    tipo, ext = 'RVT', 'rvt'

    def amostras(self):
        return [M.rvt()]


class TestDxf(Tipo, unittest.TestCase):
    tipo, ext = 'DXF', 'dxf'

    def amostras(self):
        return [M.dxf(), M.dxf(b'\r\n'), M.dxf(b'\n', b'BLOCKS')]

    def test_texto_qualquer_com_section_nao_passa(self):
        a = b'  0\nSECTION\n  2\nHEADER\nisto e um texto comum sem pares\ncodigo\n' * 3 + b'  0\nEOF\n'
        self.assertEqual(so('DXF', a), [])


class TestDjvu(Tipo, unittest.TestCase):
    tipo, ext = 'DJVU', 'djvu'

    def amostras(self):
        return [M.djvu(), M.djvu(b'DJVM', 4)]

    def test_pedaco_que_estoura_o_form_sai_parcial(self):
        a = bytearray(M.djvu())
        a[20:24] = (10 ** 6).to_bytes(4, 'big')
        r = so('DJVU', bytes(a) + lixo(3000))
        self.assertEqual(r[0]['estado'], 'parcial')


class TestSkp(Tipo, unittest.TestCase):
    """SketchUp não declara o tamanho: o achado é sempre parcial, até os zeros."""
    tipo, ext = 'SKP', 'skp'
    estado = 'parcial'
    cabecalho_lixo = 20            # depois dos 38 bytes de cabeçalho não há mais nada que se confira

    def amostras(self):
        return [M.skp(), M.skp(5)]

    def test_inteiro_sai_parcial_ate_os_zeros(self):
        a = M.skp()
        r = so('SKP', a)
        self.assertEqual(r[0]['tamanho'], len(a) - 4096)


if __name__ == '__main__':
    unittest.main()
