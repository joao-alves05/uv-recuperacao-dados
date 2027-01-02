# -*- coding: utf-8 -*-
"""Leitor de cartão vazio: aparece na lista com o motivo (`avisos_bloqueio`) em vez de sumir ou dar erro ao abrir.
Provedores falsos e árvore /sys falsa; nada abre disco de verdade."""
import os
import unittest

import auxiliar
from auxiliar import CasoComPasta

from recuperacao import fontes

SEM_CARTAO = ['Sem cartão no leitor. Coloque o cartão e toque em Atualizar.']


def _windows(*discos):
    bruto = {'Discos': list(discos), 'Fisicos': [], 'Opticos': [], 'Sistema': 0, 'SistemaLetra': 'C:', 'Volumes': []}
    return {x['id']: x for x in fontes.listar(lambda: fontes.montar_windows(bruto))}


class TestLeitorVazioWindows(unittest.TestCase):
    def test_leitor_sem_cartao_aparece_com_aviso(self):
        r = _windows({'Index': 3, 'Model': 'Generic- SD/MMC', 'Size': None, 'MediaType': 'Removable Media',
                      'InterfaceType': 'USB', 'BytesPerSector': 512})
        self.assertEqual(set(r), {'disco-3'})
        self.assertEqual(r['disco-3']['avisos_bloqueio'], SEM_CARTAO)
        self.assertEqual(r['disco-3']['tamanho'], 0)

    def test_tamanho_zero_tambem_conta(self):
        r = _windows({'Index': 4, 'Model': 'Pen', 'Size': 0, 'MediaType': 'Removable Media', 'InterfaceType': 'USB'})
        self.assertEqual(r['disco-4']['avisos_bloqueio'], SEM_CARTAO)

    def test_cartao_com_tamanho_nao_tem_aviso(self):
        r = _windows({'Index': 3, 'Model': 'Generic- SD/MMC', 'Size': 32000000000, 'MediaType': 'Removable Media',
                      'InterfaceType': 'USB'})
        self.assertNotIn('avisos_bloqueio', r['disco-3'])

    def test_disco_fixo_com_zero_bytes_nao_muda(self):
        r = _windows({'Index': 1, 'Model': 'Disco Interno', 'Size': 0, 'MediaType': 'Fixed hard disk media',
                      'InterfaceType': 'SCSI'})
        self.assertNotIn('avisos_bloqueio', r['disco-1'])


class TestLeitorVazioLinux(CasoComPasta):
    def disco(self, nome, setores, rotacional='1', removivel='0', modelo='Modelo X', vendor='ATA'):
        base = os.path.join(self.sys, nome)
        os.makedirs(os.path.join(base, 'queue'))
        os.makedirs(os.path.join(base, 'device'))
        for rel, v in (('size', str(setores)), ('removable', removivel), ('queue/rotational', rotacional),
                       ('queue/logical_block_size', '512'), ('device/model', modelo), ('device/vendor', vendor)):
            with open(os.path.join(base, rel), 'w') as f:
                f.write(v + '\n')

    def listar(self):
        mounts = os.path.join(self.pasta, 'mounts')
        with open(mounts, 'w') as f:
            f.write('/dev/sda2 / ext4 rw 0 0\n')
        return {x['id']: x for x in fontes.listar(lambda: fontes.provedor_linux(self.sys, mounts, '/dev'))}

    def setUp(self):
        super().setUp()
        self.sys = os.path.join(self.pasta, 'sys-block')
        os.makedirs(self.sys)

    def test_removivel_vazio_aparece_com_aviso(self):
        self.disco('sde', 0, removivel='1')
        r = self.listar()
        self.assertEqual(r['sde']['avisos_bloqueio'], SEM_CARTAO)
        self.assertTrue(r['sde']['removivel'])

    def test_fixo_com_zero_continua_sumindo(self):
        self.disco('sdf', 0, removivel='0')
        self.assertNotIn('sdf', self.listar())

    def test_removivel_com_tamanho_nao_tem_aviso(self):
        self.disco('sdg', 15564800, removivel='1')
        self.assertNotIn('avisos_bloqueio', self.listar()['sdg'])


if __name__ == '__main__':
    unittest.main()
