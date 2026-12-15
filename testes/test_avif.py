# -*- coding: utf-8 -*-
"""AVIF: caixas ISO reconhecidas pelo gancho `marca_iso` (registrado na família imagem, consultado pelo validador `iso`).

Inteiro sai bom; cortado sai parcial; ftyp seguido de lixo ou de zeros não vira achado; varrer acha no offset e com o
SHA-256 certos nos dois modos; HEIC e MP4 continuam saindo como antes."""
import hashlib
import struct
import unittest

import amostras as A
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


def caixa(tipo, corpo):
    return struct.pack('>I', 8 + len(corpo)) + tipo + corpo


def ftyp(marca, compat=(b'mif1', b'miaf')):
    return caixa(b'ftyp', marca + bytes(4) + b''.join(compat))


def avif(marca=b'avif', compat=(b'avif', b'mif1', b'miaf'), com_meta=True, semente=1):
    meta = caixa(b'meta', bytes(4) + A.aleatorio(300, semente)) if com_meta else b''
    return ftyp(marca, compat) + meta + caixa(b'mdat', A.aleatorio(3000, semente + 1))


class TestAvif(unittest.TestCase):
    def amostras(self):
        return [avif(), avif(b'avis', (b'avis', b'msf1')), avif(b'mif1', (b'mif1', b'avif', b'miaf'), semente=5)]

    def test_inteiro_sai_bom_com_tipo_extensao_e_grupo(self):
        for a in self.amostras():
            for modo in ('rapida', 'profunda'):
                r = varrer(a, modo)
                self.assertEqual(len(r), 1, (modo, r))
                self.assertEqual((r[0]['tipo'], r[0]['extensao'], r[0]['grupo']), ('AVIF', 'avif', 'foto'))
                self.assertEqual((r[0]['estado'], r[0]['tamanho'], r[0]['offset']), ('bom', len(a), 0))

    def test_cortado_sai_parcial(self):
        for a in self.amostras():
            c = len(a) - 1500
            r = varrer(a[:c], 'profunda')
            self.assertEqual(len(r), 1, r)
            self.assertEqual((r[0]['tipo'], r[0]['estado']), ('AVIF', 'parcial'))
            self.assertLessEqual(r[0]['tamanho'], c)

    def test_sem_a_caixa_meta_sai_parcial(self):
        r = varrer(avif(com_meta=False) + bytes(4000))
        self.assertEqual((r[0]['tipo'], r[0]['estado']), ('AVIF', 'parcial'))

    def test_ftyp_com_lixo_ou_zeros_nao_vira_achado(self):
        cab = ftyp(b'avif', (b'avif', b'mif1', b'miaf'))
        for resto in (A.aleatorio(4000, 77), bytes(4000)):
            for modo in ('rapida', 'profunda'):
                self.assertEqual([x for x in varrer(cab + resto, modo) if x['tipo'] in ('AVIF', 'MP4', 'HEIC')], [])

    def test_varredura_acha_no_offset_e_com_o_sha_certos(self):
        for a in self.amostras():
            for modo in ('rapida', 'profunda'):
                antes = 512 * 5
                img = A.aleatorio(antes, 3) + a + A.aleatorio(3000, 4)
                r = [x for x in varrer(img, modo) if x['tipo'] == 'AVIF']
                self.assertEqual(len(r), 1, (modo, r))
                self.assertEqual((r[0]['offset'], r[0]['estado']), (antes, 'bom'))
                seu = img[antes:antes + r[0]['tamanho']]
                self.assertEqual(hashlib.sha256(seu).hexdigest(), hashlib.sha256(a).hexdigest())

    def test_heic_e_mp4_continuam_como_antes(self):
        r = varrer(avif(b'heic', (b'mif1', b'heic')) + bytes(3000))
        self.assertEqual((r[0]['tipo'], r[0]['estado']), ('HEIC', 'bom'))
        r = varrer(avif(b'mif1', (b'mif1', b'miaf')) + bytes(3000))
        self.assertEqual((r[0]['tipo'], r[0]['estado']), ('HEIC', 'bom'))
        self.assertEqual(varrer(A.mp4() + bytes(3000))[0]['tipo'], 'MP4')


if __name__ == '__main__':
    unittest.main()
