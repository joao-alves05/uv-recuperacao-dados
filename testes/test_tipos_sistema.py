# -*- coding: utf-8 -*-
"""Tipos de sistema acrescentados ao carving: PFX/P12, PEM/CRT/KEY, PE (EXE/DLL/SYS), TTF/OTF e hive do registro (REG).

Para cada tipo: inteiro sai bom com o tamanho exato; cortado sai parcial; cabeçalho com lixo ou com zeros não vira
achado; varrer uma imagem com o arquivo no meio de lixo acha no offset e com o SHA-256 certos, nos dois modos."""
import hashlib
import unittest

import amostras_sistema as M
import auxiliar  # noqa: F401  (põe a raiz no caminho)

from recuperacao import carving, validar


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


def so(tipos, dados, modo='profunda'):
    return [x for x in varrer(dados, modo) if x['tipo'] in tipos]


class Tipo:
    """Os cinco testes de todo tipo. `amostras()` devolve (bytes, tipo, extensão, grupo)."""
    parcial_exato = False
    cabecalho_lixo = 16
    pontuacao = 100

    def amostras(self):
        raise NotImplementedError

    def corte(self, a):
        return len(a) // 2 + 7

    def test_inteiro_sai_bom_com_o_tamanho_exato(self):
        for a, tipo, ext, grupo in self.amostras():
            for modo in ('rapida', 'profunda'):
                r = [x for x in varrer(a, modo) if x['tipo'] == tipo]
                self.assertEqual(len(r), 1, (tipo, modo, r))
                self.assertEqual((r[0]['extensao'], r[0]['grupo']), (ext, grupo))
                self.assertEqual((r[0]['estado'], r[0]['tamanho'], r[0]['offset']), ('bom', len(a), 0))
                self.assertLessEqual(r[0]['pontuacao'], self.pontuacao)

    def test_cortado_sai_parcial(self):
        for a, tipo, _e, _g in self.amostras():
            c = self.corte(a)
            for modo in ('rapida', 'profunda'):
                r = [x for x in varrer(a[:c], modo) if x['tipo'] == tipo]
                self.assertEqual(len(r), 1, (tipo, r))
                self.assertEqual(r[0]['estado'], 'parcial')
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


class TestPfx(Tipo, unittest.TestCase):
    parcial_exato = True
    cabecalho_lixo = 24

    def amostras(self):
        return [(M.pfx(), 'PFX', 'pfx', 'documento'), (M.pfx(1500, mac=False), 'PFX', 'pfx', 'documento'),
                (M.pfx(300, semente=7), 'PFX', 'pfx', 'documento')]

    def test_oid_que_nao_e_pkcs7_data_nao_passa(self):
        a = bytearray(M.pfx())
        a[20] ^= 1
        self.assertEqual(so(('PFX',), bytes(a) + lixo(3000)), [])

    def test_macdata_que_nao_fecha_o_tamanho_nao_passa(self):
        a = M.pfx()
        b = bytearray(a)
        b[2:4] = (len(a) - 4 + 6).to_bytes(2, 'big')       # o total diz ser maior do que o MacData fecha
        self.assertEqual(so(('PFX',), bytes(b) + lixo(3000)), [])

    def test_so_3082_nao_basta(self):
        self.assertEqual(so(('PFX',), b'\x30\x82\x01\x00' + lixo(4000)), [])


class TestPem(Tipo, unittest.TestCase):
    parcial_exato = True
    cabecalho_lixo = 28

    def amostras(self):
        return [(M.pem(), 'CRT', 'crt', 'documento'),
                (M.pem(b'RSA PRIVATE KEY', 1200, b'\r\n', 3), 'KEY', 'key', 'documento'),
                (M.pem(b'PRIVATE KEY', 600), 'KEY', 'key', 'documento'),
                (M.pem(b'PUBLIC KEY', 200), 'PEM', 'pem', 'documento'),
                (M.pem(b'RSA PRIVATE KEY', 700, b'\n', 4, b'Proc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,00AA\n\n'),
                 'KEY', 'key', 'documento')]

    def test_rodape_de_outro_rotulo_nao_fecha(self):
        a = M.pem(b'CERTIFICATE').replace(b'END CERTIFICATE', b'END PUBLIC KEY')
        self.assertEqual(so(('CRT', 'PEM', 'KEY'), a + lixo(3000)), [])

    def test_texto_comum_entre_o_inicio_e_o_rodape_nao_passa(self):
        a = b'-----BEGIN CERTIFICATE-----\nisto nao e base64 {} !!\n-----END CERTIFICATE-----\n'
        self.assertEqual(so(('CRT',), a), [])


class TestPe(Tipo, unittest.TestCase):
    cabecalho_lixo = 140
    pontuacao = 70

    def amostras(self):
        return [(M.pe(), 'EXE', 'exe', 'outro'), (M.pe(mais=True, dll=True), 'DLL', 'dll', 'outro'),
                (M.pe(sys=True), 'SYS', 'sys', 'outro'), (M.pe(cert=0x180), 'EXE', 'exe', 'outro')]

    def test_overlay_depois_das_secoes_fica_de_fora(self):
        a = M.pe()
        r = so(('EXE',), a + lixo(5000, 21))
        self.assertEqual((r[0]['tamanho'], r[0]['pontuacao']), (len(a), 70))

    def test_secao_que_aponta_para_antes_do_fim_do_cabecalho_nao_passa(self):
        a = bytearray(M.pe())
        i = a.index(b'.text') + 20
        a[i:i + 4] = (0x10).to_bytes(4, 'little')
        self.assertEqual(so(('EXE', 'DLL', 'SYS'), bytes(a) + lixo(3000)), [])


class TestPePonteiroFora(unittest.TestCase):
    def test_secao_que_comeca_depois_da_midia_nao_estende_o_parcial(self):
        a = bytearray(M.pe())
        i = a.index(b'.data') + 20
        a[i:i + 4] = (0x100000).to_bytes(4, 'little')           # PointerToRawData da segunda seção, fora da mídia
        dados = bytes(a) + lixo(5000, 21)
        ass = next(x for x in carving.carregar().assinaturas if x['validar'] == 'pe' and x['tipo'] == 'EXE')
        r = validar.VALIDADORES['pe'](validar.Janela(Memoria(dados)), 0, len(dados), ass)
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', 0x400))   # o fim da primeira seção, não a mídia


class TestFonte(Tipo, unittest.TestCase):
    cabecalho_lixo = 28

    def amostras(self):
        return [(M.fonte(), 'TTF', 'ttf', 'outro'), (M.fonte(cff=True), 'OTF', 'otf', 'outro'),
                (M.fonte(semente=9), 'TTF', 'ttf', 'outro')]

    def test_search_range_errado_nao_passa(self):
        a = bytearray(M.fonte())
        a[6] ^= 0x10
        self.assertEqual(so(('TTF', 'OTF'), bytes(a) + lixo(3000)), [])

    def test_head_sem_o_numero_magico_nao_passa(self):
        a = bytearray(M.fonte())
        i = a.index(bytes.fromhex('5F0F3CF5'))
        a[i] ^= 0xFF
        self.assertEqual(so(('TTF', 'OTF'), bytes(a) + lixo(3000)), [])


class TestReg(Tipo, unittest.TestCase):
    cabecalho_lixo = 600

    def amostras(self):
        return [(M.reg(4), 'REG', 'reg', 'outro'), (M.reg(2), 'REG', 'reg', 'outro')]

    def corte(self, a):
        return 4096 * 2 + 7                      # o cabeçalho e o primeiro hbin inteiros

    def test_checksum_errado_nao_passa(self):
        a = bytearray(M.reg())
        a[4] ^= 1
        self.assertEqual(so(('REG',), bytes(a) + lixo(3000)), [])

    def test_hbin_fora_do_lugar_deixa_parcial_no_ultimo_inteiro(self):
        a = bytearray(M.reg(4))
        a[4096 * 3:4096 * 3 + 4] = b'XXXX'
        r = so(('REG',), bytes(a))
        self.assertEqual((r[0]['estado'], r[0]['tamanho']), ('parcial', 4096 * 3))


if __name__ == '__main__':
    unittest.main()
