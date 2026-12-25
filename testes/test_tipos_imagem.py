# -*- coding: utf-8 -*-
"""Tipos de imagem acrescentados ao carving: WebP, ICO/CUR, DICOM, PSD/PSB, ICNS e SVG.

Para cada tipo: inteiro sai bom com o tamanho exato; cortado sai parcial; cabeçalho com lixo ou com zeros não vira
achado; varrer uma imagem com o arquivo no meio de lixo acha no offset e com o SHA-256 certos, nos dois modos."""
import hashlib
import struct
import unittest

import amostras_imagem as M
import auxiliar  # noqa: F401  (põe a raiz no caminho)

from recuperacao import carving


class Memoria:
    def __init__(self, dados, setor=512):
        self.dados, self.tamanho, self.setor = dados, len(dados), setor

    def ler(self, off, n):
        if off < 0 or n < 0:
            raise ValueError
        return self.dados[off:off + n]


def _validar(nome, tipo, dados):
    from recuperacao import validar
    a = next(x for x in carving.carregar().assinaturas if x['validar'] == nome and x['tipo'] == tipo)
    return validar.VALIDADORES[nome](validar.Janela(Memoria(dados)), 0, len(dados), a)


def varrer(dados, modo='rapida', bloco=4096):
    v = carving.Varredor(Memoria(dados), carving.carregar(), modo, bloco)
    achados = []
    for _, novos, _r in v.blocos(0):
        achados += novos
    return achados


def lixo(n, semente=99):
    return M.aleatorio(n, semente)


class Tipo:
    """Os cinco testes de todo tipo. A subclasse diz o tipo, a extensão, o grupo e como montar a amostra."""
    tipo = ext = None
    grupo = 'foto'
    corte = None            # onde cortar a amostra (padrão: metade)
    parcial_exato = False   # o tamanho do parcial é exatamente o do corte?
    cabecalho_lixo = 16     # quantos bytes do início da amostra ficam antes do lixo/zeros

    def amostras(self):
        raise NotImplementedError

    def _um(self, dados, modo='profunda'):
        return varrer(dados, modo)

    def test_inteiro_sai_bom_com_o_tamanho_exato(self):
        for a in self.amostras():
            for modo in ('rapida', 'profunda'):
                r = self._um(a, modo)
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual((r[0]['tipo'], r[0]['extensao'], r[0]['grupo']), (self.tipo, self.ext, self.grupo))
                self.assertEqual((r[0]['estado'], r[0]['tamanho'], r[0]['offset']), ('bom', len(a), 0))

    def test_cortado_sai_parcial(self):
        for a in self.amostras():
            corte = self.corte or len(a) // 2
            r = self._um(a[:corte])
            self.assertEqual(len(r), 1, (self.tipo, r))
            self.assertEqual((r[0]['tipo'], r[0]['estado']), (self.tipo, 'parcial'))
            self.assertLessEqual(r[0]['tamanho'], corte)
            if self.parcial_exato:
                self.assertEqual(r[0]['tamanho'], corte)

    def test_cabecalho_com_lixo_ou_zeros_nao_vira_achado(self):
        for a in self.amostras():
            n = self.cabecalho_lixo
            for resto in (lixo(4000), bytes(4000)):
                for modo in ('rapida', 'profunda'):
                    r = [x for x in varrer(a[:n] + resto, modo) if x['tipo'] == self.tipo]
                    self.assertEqual(r, [], (self.tipo, modo))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for a in self.amostras():
            for modo in ('rapida', 'profunda'):
                antes = 512 * 5
                img = lixo(antes, 3) + a + lixo(3000, 4)
                r = [x for x in varrer(img, modo) if x['tipo'] == self.tipo]
                self.assertEqual(len(r), 1, (self.tipo, modo, r))
                self.assertEqual(r[0]['offset'], antes)
                self.assertEqual(r[0]['estado'], 'bom')
                seu = img[r[0]['offset']:r[0]['offset'] + r[0]['tamanho']]
                self.assertEqual(hashlib.sha256(seu).hexdigest(), hashlib.sha256(a).hexdigest())


class TestWebp(Tipo, unittest.TestCase):
    tipo, ext = 'WEBP', 'webp'
    parcial_exato = True
    cabecalho_lixo = 20

    def amostras(self):
        return [M.webp_lossy(), M.webp_lossless(), M.webp_estendido()]

    def test_nao_rouba_nem_perde_para_avi_e_wav(self):
        import amostras as A
        for a, tipo in ((A.avi(), 'AVI'), (A.wav(), 'WAV')):
            r = varrer(lixo(1024, 5) + a + lixo(2000, 6), 'profunda')
            self.assertEqual([x['tipo'] for x in r], [tipo])
        img = lixo(1024, 5) + M.webp_lossy() + lixo(1024, 6) + A.avi() + lixo(1024, 7) + A.wav() + lixo(1024, 8)
        self.assertEqual([x['tipo'] for x in varrer(img, 'profunda')], ['WEBP', 'AVI', 'WAV'])

    def test_quadro_invalido_nao_passa(self):
        a = bytearray(M.webp_lossy())
        a[23:26] = b'\x00\x00\x00'            # sem o código de início 9D 01 2A
        self.assertEqual([x for x in varrer(bytes(a)) if x['tipo'] == 'WEBP'], [])

    def test_pedaco_que_estoura_o_riff_sai_parcial(self):
        a = bytearray(M.webp_estendido())
        a[-59:-55] = (10 ** 6).to_bytes(4, 'little')      # tamanho do EXIF final maior que o RIFF
        r = [x for x in varrer(bytes(a) + lixo(3000)) if x['tipo'] == 'WEBP']
        self.assertEqual(r[0]['estado'], 'parcial')


class TestIco(Tipo, unittest.TestCase):
    tipo, ext = 'ICO', 'ico'
    cabecalho_lixo = 6
    corte = 700

    def amostras(self):
        return [M.ico(), M.ico(lados=(16,), png_no_ultimo=False), M.ico(lados=(16, 24, 32, 48))]

    def test_cortado_na_ultima_imagem_sai_parcial_no_limite(self):
        a = M.ico()
        r = [x for x in varrer(a[:-10]) if x['tipo'] == 'ICO']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', len(a) - 10))

    def test_estrutura_incoerente_nao_passa(self):
        a = bytearray(M.ico())
        for pos, valor in ((4, 0), (4, 65), (9, 7), (6 + 12, 99)):         # contagem, reservado, primeira imagem
            b = bytearray(a)
            b[pos] = valor
            self.assertEqual([x for x in varrer(bytes(b) + lixo(3000)) if x['tipo'] == 'ICO'], [], pos)
        b = bytearray(a)
        b[6 + 16 + 12] = 0xFF                        # a segunda imagem aponta para fora do arquivo
        self.assertEqual([x for x in varrer(bytes(b) + lixo(3000)) if x['tipo'] == 'ICO'], [])

    def test_conteudo_que_nao_e_imagem_nao_passa(self):
        a = bytearray(M.ico(lados=(16,), png_no_ultimo=False))
        a[22:26] = bytes(4)                 # sem BITMAPINFOHEADER
        self.assertEqual([x for x in varrer(bytes(a) + lixo(3000)) if x['tipo'] == 'ICO'], [])


class TestCur(Tipo, unittest.TestCase):
    tipo, ext = 'CUR', 'cur'
    cabecalho_lixo = 6
    corte = 700

    def amostras(self):
        return [M.ico(cursor=True), M.ico(cursor=True, lados=(32,), png_no_ultimo=False)]

    def test_icone_nao_vira_cursor_nem_o_contrario(self):
        self.assertEqual([x['tipo'] for x in varrer(M.ico() + bytes(2000))], ['ICO'])
        self.assertEqual([x['tipo'] for x in varrer(M.ico(cursor=True) + bytes(2000))], ['CUR'])


class TestDicom(Tipo, unittest.TestCase):
    tipo, ext = 'DICOM', 'dcm'
    cabecalho_lixo = 140
    corte = 900

    def amostras(self):
        return [M.dicom(), M.dicom('1.2.840.10008.1.2'), M.dicom('1.2.840.10008.1.2.4.50', encapsulado=True),
                M.dicom(sequencia=True), M.dicom('1.2.840.10008.1.2', sequencia=True, pixels=700)]

    def test_acha_a_largura_e_a_altura(self):
        r = varrer(M.dicom(linhas=40, colunas=50) + bytes(500))
        self.assertEqual((r[0]['largura'], r[0]['altura']), (50, 40))

    def test_conjunto_comprimido_nao_e_reconhecido(self):
        self.assertEqual(varrer(M.dicom('1.2.840.10008.1.2.1.99') + bytes(500)), [])

    def test_so_o_grupo_0002_nao_e_achado(self):
        a = M.dicom()
        corte = a.index(bytes.fromhex('0800')) - 0
        r = [x for x in varrer(a[:corte] + bytes(3000)) if x['tipo'] == 'DICOM']
        self.assertEqual(r, [])

    def test_etiqueta_fora_de_ordem_sai_parcial(self):
        a = bytearray(M.dicom())
        i = a.index(bytes.fromhex('08006000'))               # (0008,0060) vira (0008,0010), antes da anterior
        a[i + 2] = 0x01
        r = [x for x in varrer(bytes(a) + lixo(3000)) if x['tipo'] == 'DICOM']
        self.assertEqual(r[0]['estado'], 'parcial')


class TestPsd(Tipo, unittest.TestCase):
    tipo, ext = 'PSD', 'psd'
    cabecalho_lixo = 26
    corte = 1500

    def amostras(self):
        return [M.psd(), M.psd(rle=True), M.psd(canais=4, prof=16, largura=20, altura=10), M.psd(canais=1, modo=1)]

    def test_raw_e_rle_acham_o_fim_pelas_contas(self):
        for rle in (False, True):
            a = M.psd(rle=rle)
            r = varrer(a + lixo(3000))
            self.assertEqual((r[0]['tipo'], r[0]['estado'], r[0]['tamanho']), ('PSD', 'bom', len(a)))
            self.assertEqual((r[0]['largura'], r[0]['altura']), (40, 30))

    def test_cabecalho_sem_recursos_nao_passa(self):
        a = bytearray(M.psd())
        a[30:34] = bytes(4)                               # seção de recursos vazia
        self.assertEqual([x for x in varrer(bytes(a) + bytes(5000)) if x['tipo'] == 'PSD'], [])

    def test_tabela_rle_absurda_nao_passa(self):
        a = bytearray(M.psd(rle=True))
        inicio = 26 + 4 + 4 + 28 + 4 + 300                 # cabeçalho, cores, recursos, camadas: aí começa a imagem
        self.assertEqual(bytes(a[inicio:inicio + 2]), bytes.fromhex('0001'))
        a[inicio + 2:inicio + 4] = bytes.fromhex('ffff')    # a primeira linha diria ter 65535 bytes
        self.assertEqual([x for x in varrer(bytes(a) + lixo(3000)) if x['tipo'] == 'PSD'], [])



def _psd_com_camadas_absurdas():
    a = bytearray(M.psd())
    ate_recursos = 26 + 4 + 4 + 28                          # cabeçalho, cores, comprimento e bloco dos recursos
    a[ate_recursos:ate_recursos + 4] = (0xFFFFFF00).to_bytes(4, 'big')
    return bytes(a), ate_recursos


class TestPsdPonteiroFora(unittest.TestCase):
    def test_comprimento_das_camadas_fora_da_midia_vale_so_ate_o_fim_dos_recursos(self):
        a, ate = _psd_com_camadas_absurdas()
        r = _validar('psd', 'PSD', a + lixo(200000))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', ate))

    def test_recursos_fora_da_midia_valem_so_ate_o_8bim(self):
        a = bytearray(M.psd())
        a[30:34] = (0xFFFFFF00).to_bytes(4, 'big')
        r = _validar('psd', 'PSD', bytes(a) + lixo(200000))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', 26 + 4 + 4 + 4))


class TestIcoPonteiroFora(unittest.TestCase):
    def test_imagem_que_comeca_depois_da_midia_nao_estende_o_parcial(self):
        a = bytearray(M.ico())
        fim0 = struct.unpack_from('<II', a, 6 + 8)[0] + struct.unpack_from('<I', a, 6 + 12)[0]
        struct.pack_into('<I', a, 22 + 12, 1 << 20)         # a segunda imagem começa 1 MiB adiante, fora da mídia
        r = _validar('ico', 'ICO', bytes(a)[:fim0] + lixo(5000))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fim0))


class TestPsb(Tipo, unittest.TestCase):
    tipo, ext = 'PSB', 'psb'
    cabecalho_lixo = 26
    corte = 1500

    def amostras(self):
        return [M.psd(grande=True), M.psd(grande=True, rle=True)]

    def test_versao_decide_entre_psd_e_psb(self):
        self.assertEqual([x['tipo'] for x in varrer(M.psd(grande=True) + bytes(500))], ['PSB'])
        self.assertEqual([x['tipo'] for x in varrer(M.psd() + bytes(500))], ['PSD'])


class TestIcns(Tipo, unittest.TestCase):
    tipo, ext = 'ICNS', 'icns'
    cabecalho_lixo = 8                  # 'icns' e o tamanho: o primeiro elemento já seria lixo

    def amostras(self):
        return [M.icns(), M.icns(((b'ICN#', 256),)), M.icns(((b'ic07', 2000), (b'ic08', 10), (b'TOC ', 24)))]

    def test_elemento_que_estoura_o_total_sai_parcial(self):
        a = bytearray(M.icns())
        a[12:16] = (10 ** 6).to_bytes(4, 'big')           # o primeiro elemento diz ter 1 MB
        self.assertEqual([x for x in varrer(bytes(a) + lixo(3000)) if x['tipo'] == 'ICNS'], [])
        b = bytearray(M.icns())
        i = 8 + 8 + 1200
        b[i + 4:i + 8] = (10 ** 6).to_bytes(4, 'big')     # o segundo estoura: o primeiro vale
        r = [x for x in varrer(bytes(b) + lixo(3000)) if x['tipo'] == 'ICNS']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', i))

    def test_tipo_de_elemento_invalido_nao_passa(self):
        a = bytearray(M.icns())
        a[8:12] = bytes.fromhex('00010203')
        self.assertEqual([x for x in varrer(bytes(a) + lixo(3000)) if x['tipo'] == 'ICNS'], [])


class TestSvg(Tipo, unittest.TestCase):
    tipo, ext = 'SVG', 'svg'
    cabecalho_lixo = 5

    def amostras(self):
        return [M.svg().rstrip(), M.svg(aninhado=True).rstrip(), M.svg(quebras=True).rstrip(), M.svg(formas=3).rstrip()]

    def test_o_fim_e_o_svg_que_fecha_o_primeiro(self):
        a = M.svg(aninhado=True).rstrip()
        r = varrer(a + bytes([10]) + b'<svg xmlns="http://www.w3.org/2000/svg"></svg>' + lixo(2000))
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('bom', len(a)))

    def test_sem_xmlns_nao_vira_achado(self):
        a = M.svg().replace(b'xmlns="http://www.w3.org/2000/svg"', b'class="icone"')
        self.assertEqual([x for x in varrer(a + lixo(2000)) if x['tipo'] == 'SVG'], [])

    def test_byte_zero_antes_do_fim_corta_o_achado(self):
        a = M.svg().rstrip()
        r = varrer(a[:700] + bytes(2000))
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', 700))


if __name__ == '__main__':
    unittest.main()
