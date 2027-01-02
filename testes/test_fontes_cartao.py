# -*- coding: utf-8 -*-
"""Cartão de memória: reconhece o cartão e o leitor, avisa o que fazer (e não o aviso de SSD) e avisa do pedido de formatar.
Provedores falsos e árvore /sys falsa; nada abre disco de verdade."""
import os
import unittest

import auxiliar
from auxiliar import CasoComPasta

from recuperacao import fontes


def _windows(modelo, volumes=(), indice=3, tamanho=32000000000):
    bruto = {'Discos': [{'Index': indice, 'Model': modelo, 'Size': tamanho, 'MediaType': 'Removable Media',
                         'InterfaceType': 'USB', 'BytesPerSector': 512}],
             'Fisicos': [], 'Opticos': [], 'Sistema': 0, 'SistemaLetra': 'C:', 'Volumes': list(volumes)}
    return fontes.listar(lambda: fontes.montar_windows(bruto))[0]


class TestReconhecerWindows(unittest.TestCase):
    def test_leitores_e_cartoes_viram_cartao_com_aviso(self):
        for modelo in ('Realtek PCIE CardReader', 'Generic STORAGE DEVICE', 'Generic- SD/MMC', 'Multi-Card Reader',
                       'USB Card Reader', 'Generic STORAGE DEVICE USB Device'):
            f = _windows(modelo)
            self.assertEqual(f['tipo'], 'cartao', modelo)
            self.assertEqual(f['avisos'], [fontes.AVISO_CARTAO], modelo)
            self.assertNotIn(fontes.AVISO_TRIM, f['avisos'])

    def test_pendrive_comum_continua_usb_com_trim(self):
        for modelo in ('SanDisk Cruzer', 'Kingston DataTraveler 3.0 USB Device', 'USB Mass Storage Device'):
            f = _windows(modelo)
            self.assertEqual(f['tipo'], 'usb', modelo)
            self.assertEqual(f['avisos'], [fontes.AVISO_TRIM], modelo)

    def test_texto_do_aviso(self):
        self.assertEqual(fontes.AVISO_CARTAO, 'Não use nem formate o cartão. O mais seguro é copiar o cartão inteiro '
                                              'primeiro e procurar na cópia.')

    def test_volume_raw_ganha_o_aviso_de_formatar(self):
        raw = {'Disco': 3, 'Letra': 'F:', 'Rotulo': '', 'Fs': '', 'Tamanho': 32000000000, 'Livre': 0}
        f = _windows('Generic- SD/MMC', [raw])
        self.assertEqual(f['avisos'], [fontes.AVISO_CARTAO, fontes.AVISO_CARTAO_RAW])
        self.assertEqual(fontes.AVISO_CARTAO_RAW, 'O Windows vai pedir para formatar este cartão. Não aceite: '
                                                  'formatar pode apagar o que dá para recuperar.')

    def test_volume_com_sistema_de_arquivos_nao_tem_o_aviso(self):
        bom = {'Disco': 3, 'Letra': 'F:', 'Rotulo': 'FOTOS', 'Fs': 'FAT32', 'Tamanho': 32000000000, 'Livre': 5}
        self.assertEqual(_windows('Generic- SD/MMC', [bom])['avisos'], [fontes.AVISO_CARTAO])


class TestReconhecerLinux(CasoComPasta):
    def disco(self, nome, setores, removivel='1', modelo='Modelo X', vendor='ATA'):
        base = os.path.join(self.sys, nome)
        os.makedirs(os.path.join(base, 'queue'))
        os.makedirs(os.path.join(base, 'device'))
        for rel, v in (('size', str(setores)), ('removable', removivel), ('queue/rotational', '0'),
                       ('queue/logical_block_size', '512'), ('device/model', modelo), ('device/vendor', vendor)):
            with open(os.path.join(base, rel), 'w') as f:
                f.write(v + '\n')

    def test_leitor_removivel_vira_cartao_e_pendrive_continua_usb(self):
        self.sys = os.path.join(self.pasta, 'sys-block')
        os.makedirs(self.sys)
        self.disco('sdb', 62333952, modelo='STORAGE DEVICE', vendor='Generic')
        self.disco('sdc', 62333952, modelo='Multi-Card', vendor='Generic')
        self.disco('sdd', 15564800, modelo='Cruzer Blade', vendor='SanDisk')
        self.disco('sde', 976773168, removivel='0', modelo='STORAGE DEVICE', vendor='Generic')   # fixo: não é leitor
        mounts = os.path.join(self.pasta, 'mounts')
        open(mounts, 'w').close()
        r = {x['id']: x for x in fontes.listar(lambda: fontes.provedor_linux(self.sys, mounts, '/dev'))}
        self.assertEqual([r[i]['tipo'] for i in ('sdb', 'sdc', 'sdd')], ['cartao', 'cartao', 'usb'])
        self.assertEqual(r['sdb']['avisos'], [fontes.AVISO_CARTAO])
        self.assertEqual(r['sdd']['avisos'], [fontes.AVISO_TRIM])
        self.assertNotEqual(r['sde']['tipo'], 'cartao')


if __name__ == '__main__':
    unittest.main()
