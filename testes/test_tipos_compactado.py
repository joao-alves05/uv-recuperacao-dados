# -*- coding: utf-8 -*-
"""Tipos da família compactado no carving: TAR (e, nos commits seguintes, BZ2, XZ, CAB e subtipos de ZIP)."""
import hashlib
import tarfile
import unittest
import unittest.mock

import amostras as A
import amostras_compactado as C
from test_carving import Memoria, varrer

from recuperacao import carving, validar


def sha(b):
    return hashlib.sha256(b).hexdigest()


def validar_com(nome, tipo, dados, off=0):
    cat = carving.carregar()
    a = next(x for x in cat.assinaturas if x['tipo'] == tipo and x['validar'] == nome)
    return validar.VALIDADORES[nome](validar.Janela(Memoria(dados)), off, len(dados) - off, a)


def varrido(arq, tipo, modo, antes):
    """Enterra `arq` no meio de lixo e varre: devolve os achados do `tipo` e a imagem."""
    img = A.aleatorio(antes, 11) + arq + A.aleatorio(5000, 12)
    return [a for a in varrer(img, modo)[0] if a['tipo'] == tipo], img


def confere_varredura(teste, arq, tipo, ext, grupo='compactado', estado='bom'):
    for modo, antes in (('rapida', 4096), ('profunda', 4099)):
        achados, img = varrido(arq, tipo, modo, antes)
        teste.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                          [(estado, len(arq), antes, grupo, ext)], modo)
        a = achados[0]
        teste.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))


class Tar(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo_em_ustar_e_gnu(self):
        for formato in (tarfile.USTAR_FORMAT, tarfile.GNU_FORMAT, tarfile.PAX_FORMAT):
            arq, _ = C.tar(formato)
            for depois in (bytes(9000), A.aleatorio(9000, 2)):
                r = validar_com('tar', 'TAR', bytes(100) + arq + depois, 100)
                self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao'], r['grupo']),
                                 ('bom', len(arq), 'TAR', 'tar', 'compactado'), formato)

    def test_cortado_e_parcial_ate_a_ultima_entrada_inteira(self):
        arq, fim = C.tar()
        # entradas: 512+512, 512+1024, 512+5120, 512, 512+1536 -> o 3o termina em 512*2 + 1536 + 5632
        terceira = 1024 + 1536 + 5632
        for corte in (terceira + 100, terceira + 512 + 600, terceira + 512 + 512):
            r = validar_com('tar', 'TAR', arq[:corte])
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', terceira if corte < terceira + 1024 else terceira + 512), corte)

    def test_so_um_bloco_de_zeros_ou_lixo_depois_nao_fecha(self):
        arq, fim = C.tar()
        r = validar_com('tar', 'TAR', arq[:fim + 512] + A.aleatorio(3000, 4))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fim))
        r = validar_com('tar', 'TAR', arq[:fim] + A.aleatorio(3000, 5))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fim))

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq, _ = C.tar()
        self.assertIsNone(validar_com('tar', 'TAR', arq[:257] + b'ustar' + A.aleatorio(9000, 3)))
        self.assertIsNone(validar_com('tar', 'TAR', arq[:257] + b'ustar' + bytes(9000)))
        self.assertIsNone(validar_com('tar', 'TAR', bytes(9000)))

    def test_checksum_ou_tamanho_errado_nao_vira_achado(self):
        arq, _ = C.tar()
        for pos, valor in ((148, 0x31), (0, 0x58), (124, 0x39), (156, 0x5A), (258, 0x58)):
            ruim = bytearray(arq)
            ruim[pos] = valor
            self.assertIsNone(validar_com('tar', 'TAR', bytes(ruim)), pos)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq, _ = C.tar()
        confere_varredura(self, arq, 'TAR', 'tar')


class Bz2(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo(self):
        arq = C.bz2_()
        for depois in (bytes(9000), A.aleatorio(9000, 2)):
            r = validar_com('bz2', 'BZ2', bytes(100) + arq + depois, 100)
            self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao'], r['grupo']),
                             ('bom', len(arq), 'BZ2', 'bz2', 'compactado'))

    def test_fluxos_colados_valem_como_um(self):
        a, b = C.bz2_(), C.bz2_(C.conteudo(120000, 5), 9)
        r = validar_com('bz2', 'BZ2', a + b + bytes(3000))
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(a) + len(b)))

    def test_cortado_e_parcial(self):
        arq = C.bz2_()
        r = validar_com('bz2', 'BZ2', arq[:len(arq) // 2])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', len(arq) // 2))
        a, b = C.bz2_(), C.bz2_(C.conteudo(120000, 5))
        r = validar_com('bz2', 'BZ2', a + b[:len(b) // 2])
        self.assertEqual(r['estado'], 'parcial')

    def test_dano_no_meio_e_parcial_antes_do_pedaco_ruim(self):
        arq = bytearray(C.bz2_(C.conteudo(2_500_000)))
        arq[len(arq) * 3 // 4] ^= 0xFF
        r = validar_com('bz2', 'BZ2', bytes(arq) + bytes(100))
        self.assertEqual(r['estado'], 'parcial')
        self.assertLess(r['tamanho'], len(arq) * 3 // 4 + 1)

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = C.bz2_()
        cab = arq[:10]
        for resto in (A.aleatorio(9000, 3), bytes(9000)):
            self.assertIsNone(validar_com('bz2', 'BZ2', cab + resto))
            self.assertIsNone(validar_com('bz2', 'BZ2', b'BZh9' + resto))
        self.assertIsNone(validar_com('bz2', 'BZ2', cab))
        self.assertIsNone(validar_com('bz2', 'BZ2', b'BZh0' + arq[4:]))

    def test_bomba_de_zeros_para_no_teto_de_saida(self):
        import bz2
        from recuperacao.validadores import compactado
        bomba = bz2.compress(bytes(40 << 20), 9)
        with unittest.mock.patch.object(compactado, '_ZIP_DESCOMP_MAX', 8 << 20):
            r = validar_com('bz2', 'BZ2', bomba)
        self.assertEqual(r['estado'], 'parcial')

    def test_teto_vale_para_a_soma_dos_fluxos_colados(self):
        import bz2
        from recuperacao.validadores import compactado
        um = bz2.compress(bytes(4 << 20), 9)
        with unittest.mock.patch.object(compactado, '_ZIP_DESCOMP_MAX', 8 << 20):
            r = validar_com('bz2', 'BZ2', um * 4)                    # cada um cabe no teto; a soma (16 MiB) não
            self.assertEqual(r['estado'], 'parcial')
            r = validar_com('bz2', 'BZ2', um)                        # um só continua bom
            self.assertEqual((r['estado'], r['tamanho']), ('bom', len(um)))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        confere_varredura(self, C.bz2_(), 'BZ2', 'bz2')


class Xz(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo(self):
        import lzma
        for check in (lzma.CHECK_NONE, lzma.CHECK_CRC32, lzma.CHECK_CRC64, lzma.CHECK_SHA256):
            arq = C.xz(check=check)
            for depois in (bytes(9000), A.aleatorio(9000, 2)):
                r = validar_com('xz', 'XZ', bytes(100) + arq + depois, 100)
                self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao'], r['grupo']),
                                 ('bom', len(arq), 'XZ', 'xz', 'compactado'), check)

    def test_fluxos_colados_valem_como_um(self):
        a, b = C.xz(), C.xz(C.conteudo(90000, 5))
        r = validar_com('xz', 'XZ', a + b + bytes(3000))
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(a) + len(b)))

    def test_cortado_e_parcial_e_sem_o_rodape_nao_fecha(self):
        arq = C.xz()
        r = validar_com('xz', 'XZ', arq[:len(arq) * 2 // 3])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', len(arq) * 2 // 3))
        r = validar_com('xz', 'XZ', arq[:-6] + bytes(300))          # o rodapé (e o "YZ") falta ou foi sobrescrito
        self.assertEqual(r['estado'], 'parcial')

    def test_indice_ou_rodape_alterado_nao_fecha(self):
        arq = bytearray(C.xz())
        arq[-8] ^= 0xFF                                              # tamanho de trás no rodapé
        r = validar_com('xz', 'XZ', bytes(arq) + bytes(100))
        self.assertEqual(r['estado'], 'parcial')

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = C.xz()
        cab = arq[:12]
        for resto in (A.aleatorio(9000, 3), bytes(9000)):
            self.assertIsNone(validar_com('xz', 'XZ', cab + resto))
        self.assertIsNone(validar_com('xz', 'XZ', arq[:6] + A.aleatorio(9000, 4)))
        ruim = bytearray(arq)
        ruim[8] ^= 1                                                 # CRC dos flags do cabeçalho
        self.assertIsNone(validar_com('xz', 'XZ', bytes(ruim)))

    def test_bomba_de_zeros_para_no_teto_de_saida(self):
        import lzma
        from recuperacao.validadores import compactado
        bomba = lzma.compress(bytes(40 << 20), format=lzma.FORMAT_XZ, preset=1)
        with unittest.mock.patch.object(compactado, '_ZIP_DESCOMP_MAX', 8 << 20):
            r = validar_com('xz', 'XZ', bomba)
        self.assertEqual(r['estado'], 'parcial')

    def test_xz_teto_vale_para_a_soma_dos_fluxos_colados(self):
        import lzma
        from recuperacao.validadores import compactado
        um = lzma.compress(bytes(4 << 20), format=lzma.FORMAT_XZ, preset=1)
        with unittest.mock.patch.object(compactado, '_ZIP_DESCOMP_MAX', 8 << 20):
            r = validar_com('xz', 'XZ', um * 4)                    # cada um cabe no teto; a soma (16 MiB) não
            self.assertEqual(r['estado'], 'parcial')
            r = validar_com('xz', 'XZ', um)                        # um só continua bom
            self.assertEqual((r['estado'], r['tamanho']), ('bom', len(um)))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        confere_varredura(self, C.xz(), 'XZ', 'xz')


class Cab(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_do_cabecalho(self):
        for reserva in (False, True):
            arq = C.cab(reserva=reserva)
            for depois in (bytes(9000), A.aleatorio(9000, 2)):
                r = validar_com('cab', 'CAB', bytes(100) + arq + depois, 100)
                self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao'], r['grupo']),
                                 ('bom', len(arq), 'CAB', 'cab', 'compactado'), reserva)

    def test_cortado_e_parcial_ate_o_fim_da_midia(self):
        arq = C.cab()
        for corte in (len(arq) // 2, len(arq) - 1):
            r = validar_com('cab', 'CAB', arq[:corte])
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', corte))

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = C.cab()
        for cab in (b'MSCF', arq[:36], arq[:44]):
            self.assertIsNone(validar_com('cab', 'CAB', cab + A.aleatorio(9000, 3)))
            self.assertIsNone(validar_com('cab', 'CAB', cab + bytes(9000)))

    def test_campos_incoerentes_nao_viram_achado(self):
        arq = C.cab()
        for pos, valor in ((4, b'\x01'), (12, b'\x01'), (24, b'\x09'), (25, b'\x02'), (30, b'\x10'), (26, b'\x00\x00'),
                           (28, b'\x00\x00'), (16, b'\x05\x00\x00\x00'), (8, b'\x10\x00\x00\x00'),
                           (36, b'\x01\x00\x00\x00'), (36 + 6, b'\x07\x00'), (44 + 8, b'\x05\x00'), (44 + 16, b'\x00')):
            ruim = bytearray(arq)
            ruim[pos:pos + len(valor)] = valor
            self.assertIsNone(validar_com('cab', 'CAB', bytes(ruim)), pos)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        confere_varredura(self, C.cab(), 'CAB', 'cab')


class ZipOoxmlEspecial(unittest.TestCase):
    def test_inteiro_e_bom_com_o_subtipo_certo(self):
        for tipo, nomes in C.OOXML.items():
            arq = C.zip_com(nomes)
            r = validar_com('zip', 'ZIP', bytes(100) + arq + bytes(3000), 100)
            self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao'], r['grupo']),
                             ('bom', len(arq), tipo, tipo.lower(), 'documento'), tipo)

    def test_os_tres_comuns_continuam_iguais(self):
        for tipo, pasta in (('DOCX', 'word/document.xml'), ('XLSX', 'xl/workbook.xml'), ('PPTX', 'ppt/presentation.xml')):
            r = validar_com('zip', 'ZIP', C.zip_com(['[Content_Types].xml', pasta]))
            self.assertEqual((r['tipo'], r['grupo']), (tipo, 'documento'))

    def test_cortado_e_parcial_e_ainda_sabe_o_subtipo(self):
        for tipo, nomes in C.OOXML.items():
            arq = C.zip_com(nomes)
            r = validar_com('zip', 'ZIP', arq[:len(arq) // 2 + 300])
            self.assertEqual((r['estado'], r['tipo']), ('parcial', tipo), tipo)
            self.assertLess(r['tamanho'], len(arq) // 2 + 300)

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = C.zip_com(C.OOXML['XLSB'])
        self.assertIsNone(validar_com('zip', 'ZIP', arq[:4] + A.aleatorio(9000, 3)))
        self.assertIsNone(validar_com('zip', 'ZIP', arq[:4] + bytes(9000)))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for tipo, nomes in C.OOXML.items():
            confere_varredura(self, C.zip_com(nomes), tipo, tipo.lower(), grupo='documento')


class ZipPeloMimetype(unittest.TestCase):
    MIMES = {'ODG': b'application/vnd.oasis.opendocument.graphics', 'ODB': b'application/vnd.oasis.opendocument.base',
             'IDML': b'application/vnd.adobe.indesign-idml-package', 'ODT': b'application/vnd.oasis.opendocument.text',
             'ODS': b'application/vnd.oasis.opendocument.spreadsheet', 'EPUB': b'application/epub+zip'}

    def monta(self, tipo):
        return C.zip_com(['content.xml', 'META-INF/manifest.xml', 'dados.bin'], mimetype=self.MIMES[tipo])

    def test_inteiro_e_bom_com_o_subtipo_certo(self):
        for tipo in self.MIMES:
            arq = self.monta(tipo)
            r = validar_com('zip', 'ZIP', bytes(100) + arq + bytes(3000), 100)
            self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao'], r['grupo']),
                             ('bom', len(arq), tipo, tipo.lower(), 'documento'), tipo)

    def test_mimetype_desconhecido_ou_fora_do_lugar_fica_zip(self):
        r = validar_com('zip', 'ZIP', C.zip_com(['content.xml'], mimetype=b'application/x-qualquer-coisa'))
        self.assertEqual(r['tipo'], 'ZIP')
        r = validar_com('zip', 'ZIP', C.zip_com(['mimetype', 'content.xml'], mimetype=None))     # deflate, não armazenado
        self.assertEqual(r['tipo'], 'ZIP')

    def test_cortado_e_parcial_e_ainda_sabe_o_subtipo(self):
        for tipo in ('ODG', 'ODB', 'IDML'):
            arq = self.monta(tipo)
            r = validar_com('zip', 'ZIP', arq[:len(arq) * 2 // 3])
            self.assertEqual((r['estado'], r['tipo']), ('parcial', tipo), tipo)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for tipo in ('ODG', 'ODB', 'IDML'):
            confere_varredura(self, self.monta(tipo), tipo, tipo.lower(), grupo='documento')


class ZipIwork(unittest.TestCase):
    NOMES = {'PAGES': ['Index/Document.iwa', 'Index/DocumentStylesheet.iwa', 'Metadata/Properties.plist'],
             'NUMBERS': ['Index/Document.iwa', 'Index/CalculationEngine.iwa', 'Index/Tables/DataList.iwa'],
             'KEY': ['Index/Document.iwa', 'Index/Slide-1.iwa', 'Index/SlideStyles.iwa']}

    def test_inteiro_e_bom_com_o_aplicativo_certo(self):
        for tipo, nomes in self.NOMES.items():
            arq = C.zip_com(nomes)
            r = validar_com('zip', 'ZIP', bytes(100) + arq + bytes(3000), 100)
            self.assertEqual((r['estado'], r['tamanho'], r['tipo'], r['extensao'], r['grupo']),
                             ('bom', len(arq), tipo, tipo.lower(), 'documento'), tipo)

    def test_sem_document_iwa_ou_no_formato_antigo_fica_zip(self):
        self.assertEqual(validar_com('zip', 'ZIP', C.zip_com(['Index/CalculationEngine.iwa', 'x.bin']))['tipo'], 'ZIP')
        self.assertEqual(validar_com('zip', 'ZIP', C.zip_com(['index.xml', 'QuickLook/Thumbnail.jpg']))['tipo'], 'ZIP')

    def test_cortado_e_parcial_e_ainda_sabe_o_aplicativo(self):
        for tipo, nomes in self.NOMES.items():
            arq = C.zip_com(nomes)
            r = validar_com('zip', 'ZIP', arq[:len(arq) * 2 // 3])
            self.assertEqual((r['estado'], r['tipo']), ('parcial', tipo), tipo)

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for tipo, nomes in self.NOMES.items():
            confere_varredura(self, C.zip_com(nomes), tipo, tipo.lower(), grupo='documento')


if __name__ == '__main__':
    unittest.main()
