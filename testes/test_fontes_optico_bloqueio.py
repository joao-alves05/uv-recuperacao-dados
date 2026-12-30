# -*- coding: utf-8 -*-
"""CD/DVD que não pode ser lido: a lista de fontes traz `avisos_bloqueio` (frases para leigo) e o painel mostra. Nada abre disco de verdade."""
import os
import threading
import time
import unittest
from unittest import mock

import auxiliar

from recuperacao import fontes, leitor, servico


def _optico(i='optico-0'):
    return {'id': i, 'caminho': '\\\\.\\CdRom0', 'nome': 'Gravador DVD', 'tamanho': 0, 'tipo': 'optico', 'removivel': True,
            'setor': 2048, 'sistema': False, 'volumes': []}


def _disco():
    return {'id': 'disco-0', 'caminho': '\\\\.\\PhysicalDrive0', 'nome': 'HD', 'tamanho': 10 ** 9, 'tipo': 'hd',
            'removivel': False, 'setor': 512, 'sistema': False, 'volumes': []}


class LeitorFalso:
    def __init__(self, tamanho=4 * 1024 ** 3, falha_leitura=False):
        self.tamanho, self.falha, self.fechado = tamanho, falha_leitura, False

    def ler(self, offset, n):
        if self.falha:
            raise OSError('erro de dados')
        return b'\0' * n

    def fechar(self):
        self.fechado = True


def sonda(resultado):
    """Sonda injetada: devolve o leitor falso ou levanta o erro dado."""
    def abrir(caminho):
        if isinstance(resultado, Exception):
            raise resultado
        return resultado
    return abrir


def listar_com(abrir, **kw):
    lista = fontes.listar(lambda: [_disco(), _optico()])
    return fontes.Sonda(abrir, **kw).aplicar(lista, 0)


class TestBloqueioOptico(unittest.TestCase):
    def avisos(self, abrir):
        f = {x['id']: x for x in listar_com(abrir)}
        return f['optico-0'].get('avisos_bloqueio'), f

    def test_sem_disco(self):
        av, _ = self.avisos(sonda(LeitorFalso(tamanho=0)))
        self.assertEqual(av, ['Sem disco na unidade.'])

    def test_unidade_que_nao_mede_a_midia_conta_como_sem_disco(self):
        av, _ = self.avisos(sonda(leitor.ErroLeitor('Não consegui medir o disco (erro 21).')))
        self.assertEqual(av, ['Sem disco na unidade.'])

    def test_disco_ilegivel(self):
        av, _ = self.avisos(sonda(LeitorFalso(falha_leitura=True)))
        self.assertEqual(len(av), 1)
        self.assertIn('Não consegui ler o disco', av[0])
        self.assertIn('riscado', av[0])

    def test_sem_permissao(self):
        av, _ = self.avisos(sonda(leitor.ErroPermissao(leitor.MSG_ADMIN)))
        self.assertEqual(len(av), 1)
        self.assertIn('administrador', av[0])

    def test_unidade_ocupada_ou_removida(self):
        av, _ = self.avisos(sonda(OSError('x')))
        self.assertEqual(len(av), 1)
        self.assertTrue(av[0].endswith('.'))

    def test_le_normal_nao_traz_o_campo(self):
        l = LeitorFalso()
        av, f = self.avisos(sonda(l))
        self.assertIsNone(av)
        self.assertNotIn('avisos_bloqueio', f['optico-0'])
        self.assertTrue(l.fechado)

    def test_disco_comum_nao_e_sondado(self):
        chamados = []
        listar_com(lambda c: chamados.append(c) or LeitorFalso())
        self.assertEqual(chamados, ['\\\\.\\CdRom0'])

    def test_leitor_e_fechado_mesmo_com_falha(self):
        l = LeitorFalso(falha_leitura=True)
        self.avisos(sonda(l))
        self.assertTrue(l.fechado)

    def test_o_aviso_de_midia_continua(self):
        _, f = self.avisos(sonda(LeitorFalso(tamanho=0)))
        self.assertEqual(f['optico-0']['avisos'], [fontes.AVISO_OPTICO])

    def test_listar_sozinho_nunca_abre_disco(self):
        f = fontes.listar(lambda: [_optico()])
        self.assertNotIn('avisos_bloqueio', f[0])

    def test_nao_altera_a_lista_guardada(self):
        base = fontes.listar(lambda: [_optico()])
        fontes.Sonda(sonda(LeitorFalso(tamanho=0))).aplicar(base, 0)
        self.assertNotIn('avisos_bloqueio', base[0])


class TestSondaLentaECache(unittest.TestCase):
    def test_sonda_lenta_nao_segura_a_lista_e_avisa_que_nao_respondeu(self):
        parar = threading.Event()
        self.addCleanup(parar.set)

        class Lento(LeitorFalso):
            def ler(self, offset, n):
                parar.wait(10)
                return b'\0' * n
        t0 = time.monotonic()
        f = fontes.Sonda(sonda(Lento()), limite_s=0.3).aplicar(fontes.listar(lambda: [_optico()]), 0)
        self.assertLess(time.monotonic() - t0, 2)
        self.assertEqual(f[0]['avisos_bloqueio'], [fontes.Sonda.NAO_RESPONDEU])
        self.assertIn('não respondeu', fontes.Sonda.NAO_RESPONDEU)

    def test_limite_padrao_e_de_uns_3_segundos(self):
        self.assertTrue(2.5 <= fontes.Sonda(None).limite_s <= 3.5)

    def test_sonda_presa_nao_empilha_outra(self):
        parar = threading.Event()
        self.addCleanup(parar.set)
        chamadas = []

        def abrir(c):
            chamadas.append(c)
            parar.wait(10)
            return LeitorFalso()
        s = fontes.Sonda(abrir, limite_s=0.1, validade_s=1)
        lista = fontes.listar(lambda: [_optico()])
        s.aplicar(lista, 0)
        s.aplicar(lista, 5)                                  # cache vencido, mas a primeira ainda está presa
        self.assertEqual(len(chamadas), 1)

    def test_duas_chamadas_simultaneas_recebem_o_resultado_verdadeiro(self):
        """Unidade que só demora (menos que o limite): quem chega no meio da sonda espera o que falta, não leva "não respondeu"."""
        chamadas = []

        def abrir(c):
            chamadas.append(c)
            time.sleep(0.6)
            return LeitorFalso(tamanho=0)
        s = fontes.Sonda(abrir, limite_s=3.0)
        lista = fontes.listar(lambda: [_optico()])
        res = []
        t1 = threading.Thread(target=lambda: res.append(s.aplicar(lista, 0)))
        t1.start()
        time.sleep(0.2)
        t2 = threading.Thread(target=lambda: res.append(s.aplicar(lista, 0, novo=True)))
        t2.start()
        t1.join(10)
        t2.join(10)
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(len(res), 2)
        for r in res:
            self.assertEqual(r[0]['avisos_bloqueio'], ['Sem disco na unidade.'])

    def test_duas_chamadas_seguidas_sondam_uma_vez(self):
        n = []
        s = fontes.Sonda(lambda c: n.append(c) or LeitorFalso(tamanho=0))
        lista = fontes.listar(lambda: [_optico()])
        s.aplicar(lista, 0)
        r = s.aplicar(lista, 30)
        self.assertEqual(len(n), 1)
        self.assertEqual(r[0]['avisos_bloqueio'], ['Sem disco na unidade.'])

    def test_resultado_vence_e_novo_forca(self):
        n = []
        s = fontes.Sonda(lambda c: n.append(c) or LeitorFalso(), validade_s=100)
        lista = fontes.listar(lambda: [_optico()])
        s.aplicar(lista, 0)
        s.aplicar(lista, 50)
        self.assertEqual(len(n), 1)
        s.aplicar(lista, 60, novo=True)
        self.assertEqual(len(n), 2)
        s.aplicar(lista, 500)
        self.assertEqual(len(n), 3)

    def test_unidade_com_job_ativo_nao_e_sondada(self):
        n = []
        s = fontes.Sonda(lambda c: n.append(c) or LeitorFalso(tamanho=0))
        r = s.aplicar(fontes.listar(lambda: [_optico()]), 0, ocupadas={'\\\\.\\CdRom0'})
        self.assertEqual(n, [])
        self.assertNotIn('avisos_bloqueio', r[0])


class TestServico(auxiliar.CasoComPasta):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {'RECDADOS_DADOS': self.dados, 'RECDADOS_PORTA': str(auxiliar.porta_livre())})
        p.start()
        self.addCleanup(p.stop)

    def ctx(self, abrir):
        ctx = servico.Contexto(provedor_fontes=lambda: [_disco(), _optico()])
        ctx.sonda_optico = fontes.Sonda(abrir)
        self.addCleanup(ctx.store.fechar)
        return ctx

    def test_servico_sonda_fora_da_trava_e_uma_vez(self):
        n = []
        ctx = self.ctx(lambda c: n.append(c) or LeitorFalso(tamanho=0))
        a = ctx.fontes()
        b = ctx.fontes()
        self.assertEqual(len(n), 1)
        self.assertEqual({x['id']: x.get('avisos_bloqueio') for x in b}['optico-0'], ['Sem disco na unidade.'])
        self.assertEqual(a, b)

    def test_sonda_lenta_nao_trava_as_outras_chamadas(self):
        parar = threading.Event()
        self.addCleanup(parar.set)
        ctx = self.ctx(lambda c: (parar.wait(10), LeitorFalso())[1])
        ctx.sonda_optico.limite_s = 1.0
        saida = []
        t = threading.Thread(target=lambda: saida.append(ctx.fontes()), daemon=True)
        t.start()
        time.sleep(0.2)
        t0 = time.monotonic()
        with ctx._trava_fontes:                      # a trava da lista está livre enquanto a sonda espera
            pass
        self.assertLess(time.monotonic() - t0, 0.5)
        t.join(5)
        self.assertEqual(saida[0][1]['avisos_bloqueio'], [fontes.Sonda.NAO_RESPONDEU])

    def test_job_ativo_na_unidade_nao_e_sondado(self):
        n = []
        ctx = self.ctx(lambda c: n.append(c) or LeitorFalso(tamanho=0))
        ctx.store.criar('imagem', '\\\\.\\CdRom0', os.path.join(self.trabalho, 'x.img'), {})
        r = ctx.fontes()
        self.assertEqual(n, [])
        self.assertNotIn('avisos_bloqueio', r[1])

    def test_rota_de_particoes_nao_sonda(self):
        n = []
        ctx = servico.Contexto(provedor_fontes=lambda: [_optico()])
        ctx.sonda_optico = fontes.Sonda(lambda c: n.append(c) or LeitorFalso(tamanho=0))
        self.addCleanup(ctx.store.fechar)
        app = servico.criar_app(ctx)
        h = {'X-RecDados-Token': ctx.token}
        with mock.patch('recuperacao.leitor.abrir', side_effect=leitor.ErroLeitor('x')):
            r = app.test_client().get('/api/fontes/optico-0/particoes', headers=h, base_url='http://127.0.0.1:%d' % ctx.porta)
        self.assertEqual(n, [])
        self.assertEqual(r.status_code, 409)


if __name__ == '__main__':
    unittest.main()
