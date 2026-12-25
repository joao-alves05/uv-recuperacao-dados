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

    def test_fim_por_pagina_sem_marca_nao_e_confirmado(self):
        # o formato não declara o tamanho: cortado + lixo é indistinguível de inteiro + lixo; fica bom, mas fraco e com nota
        arq = E.mdb()
        for depois in (A.aleatorio(100000, 6), bytes(100000)):
            r = validar_com('mdb', 'MDB', arq[:4096 * 20] + depois)
            self.assertEqual((r['estado'], r['tamanho']), ('bom', 4096 * 20))
            self.assertLess(r['pontuacao'], 70)
            self.assertIn('pode ser um arquivo cortado', r['nota'])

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


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Kdbx4(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo(self):
        arq = E.kdbx4()
        for depois in (bytes(5000), A.aleatorio(5000, 2)):
            r = validar_com('kdbx', 'KDBX', bytes(100) + arq + depois, 100)
            self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)))

    def test_cortado_e_parcial_ate_o_ultimo_bloco_inteiro(self):
        arq = E.kdbx4()
        terminador = len(arq) - 36                          # onde começa o bloco final de tamanho 0
        r = validar_com('kdbx', 'KDBX', arq[:len(arq) - 20])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', terminador))
        r = validar_com('kdbx', 'KDBX', arq[:terminador - 1000])        # corta dentro do 3o bloco (2500 + 36)
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', terminador - 2536))
        self.assertIsNone(validar_com('kdbx', 'KDBX', arq[:terminador - 2536 - 3000 - 36 - 3000 - 36 + 100]))   # nenhum bloco inteiro

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        arq = E.kdbx4()
        cab = arq[:arq.index(b'\r\n\r\n') + 4]
        self.assertIsNone(validar_com('kdbx', 'KDBX', cab + A.aleatorio(20000, 3)))
        self.assertIsNone(validar_com('kdbx', 'KDBX', cab + bytes(20000)))
        self.assertIsNone(validar_com('kdbx', 'KDBX', arq[:8] + A.aleatorio(20000, 4)))
        self.assertIsNone(validar_com('kdbx', 'KDBX', arq[:8] + bytes(20000)))
        # cabeçalho e SHA-256 certos, mas o HMAC do bloco é zero: não há dado de verdade
        zerado = cab + hashlib.sha256(cab).digest() + A.aleatorio(32, 5) + bytes(5000)
        self.assertIsNone(validar_com('kdbx', 'KDBX', zerado))

    def test_cabecalho_alterado_nao_confere_com_o_sha256(self):
        arq = bytearray(E.kdbx4())
        arq[40] ^= 1
        self.assertIsNone(validar_com('kdbx', 'KDBX', bytes(arq)))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq = E.kdbx4()
        for modo, antes in (('rapida', 4096), ('profunda', 4099)):
            achados, img = varrido(arq, 'KDBX', modo, antes)
            self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                             [('bom', len(arq), antes, 'banco', 'kdbx')], modo)
            a = achados[0]
            self.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))


class Kdbx3eKdb(unittest.TestCase):
    CASOS = (('kdbx', 'KDBX', E.kdbx3), ('kdb', 'KDB', E.kdb))

    def test_termina_nos_zeros_como_parcial_de_pontuacao_baixa(self):
        for nome, tipo, monta in self.CASOS:
            arq = monta()
            r = validar_com(nome, tipo, bytes(100) + arq + bytes(9000), 100)
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', len(arq)), nome)
            self.assertLessEqual(r['pontuacao'], 40)

    def test_corpo_cortado_vai_ate_o_fim_da_midia_alinhado_a_16(self):
        for nome, tipo, monta in self.CASOS:
            arq = monta()
            corte = len(arq) - 995 if nome == 'kdbx' else len(arq) - 997
            cab = len(arq) - 6000 if nome == 'kdbx' else 124        # tamanho do cabeçalho (o corpo tem 6000 / 4000 bytes)
            r = validar_com(nome, tipo, arq[:corte])
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', cab + (corte - cab) // 16 * 16), nome)
            self.assertLessEqual(r['pontuacao'], 20)

    def test_lixo_ou_zeros_depois_do_cabecalho_nao_viram_achado(self):
        k3, k1 = E.kdbx3(), E.kdb()
        for nome, tipo, cab in (('kdbx', 'KDBX', k3[:k3.index(b'\r\n\r\n') + 4]), ('kdb', 'KDB', k1[:124])):
            self.assertIsNone(validar_com(nome, tipo, cab + bytes(20000)), nome)
            self.assertIsNone(validar_com(nome, tipo, cab[:8] + A.aleatorio(20000, 6)), nome)
            self.assertIsNone(validar_com(nome, tipo, cab[:8] + bytes(20000)), nome)

    def test_cabecalho_kdb_incoerente_nao_vira_achado(self):
        arq = E.kdb()
        for pos, valor in ((8, b'\x00\x00\x00\x00'), (8, b'\x13\x00\x00\x00'), (12, b'\x02\x00\x04\x00'),
                           (48, bytes(4)), (48, b'\xff\xff\xff\xff'), (120, bytes(4))):
            ruim = bytearray(arq)
            ruim[pos:pos + 4] = valor
            self.assertIsNone(validar_com('kdb', 'KDB', bytes(ruim)), pos)

    def test_varredura_acha_no_offset_certo_e_o_trecho_confere(self):
        for nome, tipo, monta in self.CASOS:
            arq = monta()
            for modo, antes in (('rapida', 4096), ('profunda', 4099)):
                img = A.aleatorio(antes, 11) + arq + bytes(9000)
                achados = [a for a in varrer(img, modo)[0] if a['tipo'] == tipo]
                self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                                 [('parcial', len(arq), antes, 'banco', nome)], (nome, modo))
                a = achados[0]
                self.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))


class Mbox(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo_e_pontuacao_ate_60(self):
        for crlf in (False, True):
            arq = E.mbox(crlf=crlf)
            for depois in (bytes(9000), A.aleatorio(9000, 2)):
                r = validar_com('mbox', 'MBOX', bytes(512) + arq + depois, 512)
                self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)), crlf)
                self.assertLessEqual(r['pontuacao'], 60)

    def test_cortado_e_parcial_ate_o_fim_do_trecho(self):
        arq = E.mbox()
        for corte in (len(arq) // 2, len(arq) - 7):
            r = validar_com('mbox', 'MBOX', arq[:corte])
            self.assertEqual((r['estado'], r['tamanho']), ('parcial', corte))

    def test_trecho_binario_no_meio_encerra_o_arquivo_na_ultima_linha_boa(self):
        arq = E.mbox()
        corte = arq.index(b'\n', len(arq) // 2) + 1
        r = validar_com('mbox', 'MBOX', arq[:corte] + A.aleatorio(2000, 4) + arq[corte:])
        self.assertEqual((r['estado'], r['tamanho']), ('bom', corte))

    def test_lixo_ou_zeros_depois_do_from_nao_viram_achado(self):
        linha = E.mbox().split(b'\n')[0] + b'\n'
        self.assertIsNone(validar_com('mbox', 'MBOX', b'From ' + A.aleatorio(9000, 3)))
        self.assertIsNone(validar_com('mbox', 'MBOX', b'From ' + bytes(9000)))
        self.assertIsNone(validar_com('mbox', 'MBOX', linha + A.aleatorio(9000, 5)))
        self.assertIsNone(validar_com('mbox', 'MBOX', linha + bytes(9000)))

    def test_linha_from_fora_do_formato_estrito_nao_vira_achado(self):
        arq = E.mbox()
        resto = arq[arq.index(b'\n'):]
        for linha in (b'From the desk of the manager, hello', b'From fulano Mon Jan  1 10:00:00 2021',
                      b'From ' + E._end('a').encode() + b' Xxx Jan  1 10:00:00 2021',
                      b'From ' + E._end('a').encode() + b' Mon Jan  1 10:00 2021',
                      b'From ' + E._end('a').encode() + b' Mon Jan  1 10:00:00'):
            self.assertIsNone(validar_com('mbox', 'MBOX', linha + resto), linha)
        self.assertIsNone(validar_com('mbox', 'MBOX', arq.split(b'\n')[0] + b'\n\nCorpo sem campo nenhum\n'))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq = E.mbox()
        # rápida: começo de setor; profunda: fora de setor, logo depois de uma linha em branco
        for modo, prefixo in (('rapida', A.aleatorio(4096, 11)), ('profunda', A.aleatorio(4097, 11) + b'\n\n')):
            img = prefixo + arq + A.aleatorio(5000, 12)
            achados = [a for a in varrer(img, modo)[0] if a['tipo'] == 'MBOX']
            self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                             [('bom', len(arq), len(prefixo), 'documento', 'mbox')], modo)
            a = achados[0]
            self.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))

    def test_fora_de_setor_e_sem_linha_em_branco_antes_nao_dispara(self):
        """Gatilho estrito: o "From " de 5 bytes aparece em qualquer texto; só vale no começo de setor ou depois de \\n\\n."""
        arq = E.mbox()
        for antes in (b'texto anterior\n', b'xx'):
            img = A.aleatorio(4096, 11) + antes + arq + A.aleatorio(5000, 12)
            inicio = 4096 + len(antes)              # só as mensagens do meio (depois de linha em branco) acham a si mesmas
            self.assertEqual([a for a in varrer(img, 'profunda')[0] if a['tipo'] == 'MBOX' and a['offset'] == inicio], [])
        self.assertIsNone(validar_com('mbox', 'MBOX', b'texto\n' + arq, 6))
        self.assertIsNotNone(validar_com('mbox', 'MBOX', b'texto\n\n' + arq, 7))

    def test_texto_com_from_no_comeco_da_linha_nao_le_o_arquivo_inteiro(self):
        """O que reprova a versão antiga: ela lia e dividia 1 MiB por "From " encontrado (a varredura profunda ficava 100x mais lenta)."""
        class Conta(Memoria):
            maior = 0

            def ler(self, off, n):
                Conta.maior = max(Conta.maior, n)
                return super().ler(off, n)
        texto = (b'From the beginning of the story nobody knew.\nThe committee met on Tuesday.\n\n') * 40000
        a = next(x for x in carving.carregar().assinaturas if x['tipo'] == 'MBOX')
        for off in (0, 1024, 3):
            self.assertIsNone(validar.VALIDADORES['mbox'](validar.Janela(Conta(texto)), off, len(texto) - off, a))
        self.assertLessEqual(Conta.maior, 256 * 1024)


class Vcf(unittest.TestCase):
    def test_cadeia_inteira_e_bom_ate_o_ultimo_end_vcard(self):
        for versao, crlf in (('3.0', True), ('2.1', False), ('4.0', True)):
            arq = E.vcf(versao=versao, crlf=crlf)
            for depois in (bytes(9000), A.aleatorio(9000, 2), b'texto qualquer depois\r\n'):
                r = validar_com('vcf', 'VCF', bytes(100) + arq + depois, 100)
                self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)), (versao, depois[:6]))

    def test_cortado_e_parcial_ate_o_ultimo_cartao_inteiro(self):
        arq = E.vcf()
        um = len(arq) // 5
        r = validar_com('vcf', 'VCF', arq[:3 * um + 40])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', 3 * um))
        self.assertIsNone(validar_com('vcf', 'VCF', arq[:um - 10]))        # nem o primeiro cartão fechou

    def test_cartao_sem_versao_ou_sem_nome_nao_conta(self):
        arq = E.vcf(n=2, crlf=False)
        self.assertIsNone(validar_com('vcf', 'VCF', arq.replace(b'VERSION:3.0', b'VERSAO:3.0') + bytes(900)))
        self.assertIsNone(validar_com('vcf', 'VCF', arq.replace(b'N:Silva', b'X:Silva').replace(b'FN:', b'XX:') + bytes(900)))

    def test_lixo_ou_zeros_depois_do_begin_nao_viram_achado(self):
        for resto in (A.aleatorio(9000, 3), bytes(9000), b'\nVERSION:3.0\n' + A.aleatorio(9000, 4)):
            self.assertIsNone(validar_com('vcf', 'VCF', b'BEGIN:VCARD' + resto))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq = E.vcf()
        for modo, antes in (('rapida', 4096), ('profunda', 4099)):
            achados, img = varrido(arq, 'VCF', modo, antes)
            self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                             [('bom', len(arq), antes, 'documento', 'vcf')], modo)
            a = achados[0]
            self.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))


class Ics(unittest.TestCase):
    def test_inteiro_e_bom_com_o_tamanho_certo(self):
        for crlf, final in ((True, True), (False, True), (True, False)):
            arq = E.ics(crlf=crlf, quebra_final=final)
            # sem quebra final, texto colado no rodapé não dá para separar (só zeros ou binário depois)
            for depois in (bytes(9000), A.aleatorio(9000, 2)) + ((b'mais texto\r\n',) if final else ()):
                r = validar_com('ics', 'ICS', bytes(100) + arq + depois, 100)
                self.assertEqual((r['estado'], r['tamanho'], r['pontuacao']), ('bom', len(arq), 100), (crlf, final))

    def test_sem_o_rodape_e_parcial_ate_o_ultimo_componente_fechado(self):
        arq = E.ics(crlf=False)
        fim_3o = arq.index(b'UID:evento3')
        ate = arq.rindex(b'END:VEVENT\n', 0, fim_3o) + len(b'END:VEVENT\n')   # fim do 3o evento (indice 2)
        r = validar_com('ics', 'ICS', arq[:fim_3o + 20])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', ate))
        r = validar_com('ics', 'ICS', arq[:-len(b'END:VCALENDAR\n')] + bytes(900))
        self.assertEqual(r['estado'], 'parcial')
        self.assertIsNone(validar_com('ics', 'ICS', arq[:arq.index(b'BEGIN:VTIMEZONE') + 40]))   # nenhum componente fechado

    def test_componente_mal_aninhado_ou_sem_versao_nao_vira_achado(self):
        arq = E.ics(crlf=False)
        self.assertIsNone(validar_com('ics', 'ICS', arq.replace(b'VERSION:2.0', b'VERSION:9.9')))
        ruim = arq.replace(b'END:VALARM', b'END:VEVENT')
        r = validar_com('ics', 'ICS', ruim)
        self.assertEqual(r['estado'], 'parcial')                 # para no aninhamento errado, sem fechar o calendário

    def test_lixo_ou_zeros_depois_do_begin_nao_viram_achado(self):
        for resto in (A.aleatorio(9000, 3), bytes(9000), b'\r\nVERSION:2.0\r\n' + A.aleatorio(9000, 4)):
            self.assertIsNone(validar_com('ics', 'ICS', b'BEGIN:VCALENDAR' + resto))

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        arq = E.ics()
        for modo, antes in (('rapida', 4096), ('profunda', 4099)):
            achados, img = varrido(arq, 'ICS', modo, antes)
            self.assertEqual([(a['estado'], a['tamanho'], a['offset'], a['grupo'], a['extensao']) for a in achados],
                             [('bom', len(arq), antes, 'documento', 'ics')], modo)
            a = achados[0]
            self.assertEqual(sha(img[a['offset']:a['offset'] + a['tamanho']]), sha(arq))


if __name__ == '__main__':
    unittest.main()
