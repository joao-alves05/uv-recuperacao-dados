# -*- coding: utf-8 -*-
"""SD-A1: cartão que some no meio da cópia (o Windows desmonta o dispositivo). O job de imagem pausa, deixa o resto
pendente no mapa e retoma de onde parou; disco com setores ruins que continua conectado segue como sempre.
Tudo em pasta temporária, com um leitor falso por cima de um arquivo; nenhum disco real."""
import errno
import hashlib
import os
import unittest
from unittest import mock

import auxiliar
from auxiliar import CasoComPasta, criar_origem, esperar, sha256_de

from recuperacao import leitor
from recuperacao.executor import Executor
from recuperacao.jobs import JobStore
from recuperacao.tipos import imagem

BLOCO = 65536
S = 512
MENSAGEM = 'O cartão foi desconectado. Conecte de novo e clique em Retomar.'


def erro_windows(codigo):
    e = OSError('erro do Windows')
    e.winerror = codigo                     # atributo comum: o teste também roda fora do Windows
    return e


class Cartao:
    """Origem falsa em cima de um arquivo. Lê `bons` blocos e some: daí só levanta `erro` e não deixa reabrir."""

    def __init__(self, caminho, bons=None, erro=None, ruins=()):
        self.caminho = caminho
        self.bons, self.erro, self.ruins = bons, erro, set(ruins)
        self.sumiu = False
        self.leituras, self.depois = 0, 0            # leituras no total e depois da queda (inclui a sonda e a reabertura)
        self.tamanho = os.path.getsize(caminho)

    def voltar(self):
        self.sumiu, self.bons = False, None

    # fábrica no lugar de leitor.abrir
    def abrir(self, caminho, *a, **k):
        if caminho != self.caminho:
            return self.original(caminho, *a, **k)
        if self.sumiu:
            self.depois += 1
            raise leitor.ErroLeitor('Não encontrei o disco. Ele foi removido?')
        return Aberto(self)


class Aberto:
    def __init__(self, cartao):
        self.c, self.tamanho, self.setor, self.caminho = cartao, cartao.tamanho, S, cartao.caminho

    def ler(self, pos, n):
        c = self.c
        c.leituras += 1
        if c.sumiu:
            c.depois += 1
            raise c.erro
        if c.bons is not None and pos >= c.bons * BLOCO:
            c.sumiu = True
            c.depois += 1
            raise c.erro
        if any(x * S < pos + n and (x + 1) * S > pos for x in c.ruins):
            raise OSError(errno.EIO, 'setor ruim de mentira')
        with open(c.caminho, 'rb') as f:
            f.seek(pos)
            return f.read(n)

    def fechar(self):
        pass


class CtrlFalso:
    def __init__(self):
        self.eventos, self.motivo_pausa, self.aviso_final = [], None, None

    def pausa_pedida(self):
        return False

    def cancelamento_pedido(self):
        return False

    def evento(self, t):
        self.eventos.append(t)

    def progresso(self, *a, **k):
        pass

    def checkpoint(self, salvar=None, bytes_novos=0, forcar=False):
        if salvar:
            salvar()
        return True


class Base(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.tam = 2 * 1024 * 1024
        self.origem = criar_origem(self.trabalho, self.tam)
        self.hash_origem = sha256_de(self.origem)
        self.destino = os.path.join(self.trabalho, 'img.bin')
        self.mapa_caminho = imagem.caminho_mapa(self.destino)

    def cartao(self, **kw):
        c = Cartao(self.origem, **kw)
        c.original = leitor.abrir
        p = mock.patch.object(leitor, 'abrir', c.abrir)
        p.start()
        self.addCleanup(p.stop)
        return c

    def job(self):
        return {'origem': self.origem, 'destino': self.destino, 'opcoes': {'bloco': BLOCO, 'tentativas': 0}}

    def mapa(self):
        return imagem.carregar_mapa(self.mapa_caminho, self.tam)


class TestSumicoDireto(Base):
    def conferir_pausa(self, erro, maximo_depois):
        c = self.cartao(bons=3, erro=erro)
        ctrl = CtrlFalso()
        r = imagem.executar(self.job(), ctrl)
        self.assertEqual(r, 'pausado', 'o job não pode terminar "concluído" com a imagem cheia de zeros')
        self.assertEqual(ctrl.motivo_pausa, MENSAGEM)
        self.assertEqual(self.mapa(), [[0, 3 * BLOCO, 'ok'], [3 * BLOCO, self.tam, 'pendente']])
        self.assertLessEqual(c.depois, maximo_depois, 'insistiu demais depois que o cartão sumiu')
        self.assertEqual(sha256_de(self.origem), self.hash_origem)           # a origem nunca é escrita
        return c

    def test_codigos_do_windows(self):
        for codigo in (1167, 21, 483, 55, 1617):
            with self.subTest(winerror=codigo):
                self.setUp()
                self.conferir_pausa(erro_windows(codigo), 4)

    def test_codigos_de_dispositivo_ausente_no_linux(self):
        for nome in ('ENODEV', 'ENXIO'):
            with self.subTest(errno=nome):
                self.setUp()
                self.conferir_pausa(OSError(getattr(errno, nome), 'dispositivo ausente'), 4)

    def test_eio_sozinho_e_confirmado_pela_sonda_depois_de_falhas_seguidas(self):
        # EIO é também o erro do setor ruim: só vira "sumiu" depois de 4 falhas seguidas E da sonda falhar
        c = self.conferir_pausa(OSError(errno.EIO, 'erro de entrada/saída'), 8)
        self.assertGreaterEqual(c.depois, leitor.SEGUIDAS_PARA_SONDAR)

    def test_as_falhas_da_serie_nao_viram_suspeitas_nem_puladas(self):
        self.cartao(bons=3, erro=OSError(errno.EIO, 'x'))
        imagem.executar(self.job(), CtrlFalso())
        self.assertNotIn('suspeito', [e for _, _, e in self.mapa()])
        self.assertNotIn('pulado', [e for _, _, e in self.mapa()])
        self.assertNotIn('ruim', [e for _, _, e in self.mapa()])

    def test_dispositivosumiu_e_um_oserror_com_a_mensagem(self):
        e = leitor.DispositivoSumiu()
        self.assertIsInstance(e, OSError)
        self.assertEqual(str(e), MENSAGEM)

    def test_codigos_de_setor_ruim_nao_contam_como_ausente(self):
        self.assertFalse(leitor.erro_de_dispositivo_ausente(OSError(errno.EIO, 'x')))
        self.assertFalse(leitor.erro_de_dispositivo_ausente(erro_windows(23)))      # erro de CRC
        self.assertFalse(leitor.erro_de_dispositivo_ausente(erro_windows(1117)))    # erro de E/S do dispositivo
        self.assertTrue(leitor.erro_de_dispositivo_ausente(erro_windows(1167)))
        self.assertTrue(leitor.erro_de_dispositivo_ausente(OSError(errno.ENODEV, 'x')))


class TestSumicoSemLeituraBoa(Base):
    def test_cartao_que_sai_antes_da_primeira_leitura_boa_pausa_mesmo_reabrindo(self):
        # o leitor de um slot sem mídia ainda abre: reabrir não prova nada, a releitura do ponto que falhou prova
        c = self.cartao(bons=0, erro=erro_windows(1167))

        def abrir_sempre(caminho, *a, **k):
            return Aberto(c) if caminho == c.caminho else c.original(caminho, *a, **k)
        leitor.abrir = abrir_sempre
        ctrl = CtrlFalso()
        r = imagem.executar(self.job(), ctrl)
        self.assertEqual(r, 'pausado')
        self.assertEqual(ctrl.motivo_pausa, MENSAGEM)
        self.assertEqual(self.mapa(), [[0, self.tam, 'pendente']])

    def test_erro_de_permissao_na_reabertura_nao_conclui_que_sumiu(self):
        c = self.cartao(ruins=range(0, 8 * BLOCO // S))
        original = leitor.abrir

        def abrir_negado(caminho, *a, **k):
            if caminho == c.caminho and c.leituras > 0:
                raise leitor.ErroPermissao('sem permissão')
            return original(caminho, *a, **k)
        leitor.abrir = abrir_negado
        r = imagem.executar(self.job(), CtrlFalso())
        self.assertEqual(r, 'concluido')


class TestSumicoNaBisseccao(Base):
    def test_cartao_some_com_um_bloco_suspeito_sendo_bisseccionado(self):
        c = self.cartao(ruins=[100, 101])
        ctrl = CtrlFalso()
        lidas = []
        original = Aberto.ler

        def ler(self_, pos, n):
            lidas.append(pos)
            if len(lidas) > 36 and not c.sumiu:         # 32 blocos + começo da bisseção
                c.sumiu, c.erro = True, erro_windows(1167)
            return original(self_, pos, n)
        with mock.patch.object(Aberto, 'ler', ler):
            r = imagem.executar(self.job(), ctrl)
        self.assertEqual(r, 'pausado')
        self.assertEqual(ctrl.motivo_pausa, MENSAGEM)
        estados = [e for _, _, e in self.mapa()]
        self.assertNotIn('pendente', estados)
        self.assertIn('suspeito', estados)           # nada foi marcado ruim sem prova: segue para bisseccionar na retomada
        self.assertNotIn('ruim', estados)


class TestHdComSetoresRuins(Base):
    def test_setores_ruins_espalhados_com_o_disco_conectado_terminam_como_antes(self):
        ruins = [100, 101, 900, 1700, 2500, 3300, 3301, 3900]        # espalhados pelo disco, 4 blocos distantes ou mais
        c = self.cartao(ruins=ruins)
        ctrl = CtrlFalso()
        r = imagem.executar(self.job(), ctrl)
        self.assertEqual(r, 'concluido')
        self.assertIsNone(ctrl.motivo_pausa)
        self.assertFalse(c.sumiu)
        mapa = self.mapa()
        self.assertEqual(sum(b - a for a, b, e in mapa if e == 'ruim'), len(ruins) * S)
        self.assertNotIn('pendente', [e for _, _, e in mapa])
        with open(self.destino, 'rb') as f, open(self.origem, 'rb') as o:
            img, dados = f.read(), o.read()
        for x in range(self.tam // S):
            trecho = slice(x * S, (x + 1) * S)
            self.assertEqual(img[trecho], bytes(S) if x in ruins else dados[trecho], x)

    def test_faixa_ruim_longa_com_o_disco_conectado_nao_e_sumico(self):
        # 10 blocos seguidos ilegíveis: passa de 4 falhas seguidas, a sonda reabre e relê um setor bom, e a cópia segue
        area = range(2 * BLOCO // S, 12 * BLOCO // S)
        self.cartao(ruins=area)
        r = imagem.executar(self.job(), CtrlFalso())
        self.assertEqual(r, 'concluido')
        self.assertEqual(self.mapa(), [[0, 2 * BLOCO, 'ok'], [2 * BLOCO, 12 * BLOCO, 'ruim'], [12 * BLOCO, self.tam, 'ok']])

    def test_disco_ruim_desde_o_primeiro_bloco_tambem_nao_e_sumico(self):
        # sem nenhuma leitura boa ainda, a sonda só reabre o disco: se abre, ele está aí
        self.cartao(ruins=range(0, 8 * BLOCO // S))
        r = imagem.executar(self.job(), CtrlFalso())
        self.assertEqual(r, 'concluido')
        self.assertEqual(self.mapa(), [[0, 8 * BLOCO, 'ruim'], [8 * BLOCO, self.tam, 'ok']])


class TestSumicoEmJobEmRetomada(Base):
    def setUp(self):
        super().setUp()
        self.store = JobStore(os.path.join(self.dados, 'jobs.db'))
        self.addCleanup(self.store.fechar)
        self.executor = Executor(self.store, {'imagem': imagem})
        self.executor.iniciar()
        self.addCleanup(self.executor.encerrar, 5.0)
        self.registro = os.path.join(self.trabalho, 'leituras.log')
        p = mock.patch.dict(os.environ, {'RECDADOS_LOG_LEITURAS': self.registro})
        p.start()
        self.addCleanup(p.stop)

    def esperar_estado(self, job_id, *estados):
        return esperar(lambda: (j := self.store.obter(job_id))['estado'] in estados and j, 20, 0.02, 'estado %s' % (estados,))

    def test_pausa_com_a_mensagem_e_retoma_sem_refazer_o_que_estava_ok(self):
        c = self.cartao(bons=3, erro=erro_windows(1167))
        j = self.store.criar('imagem', self.origem, self.destino, {'bloco': BLOCO, 'tentativas': 0})
        self.executor.submeter(j['id'])
        job = self.esperar_estado(j['id'], 'pausado', 'concluido', 'falhou')
        self.assertEqual(job['estado'], 'pausado')
        self.assertEqual(job['mensagem'], MENSAGEM)
        self.assertEqual(self.mapa(), [[0, 3 * BLOCO, 'ok'], [3 * BLOCO, self.tam, 'pendente']])

        with open(self.registro, 'w'):               # zera o registro: só interessa o que a retomada lê
            pass
        c.voltar()                                   # o cartão voltou
        self.executor.retomar(j['id'])
        job = self.esperar_estado(j['id'], 'concluido', 'falhou')
        self.assertEqual(job['estado'], 'concluido', job.get('erro'))
        self.assertEqual(sha256_de(self.destino), self.hash_origem)
        with open(self.registro) as f:
            lidos = [tuple(map(int, l.split())) for l in f if l.strip()]
        self.assertTrue(lidos)
        self.assertGreaterEqual(min(p for p, _ in lidos), 3 * BLOCO, 'releu o que já estava ok')


if __name__ == '__main__':
    unittest.main()
