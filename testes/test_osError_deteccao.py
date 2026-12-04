# -*- coding: utf-8 -*-
"""M7a: falha de LEITURA ao reconhecer o sistema de arquivos não vira "não reconheci" em silêncio (tabela de partições,
uma partição, âncora do UDF). Falha de leitura = aviso + lista incompleta; "nenhum formato bate" = a frase de sempre."""
import os
import unittest
from unittest import mock

import auxiliar  # noqa: F401  (ajusta o sys.path)
import imagens_sa as im
import imagens_udf as iu
from test_sa_fat import conteudo
from test_varredura_sa import Base, disco_mbr

from recuperacao import arquivos_sa
from recuperacao import leitor as leitor_mod
from recuperacao import sa
from recuperacao.sa import ErroLeitura

S = 2048


class Mem:
    def __init__(self, d):
        self.d, self.tamanho, self.ruins, self.falhas = d, len(d), [], []

    def ler(self, off, n):
        for ini, fim in self.falhas:
            if off < fim and off + n > ini:
                raise OSError('setor ilegível de mentira')
        return bytes(self.d[off:off + n])


def com_falha(caso, faixas):
    original = leitor_mod.LeitorPosix._bruto

    def falho(self_, offset, n):
        if any(offset < fim and offset + n > ini for ini, fim in faixas):
            raise OSError('setor ruim de mentira')
        return original(self_, offset, n)
    p = mock.patch.object(leitor_mod.LeitorPosix, '_bruto', falho)
    p.start()
    caso.addCleanup(p.stop)


class TestDeteccao(Base):
    def disco(self):
        partes = []
        for i in (1, 2):
            fat = im.FatImg('FAT32')
            fat.add('/', 'arq%d.bin' % i, conteudo(1500, i))
            partes.append((0x0C, fat.gravar(os.path.join(self.trabalho, 'p%d.img' % i))))
        return disco_mbr(self.trabalho, partes)

    def esperar_fim(self, job_id):
        return self.esperar_estado(job_id, 'concluido')

    # (A) tabela de partições ilegível
    def test_a_tabela_ilegivel_vira_aviso_e_nao_volume_unico_em_silencio(self):
        disco, _ = self.disco()
        com_falha(self, [(0, 512)])
        with leitor_mod.abrir(disco) as l:
            lista = arquivos_sa.volumes(l)
        self.assertEqual(len(lista), 0)
        texto = ' | '.join(lista.avisos)
        self.assertIn('Tabela de partições: erro de leitura', texto)
        self.assertIn('erro de leitura ao reconhecer o sistema de arquivos', texto)

    def test_a_no_job_o_erro_de_leitura_nao_e_a_frase_de_sem_sistema(self):
        disco, _ = self.disco()
        com_falha(self, [(0, 512)])
        job = self.varrer(disco, 'sistema')
        fim = self.esperar_estado(job['id'], 'falhou')
        self.assertIn('Erro de leitura ao reconhecer', fim['erro'])
        self.assertNotIn('Não reconheci nenhum', fim['erro'])

    # (B) 2 partições, a segunda com erro de leitura no reconhecimento
    def test_b_particao_2_ilegivel_aparece_no_aviso_e_o_prefixo_da_1_continua(self):
        disco, inicios = self.disco()
        com_falha(self, [(inicios[1], inicios[1] + 512)])
        job = self.varrer(disco, 'sistema')
        fim = self.esperar_fim(job['id'])
        self.assertEqual(sorted(self.por_caminho(job['id'])), ['/[Partição 1]/arq1.bin'])
        self.assertIn('ficou incompleta', fim['mensagem'])
        self.assertIn('Partição 2', fim['mensagem'])
        self.assertTrue(any('Partição 2' in t and 'erro de leitura' in t for t in self.eventos(job['id'])))

    # (C) âncora do UDF em setor ruim
    def test_c_ancora_udf_ilegivel_avisa_leitura_em_vez_de_nao_reconhecido(self):
        img = iu.disco_udf([iu.Sessao({'a.txt': b'a' * 300}, 0, alt_fim=999)], 1000)
        m = Mem(bytearray(img))
        m.falhas += [(256 * S, 257 * S), (999 * S, 1000 * S)]
        vol = sa.detectar(m)
        self.assertIsNotNone(vol)                              # o que sobra reconhece o UDF sem listar (outros.py)
        self.assertIn('AVISO', vol.limitacao)
        self.assertIn('erro de leitura', vol.limitacao)
        self.assertGreaterEqual(vol.ilegiveis, 1)

    def test_c_sem_nenhum_formato_e_com_leitura_falhando_levanta_erro_de_leitura(self):
        m = Mem(bytearray(300 * S))
        m.falhas.append((0, 512))
        with self.assertRaises(ErroLeitura):
            sa.detectar(m)

    # a frase de sempre
    def test_imagem_sem_sistema_de_arquivos_continua_com_a_frase_de_sempre(self):
        caminho = os.path.join(self.trabalho, 'zeros.img')
        with open(caminho, 'wb') as f:
            f.write(bytes(300 * S))
        self.assertIsNone(sa.detectar(Mem(bytearray(300 * S))))
        fim = self.esperar_estado(self.varrer(caminho, 'sistema')['id'], 'falhou')
        self.assertIn('Não reconheci nenhum sistema de arquivos', fim['erro'])


if __name__ == '__main__':
    unittest.main()
