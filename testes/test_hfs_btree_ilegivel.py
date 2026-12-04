# -*- coding: utf-8 -*-
"""HFS+: nó ilegível na B-tree de atributos (ou na de extents overflow) não vira "atributo não encontrado" em silêncio:
o volume conta em `ilegiveis` com o nó, o job sai incompleto e o arquivo afetado leva uma nota que diz a causa."""
import os
import zlib

from auxiliar import CasoComPasta

import imagens_hfs as ih
from test_hfs_decmpfs import attr_inline, cab_decmpfs, chave_attr
from test_ilegiveis_iso_udf import Mem
from test_sa_fat import conteudo
from test_varredura import BaseVarredura

from recuperacao import sa

NO = 1024
BLOCO_ATTR = 250
N_ARQ = 8


class ImagemAtributos:
    """Oito arquivos decmpfs tipo 3, pequenos, numa árvore de atributos de nós de 1 KiB (uma folha guarda 2 ou 3)."""

    def montar(self):
        f = ih.HfsImg()
        pasta = f.add_dir(2, 'Docs')
        self.conteudos, attrs = {}, []
        for k in range(N_ARQ):
            dados = conteudo(250, 40 + k)
            i = f.add_file(pasta, 'a%d.bin' % k, b'', comprimido=True)
            attrs.append((i, cab_decmpfs(3, len(dados)) + zlib.compress(dados)))
            self.conteudos['/Docs/a%d.bin' % k] = dados
        cam = f.gravar(os.path.join(self.trabalho, 'h.img'))
        arv = ih.arvore([(chave_attr(i), attr_inline(a)) for i, a in sorted(attrs)], 266, no=NO)
        self.n_nos = len(arv) // NO
        assert self.n_nos >= 4, self.n_nos                    # cabeçalho + pelo menos 3 folhas
        with open(cam, 'r+b') as fh:
            fh.seek(BLOCO_ATTR * ih.BS)
            fh.write(arv)
            for off in (1024, ih.TOTAL_BLOCOS * ih.BS - 1024):
                fh.seek(off + 352)
                fh.write(ih._fork(len(arv), [(BLOCO_ATTR, -(-len(arv) // ih.BS))]))
        self.no_ruim = 2                                       # a 2ª folha (a 1ª é o nó 1)
        self.ini_ruim = BLOCO_ATTR * ih.BS + self.no_ruim * NO
        return cam


NOTA_ILEGIVEL = 'pode estar na parte que não deu para ler'


class TestAtributosIlegiveis(ImagemAtributos, CasoComPasta):
    def varrer_com_falha(self, falhar=True):
        cam = self.montar()
        with open(cam, 'rb') as f:
            mem = Mem(f.read())
        if falhar:
            mem.falhas.append((self.ini_ruim, self.ini_ruim + NO))
        vol = sa.detectar(mem)
        self.assertIsNotNone(vol)
        return vol, {e.caminho: e for e in vol.varrer()}

    def test_no_ilegivel_conta_e_arquivos_depois_levam_a_nota(self):
        vol, r = self.varrer_com_falha()
        self.assertGreaterEqual(vol.ilegiveis, 1)
        self.assertTrue(any('árvore de atributos' in c and 'nó %d' % self.no_ruim in c for c in vol.ilegiveis_onde),
                        vol.ilegiveis_onde)
        bons = [e for e in r.values() if not e.eh_dir and e.estado == 'bom']
        ruins = [e for e in r.values() if not e.eh_dir and e.estado == 'ruim']
        self.assertTrue(bons and ruins, (len(bons), len(ruins)))     # os da 1ª folha seguem inteiros
        for e in ruins:
            self.assertIn(NOTA_ILEGIVEL, e.nota, e.caminho)
            self.assertNotIn('não encontrado', e.nota)
        self.assertIn('/Docs/a%d.bin' % (N_ARQ - 1), [e.caminho for e in ruins])     # o último arquivo vem depois do nó ruim

    def test_sem_falha_nada_muda(self):
        vol, r = self.varrer_com_falha(falhar=False)
        self.assertEqual((vol.ilegiveis, vol.ilegiveis_onde), (0, None))
        self.assertEqual({e.estado for e in r.values() if not e.eh_dir}, {'bom'})
        self.assertEqual(sorted(e.caminho for e in r.values() if not e.eh_dir), sorted(self.conteudos))


class TestJobComAtributosIlegiveis(ImagemAtributos, BaseVarredura):
    def test_job_sai_incompleto_com_o_aviso(self):
        from test_ilegiveis_iso_udf import com_setor_ruim
        self.trabalho = self.pasta
        cam = self.montar()
        com_setor_ruim(self, self.ini_ruim, self.ini_ruim + NO)
        fim = self.esperar_estado(self.varrer(cam, 'sistema')['id'], 'concluido')
        self.assertIn('ficou incompleta', fim['mensagem'])
        self.assertIn('árvore de atributos', fim['mensagem'])
        self.assertGreaterEqual(fim['setores_ruins'], 1)


if __name__ == '__main__':
    import unittest
    unittest.main()
