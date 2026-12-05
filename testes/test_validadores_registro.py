# -*- coding: utf-8 -*-
"""O registro dos validadores e a pasta de assinaturas: cada linha aponta para um validador registrado, os nomes dos
arquivos são famílias, e nada se repete."""
import json
import os
import unittest

import auxiliar
from auxiliar import CasoComPasta

from recuperacao import carving, validar
from recuperacao.validadores import FAMILIAS, REGISTRO
from recuperacao.validadores._registro import validador

PASTA = os.path.join(auxiliar.RAIZ, 'recuperacao', 'assinaturas')


def linha(**c):
    return dict({'tipo': 'X', 'grupo': 'outro', 'extensao': 'x', 'cabecalho': '5858', 'rodape': '59',
                 'tamanho_max': 10}, **c)


class TestRegistro(unittest.TestCase):
    def test_toda_linha_aponta_para_um_validador_registrado(self):
        total = 0
        for nome in os.listdir(PASTA):
            with open(os.path.join(PASTA, nome), encoding='utf-8') as f:
                for l in json.load(f)['assinaturas']:
                    total += 1
                    self.assertIn(l.get('validar') or 'generico', REGISTRO, '%s: %s' % (nome, l['tipo']))
        self.assertGreaterEqual(total, 28)

    def test_nomes_dos_json_sao_familias_e_nao_falta_nenhuma(self):
        self.assertEqual(sorted(os.listdir(PASTA)), sorted(f + '.json' for f in FAMILIAS))
        self.assertEqual(len(set(FAMILIAS)), len(FAMILIAS))

    def test_sem_assinatura_duplicada(self):
        chaves = [(a['tipo'], a['cabecalho'].upper(), a.get('cabecalho_offset', 0), a.get('forma'))
                  for a in carving.carregar().assinaturas]
        self.assertEqual(len(chaves), len(set(chaves)))

    def test_nome_de_validador_repetido_e_recusado(self):
        antes = dict(REGISTRO)
        with self.assertRaises(ValueError):
            validador('jpg')(lambda j, off, limite, a: None)
        self.assertEqual(REGISTRO, antes)

    def test_fachada_e_o_proprio_registro(self):
        self.assertIs(validar.VALIDADORES, REGISTRO)
        for nome, f in (('jpg', validar.jpg), ('zip', validar.zip_), ('7z', validar.sete_z), ('riff', validar.riff),
                        ('generico', validar.generico)):
            self.assertIs(REGISTRO[nome], f)


class TestPastaDeAssinaturas(CasoComPasta):
    def escreve(self, nome, *linhas):
        with open(os.path.join(self.pasta, nome), 'w', encoding='utf-8') as f:
            json.dump({'assinaturas': list(linhas)}, f)

    def test_pasta_le_na_ordem_das_familias_e_aceita_nota(self):
        self.escreve('video.json', linha(tipo='V', cabecalho='5659', nota='um texto'))
        self.escreve('imagem.json', linha(tipo='I', cabecalho='4949'))
        self.escreve('zzz.json', linha(tipo='Z', cabecalho='5A5A'))
        cat = carving.carregar(self.pasta)
        self.assertEqual([a['tipo'] for a in cat.assinaturas], ['I', 'V', 'Z'])
        self.assertEqual(cat.assinaturas[1]['nota'], 'um texto')
        self.assertEqual(cat.caminho, self.pasta)

    def test_nota_precisa_ser_texto(self):
        self.escreve('a.json', linha(nota=3))
        with self.assertRaises(carving.ErroAssinaturas):
            carving.carregar(self.pasta)

    def test_assinatura_repetida_entre_arquivos_e_recusada_com_os_dois_nomes(self):
        self.escreve('imagem.json', linha())
        self.escreve('video.json', linha())
        with self.assertRaises(carving.ErroAssinaturas) as e:
            carving.carregar(self.pasta)
        self.assertIn('imagem.json', str(e.exception))
        self.assertIn('video.json', str(e.exception))

    def test_mesmo_cabecalho_com_forma_diferente_nao_e_duplicata(self):
        self.escreve('video.json', linha(tipo='AVI', forma='AVI ', validar='riff'))
        self.escreve('audio.json', linha(tipo='WAV', forma='WAVE', validar='riff'))
        self.assertEqual(len(carving.carregar(self.pasta).assinaturas), 2)

    def test_teto_do_cabecalho_offset_e_65536(self):
        self.escreve('a.json', linha(cabecalho_offset=65536))
        self.assertEqual(carving.carregar(self.pasta).assinaturas[0]['cabecalho_offset'], 65536)
        self.escreve('a.json', linha(cabecalho_offset=65537))
        with self.assertRaises(carving.ErroAssinaturas):
            carving.carregar(self.pasta)

    def test_pasta_inexistente_e_json_ruim_dao_erro_claro(self):
        with self.assertRaises(carving.ErroAssinaturas):
            carving.carregar(os.path.join(self.pasta, 'nao-existe'))
        with open(os.path.join(self.pasta, 'imagem.json'), 'w') as f:
            f.write('{')
        with self.assertRaises(carving.ErroAssinaturas):
            carving.carregar(self.pasta)


if __name__ == '__main__':
    unittest.main()
