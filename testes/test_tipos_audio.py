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


if __name__ == '__main__':
    unittest.main()
