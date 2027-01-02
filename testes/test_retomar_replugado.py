# -*- coding: utf-8 -*-
"""Retomar depois que o cartão voltou com OUTRO número de disco: acha o mesmo cartão pela série (mais tamanho e modelo).
Fontes e impressões falsas; nenhum disco, nenhum banco real, nenhum log real."""
import auxiliar  # noqa: F401
import os
import re
import unittest
from unittest import mock

from auxiliar import CasoComPasta

from recuperacao import identidade, logjob, unidade
from recuperacao.executor import Executor, ErroAcao
from recuperacao.jobs import JobStore

GB = 1 << 30
ANTIGO = '\\\\.\\PhysicalDrive3'
NOVO = '\\\\.\\PhysicalDrive4'
DESTINO_DISCO = '\\\\.\\PhysicalDrive1'


def imp(serie='fat32:aabbccdd', tamanho=32 * GB, descritor='SanDisk|Ultra|123'):
    return {'tamanho': tamanho, 'tipo': 'dispositivo', 'ids': {'descritor': descritor, 'serie': serie}}


def fonte(n, removivel=True, sistema=False, tipo='cartao'):
    return {'id': 'disco-%d' % n, 'caminho': '\\\\.\\PhysicalDrive%d' % n, 'removivel': removivel, 'sistema': sistema,
            'tipo': tipo, 'volumes': []}


class MapaFalso:
    """Disco do destino = 1; PhysicalDriveN = disco N."""
    def discos_da_origem(self, origem):
        m = re.fullmatch(r'\\\\\.\\PhysicalDrive(\d+)', origem)
        return {m.group(1)} if m else None

    def discos_do_destino(self, destino):
        return {'1'}


class Tipo:
    def __init__(self):
        self.origens = []

    def executar(self, job, ctrl):
        self.origens.append(job['origem'])
        return 'concluido'


class TestRetomarReplugado(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.store = JobStore(os.path.join(self.dados, 'jobs.db'))
        self.addCleanup(self.store.fechar)
        self.tipo = Tipo()
        self.discos = {}                       # caminho -> impressão do que está conectado agora
        self.fontes = []
        self.ex = Executor(self.store, {'imagem': self.tipo}, fontes_atuais=lambda: self.fontes)
        self.ex.iniciar()
        self.addCleanup(self.ex.encerrar, 5.0)
        for alvo, valor in (('recuperacao.logjob.pasta', lambda: os.path.join(self.dados, 'logs')),
                            ('recuperacao.identidade.impressao', lambda c: self.discos.get(c)),
                            ('recuperacao.unidade.MAPA', MapaFalso())):
            p = mock.patch(alvo, valor)
            p.start()
            self.addCleanup(p.stop)
        self.destino = os.path.join(self.trabalho, 'cartao.img')

    def job_pausado(self, guardada=None):
        j = self.store.criar('imagem', ANTIGO, self.destino, {'impressao_origem': guardada or imp()})
        self.assertTrue(self.store.transicao(j['id'], ('na_fila',), 'pausado', mensagem='Cartão desconectado.'))
        return j['id']

    def conectar(self, **discos):
        """conectar(**{'4': imp(), ...}) -> disco N conectado com essa impressão (e na lista de fontes)."""
        self.discos, self.fontes = {}, []
        for n, i in discos.items():
            self.discos['\\\\.\\PhysicalDrive' + n] = i
            self.fontes.append(fonte(int(n)))

    def recusa(self, job_id, trecho='Não reconheci o cartão'):
        with self.assertRaises(ErroAcao) as c:
            self.ex.retomar(job_id)
        self.assertIn(trecho, c.exception.mensagem)
        job = self.store.obter(job_id)
        self.assertEqual((job['estado'], job['origem']), ('pausado', ANTIGO))
        self.assertEqual(self.tipo.origens, [])

    def test_mesmo_cartao_em_outro_numero_retoma_nele_e_registra_a_troca(self):
        job_id = self.job_pausado()
        self.conectar(**{'4': imp(), '1': imp(serie='ntfs:0011223344556677', tamanho=500 * GB, descritor='WD|HD|9')})
        self.ex.retomar(job_id)
        job = self.store.obter(job_id)
        self.assertEqual(job['origem'], NOVO)
        from auxiliar import esperar
        esperar(lambda: self.store.obter(job_id)['estado'] == 'concluido', 10, 0.02, 'job')
        self.assertEqual(self.tipo.origens, [NOVO])
        eventos = ' '.join(e['texto'] for e in self.store.eventos(job_id))
        self.assertIn(ANTIGO, eventos)
        self.assertIn(NOVO, eventos)
        with open(logjob.caminho(job_id), encoding='utf-8') as f:
            log = f.read()
        self.assertIn('de %s para %s' % (ANTIGO, NOVO), log)

    def test_mesmo_caminho_continua_sem_trocar(self):
        job_id = self.job_pausado()
        self.conectar(**{'3': imp(), '4': imp(serie='fat32:11111111')})
        self.ex.retomar(job_id)
        self.assertEqual(self.store.obter(job_id)['origem'], ANTIGO)

    def test_serie_vazia_na_guardada_nao_troca(self):
        job_id = self.job_pausado(imp(serie=''))
        self.conectar(**{'4': imp(serie='')})
        self.recusa(job_id)

    def test_serie_ausente_na_guardada_nao_troca(self):
        job_id = self.job_pausado(imp(serie=None))
        self.conectar(**{'4': imp(serie=None)})
        self.recusa(job_id)

    def test_dois_discos_com_a_mesma_serie_nao_escolhe(self):
        job_id = self.job_pausado()
        self.conectar(**{'4': imp(), '5': imp()})
        self.recusa(job_id)

    def test_mesma_serie_com_tamanho_diferente_nao_troca(self):
        job_id = self.job_pausado()
        self.conectar(**{'4': imp(tamanho=64 * GB)})
        self.recusa(job_id)

    def test_serie_igual_em_disco_de_outro_modelo_nao_troca(self):
        job_id = self.job_pausado()
        self.conectar(**{'4': imp(descritor='Kingston|Canvas|77')})
        self.recusa(job_id)

    def test_sem_nenhum_candidato_nao_troca(self):
        job_id = self.job_pausado()
        self.conectar()
        self.recusa(job_id)

    def test_nunca_troca_para_o_disco_do_destino(self):
        job_id = self.job_pausado()
        self.conectar(**{'1': imp()})                 # a mesma série, mas é o disco onde a cópia é gravada
        self.recusa(job_id)

    def test_disco_do_sistema_e_nao_removivel_ficam_fora(self):
        job_id = self.job_pausado()
        self.conectar(**{'4': imp(), '6': imp(serie='fat32:99999999')})
        self.fontes[0]['sistema'] = True
        self.recusa(job_id)
        self.fontes[0]['sistema'] = False
        self.fontes[0]['removivel'] = False
        self.recusa(job_id)

    def test_falha_ao_listar_os_discos_nao_troca(self):
        job_id = self.job_pausado()
        self.conectar(**{'4': imp()})

        def quebra():
            raise OSError('sem powershell')
        self.ex._fontes_atuais = quebra
        self.recusa(job_id)

    def test_so_a_origem_muda_o_destino_fica(self):
        job_id = self.job_pausado()
        self.conectar(**{'4': imp()})
        self.ex.retomar(job_id)
        self.assertEqual(self.store.obter(job_id)['destino'], self.destino)
    def test_serie_zerada_nao_identifica(self):
        for n, serie in enumerate(('mbr:00000000', 'fat32:00000000', 'ntfs:0000000000000000')):
            self.destino = os.path.join(self.trabalho, 'z%d.img' % n)
            job_id = self.job_pausado(imp(serie=serie))
            self.conectar(**{'4': imp(serie=serie)})
            self.recusa(job_id)

    def test_prefixo_de_serie_diferente_nao_troca(self):
        job_id = self.job_pausado(imp(serie='fat32:aabbccdd'))
        self.conectar(**{'4': imp(serie='mbr:aabbccdd')})
        self.recusa(job_id)

    def test_serie_de_hardware_diferente_nao_troca(self):
        job_id = self.job_pausado(imp(descritor='SanDisk|Ultra|123'))
        self.conectar(**{'4': imp(descritor='SanDisk|Ultra|999')})
        self.recusa(job_id)

    def test_serie_atual_ilegivel_no_caminho_antigo_nao_retoma_la(self):
        job_id = self.job_pausado()
        self.conectar(**{'3': imp(serie=None)})        # o caminho antigo agora não lê a série
        self.recusa(job_id)

    def test_serie_atual_ilegivel_no_antigo_mas_cartao_em_outro_caminho_troca(self):
        job_id = self.job_pausado()
        self.conectar(**{'3': imp(serie=None), '4': imp()})
        self.ex.retomar(job_id)
        self.assertEqual(self.store.obter(job_id)['origem'], NOVO)


if __name__ == '__main__':
    unittest.main()
