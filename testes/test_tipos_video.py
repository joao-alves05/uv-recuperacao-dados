# -*- coding: utf-8 -*-
"""Tipos de vídeo acrescentados ao carving: ASF (WMV/WMA), FLV e MPEG-PS (MPG/VOB).

Para cada tipo: inteiro sai bom com o tamanho exato; cortado sai parcial; cabeçalho com lixo ou com zeros não vira
achado; varrer uma imagem com o arquivo no meio de lixo acha no offset e com o SHA-256 certos, nos dois modos."""
import hashlib
import unittest

import amostras_video as M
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


class Tipo:
    """Os cinco testes de todo tipo. A subclasse diz o tipo, a extensão, o grupo e como montar a amostra."""
    tipo = ext = None
    grupo = 'video'
    parcial_exato = False
    cabecalho_lixo = 16

    def amostras(self):
        raise NotImplementedError

    def corte(self, a):
        return len(a) // 2 + 7

    def test_inteiro_sai_bom_com_o_tamanho_exato(self):
        for a, tipo, ext, grupo in self.amostras():
            for modo in ('rapida', 'profunda'):
                r = varrer(a, modo)
                self.assertEqual(len(r), 1, (tipo, modo, r))
                self.assertEqual((r[0]['tipo'], r[0]['extensao'], r[0]['grupo']), (tipo, ext, grupo))
                self.assertEqual((r[0]['estado'], r[0]['tamanho'], r[0]['offset']), ('bom', len(a), 0))

    def test_cortado_sai_parcial(self):
        for a, tipo, ext, grupo in self.amostras():
            c = self.corte(a)
            for modo in ('rapida', 'profunda'):
                r = varrer(a[:c], modo)
                self.assertEqual(len(r), 1, (tipo, r))
                self.assertEqual((r[0]['tipo'], r[0]['estado']), (tipo, 'parcial'))
                self.assertLessEqual(r[0]['tamanho'], c)
                if self.parcial_exato:
                    self.assertEqual(r[0]['tamanho'], c)

    def test_cabecalho_com_lixo_ou_zeros_nao_vira_achado(self):
        for a, tipo, _e, _g in self.amostras():
            n = self.cabecalho_lixo
            for resto in (lixo(4000), bytes(4000)):
                for modo in ('rapida', 'profunda'):
                    r = [x for x in varrer(a[:n] + resto, modo) if x['tipo'] == tipo]
                    self.assertEqual(r, [], (tipo, modo))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for a, tipo, _e, _g in self.amostras():
            for modo in ('rapida', 'profunda'):
                antes = 512 * 5
                img = lixo(antes, 3) + a + lixo(3000, 4)
                r = [x for x in varrer(img, modo) if x['tipo'] == tipo]
                self.assertEqual(len(r), 1, (tipo, modo, r))
                self.assertEqual(r[0]['offset'], antes)
                self.assertEqual(r[0]['estado'], 'bom')
                seu = img[r[0]['offset']:r[0]['offset'] + r[0]['tamanho']]
                self.assertEqual(hashlib.sha256(seu).hexdigest(), hashlib.sha256(a).hexdigest())


class TestAsf(Tipo, unittest.TestCase):
    parcial_exato = True

    def amostras(self):
        return [(M.asf(True), 'WMV', 'wmv', 'video'), (M.asf(False), 'WMA', 'wma', 'audio'),
                (M.asf(True, indice=False), 'WMV', 'wmv', 'video')]

    def test_data_object_menor_que_o_real_deixa_parcial_onde_o_encadeamento_quebra(self):
        a = bytearray(M.asf())
        i = a.index(M.G_DADOS) + 16
        a[i:i + 8] = (5000).to_bytes(8, 'little')          # o Data Object diz ter 5000 bytes; o resto não são objetos
        r = [x for x in varrer(bytes(a) + bytes(3000)) if x['tipo'] == 'WMV']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', a.index(M.G_DADOS) + 5000))

    def test_cabecalho_sem_data_object_nao_passa(self):
        a = bytearray(M.asf())
        i = a.index(M.G_DADOS)
        a[i:i + 16] = lixo(16, 8)
        self.assertEqual([x for x in varrer(bytes(a)) if x['tipo'] in ('WMV', 'WMA')], [])


class TestFlv(Tipo, unittest.TestCase):
    cabecalho_lixo = 16

    def amostras(self):
        return [(M.flv(), 'FLV', 'flv', 'video'), (M.flv(40), 'FLV', 'flv', 'video')]

    def test_tag_que_nao_fecha_deixa_parcial_no_fim_da_ultima_boa(self):
        a = bytearray(M.flv(12))
        boas = M.flv(8)
        a[len(boas) - 2] ^= 0xFF                      # PreviousTagSize da 8a tag errado
        r = [x for x in varrer(bytes(a) + bytes(3000)) if x['tipo'] == 'FLV']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', len(M.flv(7))))

    def test_so_o_cabecalho_e_uma_tag_nao_basta(self):
        self.assertEqual([x for x in varrer(M.flv(1) + bytes(3000)) if x['tipo'] == 'FLV'], [])


class TestMpg(Tipo, unittest.TestCase):
    def amostras(self):
        return [(M.mpg(True), 'MPG', 'mpg', 'video'), (M.mpg(False), 'MPG', 'mpg', 'video'),
                (M.vob(), 'VOB', 'vob', 'video')]

    def test_sem_o_fim_001b9_pega_o_ultimo_pacote_inteiro(self):
        a = M.mpg(True)[:-4]
        r = [x for x in varrer(a + lixo(5000, 6)) if x['tipo'] == 'MPG']
        self.assertEqual(r[0]['tamanho'], len(a))
        self.assertEqual(r[0]['estado'], 'bom')          # parou num limite de setor de 2048

    def test_marcadores_do_pack_errados_nao_passam(self):
        for v, i, mascara in ((True, 6, 0xFB), (True, 9, 0xFE), (False, 6, 0xFE), (False, 9, 0x7F)):
            a = bytearray(M.mpg(v))
            for k in range(6):                           # estraga o marcador de todos os packs
                a[2048 * k + i] &= mascara
            self.assertEqual([x for x in varrer(bytes(a)) if x['tipo'] in ('MPG', 'VOB')], [], (v, i))

    def test_menos_de_3_pacotes_nao_passa(self):
        a = M.mpg(True, 1)
        self.assertEqual([x for x in varrer(a + bytes(4000)) if x['tipo'] in ('MPG', 'VOB')], [])

    def test_pes_gigante_deixa_parcial_no_ultimo_pacote_inteiro(self):
        a = bytearray(M.mpg(True))
        a[2048 * 3 + 14 + 4:2048 * 3 + 14 + 6] = b'\xff\xf0'      # PES do 4o setor diz ter 65520 bytes
        r = [x for x in varrer(bytes(a)) if x['tipo'] == 'MPG']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', 2048 * 3 + 14))


class TestSwf(Tipo, unittest.TestCase):
    def amostras(self):
        return [(M.swf('F'), 'SWF', 'swf', 'video'), (M.swf('C'), 'SWF', 'swf', 'video'),
                (M.swf('Z'), 'SWF', 'swf', 'video'), (M.swf('F', 3, 6), 'SWF', 'swf', 'video')]

    def test_fws_com_file_length_maior_que_o_real_deixa_parcial_antes_da_end(self):
        a = bytearray(M.swf('F'))
        a[4:8] = (len(a) + 10).to_bytes(4, 'little')
        r = [x for x in varrer(bytes(a) + lixo(3000, 8)) if x['tipo'] == 'SWF']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', len(a) - 2))

    def test_cws_e_zws_com_tamanho_descompactado_errado_nao_passam(self):
        for modo in 'CZ':
            for delta in (-30, 30):
                a = bytearray(M.swf(modo))
                a[4:8] = (int.from_bytes(a[4:8], 'little') + delta).to_bytes(4, 'little')
                self.assertEqual([x for x in varrer(bytes(a) + lixo(3000, 9)) if x['tipo'] == 'SWF'], [], (modo, delta))

    def test_cws_com_o_fluxo_zlib_corrompido_nao_passa(self):
        a = bytearray(M.swf('C'))
        a[len(a) // 2] ^= 0x55
        self.assertEqual([x for x in varrer(bytes(a) + lixo(3000, 9)) if x['tipo'] == 'SWF'], [])

    def test_zws_acha_o_fim_pelo_fluxo_e_nao_leva_o_lixo_que_vem_depois(self):
        a = M.swf('Z')
        r = [x for x in varrer(lixo(1024, 3) + a + lixo(5000, 4), 'profunda') if x['tipo'] == 'SWF']
        self.assertEqual([(x['offset'], x['tamanho'], x['estado']) for x in r], [(1024, len(a), 'bom')])

    def test_so_o_cabecalho_nao_basta(self):
        for modo in 'FCZ':
            self.assertEqual([x for x in varrer(M.swf(modo)[:12] + bytes(3000)) if x['tipo'] == 'SWF'], [], modo)

    def test_versao_fora_da_faixa_nao_passa(self):
        for v in (0, 61, 200):
            a = bytearray(M.swf('F'))
            a[3] = v
            self.assertEqual([x for x in varrer(bytes(a)) if x['tipo'] == 'SWF'], [], v)


class TestVcdDat(Tipo, unittest.TestCase):
    def amostras(self):
        return [(M.vcd_dat(12), 'DAT', 'dat', 'video'), (M.vcd_dat(40, 7), 'DAT', 'dat', 'video')]

    def corte(self, a):
        return 44 + 2352 * 5 + 1000

    def test_cortado_no_meio_do_setor_fica_nos_setores_inteiros(self):
        a = M.vcd_dat(12)
        r = [x for x in varrer(a[:44 + 2352 * 5 + 1000], 'profunda') if x['tipo'] == 'DAT']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', 44 + 2352 * 5))

    def test_setor_sem_sync_no_meio_encerra_o_arquivo_parcial(self):
        a = bytearray(M.vcd_dat(12))
        a[44 + 2352 * 7] = 0x55
        r = [x for x in varrer(bytes(a) + lixo(3000, 3)) if x['tipo'] == 'DAT']
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', 44 + 2352 * 7))

    def test_tamanho_do_riff_incoerente_ou_sem_sync_nao_passa(self):
        a = bytearray(M.vcd_dat(12))
        a[4] ^= 1
        self.assertEqual([x for x in varrer(bytes(a)) if x['tipo'] == 'DAT'], [])
        b = bytearray(M.vcd_dat(12))
        b[44] = 1
        self.assertEqual([x for x in varrer(bytes(b)) if x['tipo'] == 'DAT'], [])
        c = M.vcd_dat(12)
        self.assertEqual([x for x in varrer(c.replace(b'CDXA', b'WAVE', 1)) if x['tipo'] == 'DAT'], [])


class TestAep(Tipo, unittest.TestCase):
    def amostras(self):
        return [(M.aep(6), 'AEP', 'aep', 'video'), (M.aep(2, 5), 'AEP', 'aep', 'video'), (M.aep(25, 9), 'AEP', 'aep', 'video')]

    def test_cortado_fica_no_ultimo_pedaco_inteiro(self):
        a = M.aep(6)
        r = [x for x in varrer(a[:len(a) // 2], 'profunda') if x['tipo'] == 'AEP']
        self.assertEqual(r[0]['estado'], 'parcial')
        pos, n = 12, 0
        while pos + 8 <= len(a) // 2:                 # onde o último pedaço inteiro termina, medido de fora
            sz = int.from_bytes(a[pos + 4:pos + 8], 'big')
            if pos + 8 + sz > len(a) // 2:
                break
            pos, n = pos + 8 + sz + (sz & 1), n + 1
        self.assertEqual(r[0]['tamanho'], pos)

    def test_tamanho_do_rifx_menor_que_o_real_deixa_parcial_onde_o_pedaco_nao_cabe(self):
        a = bytearray(M.aep(6))
        a[4:8] = (len(a) - 8 - 60).to_bytes(4, 'big')
        r = [x for x in varrer(bytes(a) + lixo(3000, 4)) if x['tipo'] == 'AEP']
        self.assertEqual(r[0]['estado'], 'parcial')
        self.assertLess(r[0]['tamanho'], len(a) - 60)

    def test_forma_ou_primeiro_pedaco_errados_nao_passam(self):
        for velho, novo in ((b'Egg!', b'Egx!'), (b'head', b'hexd')):
            self.assertEqual([x for x in varrer(M.aep(6).replace(velho, novo, 1)) if x['tipo'] == 'AEP'], [], velho)

    def test_riff_little_endian_nao_e_aep(self):
        a = M.aep(6).replace(b'RIFX', b'RIFF', 1)
        self.assertEqual([x for x in varrer(a) if x['tipo'] == 'AEP'], [])


if __name__ == '__main__':
    unittest.main()
