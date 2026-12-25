# -*- coding: utf-8 -*-
"""RAW de câmera com cabeçalho TIFF no carving: cada marca pelo gancho marca_tiff (Make e Model do IFD0), o fim pelo
maior deslocamento + tamanho entre IFDs, tiras, blocos, SubIFD, EXIF e MakerNote."""
import hashlib
import struct
import unittest

import amostras as A
import amostras_raw as R
from test_carving import Memoria, varrer

from recuperacao import carving, validar


def sha(b):
    return hashlib.sha256(b).hexdigest()


def validar_tiff(dados, off=0):
    a = next(x for x in carving.carregar().assinaturas if x['validar'] == 'tiff' and x['tipo'] == 'TIFF')
    return validar.VALIDADORES['tiff'](validar.Janela(Memoria(dados)), off, len(dados) - off, a)


def varrido(arq, tipo, modo, antes):
    img = A.aleatorio(antes, 11) + arq + A.aleatorio(5000, 12)
    return [a for a in varrer(img, modo)[0] if a['tipo'] == tipo], img


# tipo -> (Make, Model) de exemplo; cada marca nova entra aqui no commit dela
MARCAS = {
    'NEF': [(b'NIKON CORPORATION', b'NIKON D90')],
    'ARW': [(b'SONY', b'ILCE-7M3')],
    'PEF': [(b'PENTAX Corporation', b'PENTAX K-5'), (b'RICOH IMAGING COMPANY, LTD.', b'PENTAX K-3 II')],
    'SRW': [(b'SAMSUNG', b'NX10')],
    'NRW': [(b'NIKON', b'COOLPIX P7800')],
    'SR2': [(b'SONY', b'DSC-R1')],
    'ERF': [(b'SEIKO EPSON CORP.', b'R-D1')],
    '3FR': [(b'Hasselblad', b'H3D-39')],
    'MOS': [(b'Leaf', b'Aptus 75')],
    'IIQ': [(b'Phase One A/S', b'P25+')],
    'MEF': [(b'Mamiya-OP Co.,Ltd.', b'ZD')],
    'DCR': [(b'EASTMAN KODAK COMPANY', b'Kodak DCS Pro 14N')],
    'KDC': [(b'EASTMAN KODAK COMPANY', b'KODAK DC120 ZOOM DIGITAL CAMERA')],
}


class PonteiroFora(unittest.TestCase):
    def test_tira_que_comeca_depois_da_midia_nao_estende_o_parcial(self):
        ifd = (struct.pack('<H', 3) + struct.pack('<HHII', 256, 3, 1, 100) + struct.pack('<HHII', 273, 4, 1, 0x40000000)
               + struct.pack('<HHII', 279, 4, 1, 0x100000) + bytes(4))
        t = b'II*\x00' + struct.pack('<I', 8) + ifd
        r = validar_tiff(t + A.aleatorio(300000, 4))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', len(t)))      # o fim do IFD, não a mídia inteira

    def test_tira_que_comeca_na_midia_e_passa_do_fim_vale_ate_o_fim_dela(self):
        ifd = (struct.pack('<H', 2) + struct.pack('<HHII', 273, 4, 1, 100) + struct.pack('<HHII', 279, 4, 1, 0x100000)
               + bytes(4))
        t = b'II*\x00' + struct.pack('<I', 8) + ifd
        dados = t + A.aleatorio(5000, 4)
        r = validar_tiff(dados)
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', len(dados)))


class MarcasRaw(unittest.TestCase):
    def todas(self):
        return [(t, mk, mo) for t, lista in MARCAS.items() for mk, mo in lista]

    def test_inteiro_e_bom_com_a_marca_o_tamanho_e_o_grupo_certos(self):
        for tipo, mk, mo in self.todas():
            for ordem in ('II', 'MM'):
                arq = R.raw_tiff(mk, mo, ordem=ordem)
                r = validar_tiff(bytes(100) + arq + bytes(3000), 100)
                self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao']), ('bom', len(arq), tipo, tipo.lower()),
                                 (tipo, mk, ordem))

    def test_o_fim_vem_dos_blocos_do_sensor_ou_do_makernote(self):
        for tipo, mk, mo in self.todas():
            for variante in (dict(tiles=True), dict(makernote=3000, ultimo='exif'), dict(cr2=True)):
                arq = R.raw_tiff(mk, mo, **variante)
                r = validar_tiff(arq + bytes(2000))
                self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)), (tipo, variante))
                self.assertEqual(r['tipo'], 'CR2' if variante.get('cr2') else tipo)

    def test_cortado_e_parcial(self):
        for tipo, mk, mo in self.todas():
            arq = R.raw_tiff(mk, mo)
            r = validar_tiff(arq[:len(arq) - 1500])
            self.assertEqual((r['estado'], r['tamanho'], r['tipo']), ('parcial', len(arq) - 1500, tipo), tipo)

    def test_marca_desconhecida_continua_tiff(self):
        r = validar_tiff(R.raw_tiff(b'Marca Qualquer', b'Modelo 1'))
        self.assertEqual((r['tipo'], r['extensao']), ('TIFF', 'tif'))

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = R.raw_tiff(b'PENTAX Corporation', b'PENTAX K-5')
        for i in range(8):
            self.assertIsNone(validar_tiff(arq[:8] + A.aleatorio(9000, i)), i)
        self.assertIsNone(validar_tiff(arq[:8] + bytes(9000)))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for tipo, mk, mo in self.todas():
            arq = R.raw_tiff(mk, mo)
            for modo, antes in (('rapida', 4096), ('profunda', 4099)):
                achados, img = varrido(arq, tipo, modo, antes)
                self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                                 [('bom', len(arq), antes, 'foto', tipo.lower())], (tipo, modo))
                a = achados[0]
                self.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))


class Dng(unittest.TestCase):
    """DNG pela tag DNGVersion (50706) do IFD0: vale mesmo com Make de uma marca que tem tipo próprio."""

    def test_inteiro_e_bom_com_o_tamanho_exato_em_ii_e_mm(self):
        for ordem in ('II', 'MM'):
            for mk, mo in ((b'Leica Camera AG', b'M10'), (b'PENTAX Corporation', b'PENTAX K-5'), (b'NIKON', b'COOLPIX A')):
                arq = R.raw_tiff(mk, mo, ordem=ordem, dng=True)
                r = validar_tiff(bytes(100) + arq + bytes(3000), 100)
                self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao']), ('bom', len(arq), 'DNG', 'dng'),
                                 (ordem, mk))

    def test_sem_a_tag_o_mesmo_arquivo_nao_e_dng(self):
        self.assertNotEqual(validar_tiff(R.raw_tiff(b'Leica Camera AG', b'M10'))['tipo'], 'DNG')

    def test_o_fim_vem_dos_blocos_e_do_makernote(self):
        for variante in (dict(tiles=True), dict(makernote=3000, ultimo='exif')):
            arq = R.raw_tiff(b'Leica Camera AG', b'M10', dng=True, **variante)
            r = validar_tiff(arq + bytes(2000))
            self.assertEqual((r['estado'], r['tamanho'], r['tipo']), ('bom', len(arq), 'DNG'), variante)

    def test_cortado_e_parcial(self):
        for ordem in ('II', 'MM'):
            arq = R.raw_tiff(b'Leica Camera AG', b'M10', ordem=ordem, dng=True)
            r = validar_tiff(arq[:len(arq) - 1500])
            self.assertEqual((r['estado'], r['tamanho'], r['tipo']), ('parcial', len(arq) - 1500, 'DNG'), ordem)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq = R.raw_tiff(b'Leica Camera AG', b'M10', dng=True)
        for modo, antes in (('rapida', 4096), ('profunda', 4099)):
            achados, img = varrido(arq, 'DNG', modo, antes)
            self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                             [('bom', len(arq), antes, 'foto', 'dng')], modo)
            a = achados[0]
            self.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))


if __name__ == '__main__':
    unittest.main()
