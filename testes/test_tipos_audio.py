# -*- coding: utf-8 -*-
"""Tipos novos da família audio (MP3 sem ID3, AAC ADTS, AMR, AIFF, MIDI): amostra inteira = bom, cortada = parcial,
lixo e zeros = nada, e a varredura (rápida e profunda) acha com o offset e o SHA-256 certos."""
import hashlib
import unittest

import amostras as A
import amostras_audio as AA
from test_carving import Memoria, varrer

from recuperacao import validar


def validador(nome, dados, off=0, tamanho_max=1 << 28):
    return validar.VALIDADORES[nome](validar.Janela(Memoria(dados)), off, len(dados) - off, {'tamanho_max': tamanho_max})


class Tipo:
    """Roteiro comum. A subclasse diz: NOME (do validador), TIPO/EXT, amostra(), cortes e o cabeçalho para o lixo."""
    NOME = TIPO = EXT = None
    CAB = b''

    def amostra(self):
        raise NotImplementedError

    def corte(self, arq, fins):
        """(onde cortar, tamanho parcial esperado)"""
        raise NotImplementedError

    def test_inteira_e_bom_com_tipo_extensao_e_grupo(self):
        arq, _ = self.amostra()
        r = validador(self.NOME, bytes(100) + arq + bytes(3000), 100)
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)))
        achados = [a for a in varrer(bytes(1024) + arq + bytes(3000))[0]]
        self.assertEqual([(a['tipo'], a['extensao'], a['grupo'], a['estado'], a['tamanho']) for a in achados],
                         [(self.TIPO, self.EXT, 'audio', 'bom', len(arq))])

    def test_cortado_num_ponto_interno_e_parcial_com_o_trecho_valido(self):
        arq, fins = self.amostra()
        ponto, esperado = self.corte(arq, fins)
        r = validador(self.NOME, arq[:ponto])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', esperado))

    def test_cabecalho_com_lixo_ou_zeros_nao_e_achado(self):
        for semente in range(40):
            self.assertIsNone(validador(self.NOME, self.CAB + A.aleatorio(6000, semente)), semente)
        self.assertIsNone(validador(self.NOME, self.CAB + bytes(6000)))
        self.assertEqual([a for a in varrer(bytes(1024) + self.CAB + bytes(6000))[0] if a['tipo'] == self.TIPO], [])
        self.assertEqual([a for a in varrer(A.aleatorio(1024, 5) + self.CAB + A.aleatorio(6000, 6))[0]
                          if a['tipo'] == self.TIPO], [])

    def test_varredura_rapida_e_profunda_no_meio_de_lixo(self):
        arq, _ = self.amostra()
        sha = hashlib.sha256(arq).hexdigest()
        for modo, antes in (('rapida', 2048), ('profunda', 2048), ('profunda', 2049)):
            img = A.aleatorio(antes, 11) + arq + A.aleatorio(5000, 12)
            achados = [a for a in varrer(img, modo)[0] if a['tipo'] == self.TIPO]
            self.assertEqual([(a['offset'], a['tamanho'], a['estado']) for a in achados],
                             [(antes, len(arq), 'bom')], (modo, antes))
            a = achados[0]
            self.assertEqual(hashlib.sha256(img[a['offset']:a['offset'] + a['tamanho']]).hexdigest(), sha)


class Mp3SemId3(Tipo, unittest.TestCase):
    NOME, TIPO, EXT, CAB = 'mp3_sem_id3', 'MP3', 'mp3', b'\xff\xfb\x90\x00'

    def amostra(self):
        return AA.mp3_sem_id3(20)

    def corte(self, arq, fins):
        return fins[14] + 200, fins[14]

    def test_tag_do_id3v1_entra_no_tamanho(self):
        arq, fins = AA.mp3_sem_id3(20, tag=True)
        r = validador(self.NOME, arq + bytes(2000))
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)))
        self.assertEqual(len(arq), fins[-1] + 128)

    def test_onze_quadros_nao_bastam_e_doze_bastam(self):
        self.assertIsNone(validador(self.NOME, AA.mp3_sem_id3(11)[0] + bytes(2000)))
        self.assertIsNotNone(validador(self.NOME, AA.mp3_sem_id3(12)[0] + bytes(2000)))

    def test_as_quatro_sincronias_valem_e_a_mudanca_de_parametro_encerra_a_cadeia(self):
        for cab in (b'\xff\xfa\x90\x00', b'\xff\xf3\x90\x00', b'\xff\xf2\x90\x00'):
            arq, _ = AA.mp3_sem_id3(15, cab=cab)
            r = validador(self.NOME, arq + bytes(2000))
            self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)), cab)
        a, fa = AA.mp3_sem_id3(14)
        b, _ = AA.mp3_sem_id3(5, cab=b'\xff\xfb\x94\x00')               # 48 kHz: outra taxa de amostragem
        r = validador(self.NOME, a + b)
        self.assertEqual(r['tamanho'], len(a))


class AacAdts(Tipo, unittest.TestCase):
    NOME, TIPO, EXT, CAB = 'aac_adts', 'AAC', 'aac', bytes.fromhex('fff150801c1ffc')

    def amostra(self):
        return AA.aac_adts(15)

    def corte(self, arq, fins):
        return fins[11] + 50, fins[11]

    def test_as_quatro_sincronias_valem(self):
        for kw in ({}, {'id_mpeg2': True}, {'crc': True}, {'id_mpeg2': True, 'crc': True}):
            arq, _ = AA.aac_adts(12, **kw)
            r = validador(self.NOME, arq + bytes(2000))
            self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)), kw)

    def test_nove_quadros_nao_bastam_e_dez_bastam(self):
        self.assertIsNone(validador(self.NOME, AA.aac_adts(9)[0] + bytes(2000)))
        self.assertIsNotNone(validador(self.NOME, AA.aac_adts(10)[0] + bytes(2000)))

    def test_mudar_o_numero_de_canais_encerra_a_cadeia(self):
        a, _ = AA.aac_adts(11, canais=2)
        b, _ = AA.aac_adts(5, canais=1)
        r = validador(self.NOME, a + b)
        self.assertEqual(r['tamanho'], len(a))

    def test_nao_rouba_o_mp3_nem_o_mp3_rouba_o_aac(self):
        mp3, _ = AA.mp3_sem_id3(20)
        aac, _ = AA.aac_adts(15)
        self.assertIsNone(validador('aac_adts', mp3 + bytes(2000)))
        self.assertIsNone(validador('mp3_sem_id3', aac + bytes(2000)))
        vao = 1024 - (1024 + len(mp3)) % 512                       # o AAC começa em início de setor (modo rápida)
        img = A.aleatorio(1024, 3) + mp3 + A.aleatorio(vao, 4) + aac + A.aleatorio(1024, 5)
        for modo in ('rapida', 'profunda'):
            achados = varrer(img, modo)[0]
            self.assertEqual([(a['tipo'], a['offset'], a['tamanho'], a['estado']) for a in achados],
                             [('MP3', 1024, len(mp3), 'bom'), ('AAC', 1024 + len(mp3) + vao, len(aac), 'bom')], modo)


class Amr(Tipo, unittest.TestCase):
    NOME, TIPO, EXT, CAB = 'amr', 'AMR', 'amr', b'#!AMR\n'

    def amostra(self):
        return AA.amr(40)

    def corte(self, arq, fins):
        return fins[20] + 3, fins[20]

    def test_amr_wb_tem_tipo_e_extensao_proprios(self):
        arq, fins = AA.amr(40, wb=True)
        img = bytes(1024) + arq + bytes(3000)
        self.assertEqual([(a['tipo'], a['extensao'], a['grupo'], a['estado'], a['tamanho']) for a in varrer(img)[0]],
                         [('AMR-WB', 'awb', 'audio', 'bom', len(arq))])
        r = validador('amr', arq[:fins[20] + 3])
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fins[20]))

    def test_wb_lixo_e_zeros_nao_sao_achado(self):
        for semente in range(40):
            self.assertIsNone(validador('amr', b'#!AMR-WB\n' + A.aleatorio(6000, semente)), semente)
        self.assertIsNone(validador('amr', b'#!AMR-WB\n' + bytes(6000)))

    def test_quadro_invalido_encerra_o_arquivo_e_poucos_quadros_nao_valem(self):
        arq, fins = AA.amr(30)
        r = validador('amr', arq + bytes([0x44 | 0x80]) + bytes(2000))        # bit de enchimento ligado: não é quadro
        self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)))
        self.assertIsNone(validador('amr', AA.amr(4)[0] + bytes(2000)))
        self.assertIsNotNone(validador('amr', AA.amr(5)[0] + bytes(2000)))


class Aiff(Tipo, unittest.TestCase):
    NOME, TIPO, EXT = 'aiff', 'AIFF', 'aiff'
    CAB = bytes.fromhex('464f524d00002000') + b'AIFF'

    def amostra(self):
        return AA.aiff()

    def corte(self, arq, fins):
        ponto = fins[-2] + 500                                  # no miolo do SSND: os dados até ali valem
        return ponto, ponto

    def test_aifc_tem_tipo_e_extensao_proprios_e_corte_no_comm_nao_e_achado(self):
        arq, fins = AA.aiff(aifc=True)
        img = bytes(1024) + arq + bytes(3000)
        self.assertEqual([(a['tipo'], a['extensao'], a['estado'], a['tamanho']) for a in varrer(img)[0]],
                         [('AIFC', 'aifc', 'bom', len(arq))])
        self.assertIsNone(validador('aiff', arq[:fins[-3] + 12]))     # cortado dentro do COMM: sem os canais, não prova nada
        r = validador('aiff', arq[:fins[-2] + 4])                      # cortado logo depois do COMM, antes do SSND
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fins[-2]))

    def test_sem_comm_valido_ou_com_tamanho_de_pedaco_absurdo_nao_e_achado(self):
        arq, _ = AA.aiff()
        sem_comm = arq.replace(b'COMM', b'JUNK')
        self.assertIsNone(validador('aiff', sem_comm + bytes(3000)))
        ruim = bytearray(arq)
        ruim[12 + 12 + 4:12 + 12 + 8] = bytes.fromhex('7fffffff')   # tamanho do primeiro pedaço maior que o FORM
        self.assertIsNone(validador('aiff', bytes(ruim) + bytes(3000)))

    def test_form_declarando_mais_do_que_existe_e_pedaco_ruim_no_meio_e_parcial(self):
        arq, fins = AA.aiff()
        ruim = bytearray(arq)
        ruim[fins[1]:fins[1] + 4] = bytes.fromhex('00010203')   # o SSND perde o nome
        r = validador('aiff', bytes(ruim) + bytes(3000))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fins[1]))


class Midi(Tipo, unittest.TestCase):
    NOME, TIPO, EXT = 'midi', 'MIDI', 'mid'
    CAB = bytes.fromhex('4d54686400000006' '0001' '0003' '01e0')

    def amostra(self):
        return AA.midi(3)

    def corte(self, arq, fins):
        return fins[1] + 20, fins[1]

    def test_formato_0_com_uma_trilha_e_formato_2(self):
        for formato, n in ((0, 1), (2, 3)):
            arq, _ = AA.midi(n, formato)
            r = validador('midi', arq + bytes(2000))
            self.assertEqual((r['estado'], r['tamanho']), ('bom', len(arq)), formato)

    def test_cortado_na_primeira_trilha_nao_e_achado_e_o_cabecalho_sozinho_tambem_nao(self):
        arq, fins = AA.midi(3)
        self.assertIsNone(validador('midi', arq[:fins[0] - 40]))
        self.assertIsNone(validador('midi', arq[:14] + bytes(3000)))

    def test_trilha_sem_fim_de_trilha_ou_com_cabecalho_errado_encerra_ali(self):
        arq, fins = AA.midi(3)
        sem_fim = bytearray(arq)
        sem_fim[fins[1] - 1] = 1                                  # a segunda trilha não termina em FF 2F 00
        r = validador('midi', bytes(sem_fim) + bytes(2000))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fins[0]))
        sem_mtrk = arq[:fins[0]] + b'MTrx' + arq[fins[0] + 4:]
        r = validador('midi', sem_mtrk + bytes(2000))
        self.assertEqual((r['estado'], r['tamanho']), ('parcial', fins[0]))

    def test_cabecalho_incoerente_nao_e_achado(self):
        arq, _ = AA.midi(1, 0)
        self.assertIsNone(validador('midi', arq[:8] + bytes.fromhex('0003') + arq[10:]))     # formato 3 não existe
        self.assertIsNone(validador('midi', arq[:10] + bytes(2) + arq[12:]))                 # zero trilhas
        self.assertIsNone(validador('midi', arq[:12] + bytes(2) + arq[14:]))   # divisão zero
        self.assertIsNone(validador('midi', arq[:10] + bytes.fromhex('0002') + arq[12:]))   # formato 0 com 2 trilhas


if __name__ == '__main__':
    unittest.main()
