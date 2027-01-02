# -*- coding: utf-8 -*-
"""SD-A2: cartão que some no meio da VARREDURA (carving e lista pelo sistema de arquivos). O job pausa com a mensagem
de sumiço, guarda o que já achou e retoma de onde parou; disco com setor ruim que continua conectado segue como antes.
Tudo em pasta temporária (banco incluído), com um leitor falso por cima de um arquivo; nenhum disco real."""
import errno
import os
import unittest
from unittest import mock

import auxiliar  # noqa: F401
from auxiliar import CasoComPasta, esperar, sha256_de

import imagens_sa as im
from recuperacao import leitor
from recuperacao.executor import Executor
from recuperacao.jobs import JobStore
from recuperacao.tipos import varredura
from test_sa_fat import conteudo
from test_varredura import montar_imagem

BLOCO = 65536
S = 512
MENSAGEM = 'O cartão foi desconectado. Conecte de novo e clique em Retomar.'


def erro_windows(codigo):
    e = OSError('erro do Windows')
    e.winerror = codigo
    return e


class Cartao:
    """Origem falsa em cima de um arquivo. Some quando se lê a partir de `limite` bytes, ou depois de `leituras_ok`
    leituras: daí só levanta `erro` e não deixa reabrir. `ruins` são setores com erro de leitura que não são sumiço."""

    def __init__(self, caminho, limite=None, leituras_ok=None, erro=None, ruins=(), so_inicio=False):
        self.so_inicio = so_inicio                 # o sumiço olha só onde a leitura começa (o fim do pedido pode passar)
        self.caminho, self.limite, self.leituras_ok, self.erro = caminho, limite, leituras_ok, erro
        self.ruins = set(ruins)
        self.sumiu = False
        self.leituras = 0
        self.tamanho = os.path.getsize(caminho)

    def voltar(self):
        self.sumiu, self.limite, self.leituras_ok = False, None, None

    def abrir(self, caminho, *a, **k):
        if caminho != self.caminho:
            return self.original(caminho, *a, **k)
        if self.sumiu:
            raise leitor.ErroLeitor('Não encontrei o disco. Ele foi removido?')
        return Aberto(self)


class Aberto:
    def __init__(self, cartao):
        self.c, self.tamanho, self.setor, self.caminho = cartao, cartao.tamanho, S, cartao.caminho

    def ler(self, pos, n):
        c = self.c
        c.leituras += 1
        if not c.sumiu and ((c.limite is not None and (pos >= c.limite if c.so_inicio else pos + n > c.limite))
                            or (c.leituras_ok is not None and c.leituras > c.leituras_ok)):
            c.sumiu = True
        if c.sumiu:
            raise c.erro
        if any(x * S < pos + n and (x + 1) * S > pos for x in c.ruins):
            raise OSError(errno.EIO, 'setor ruim de mentira')
        with open(c.caminho, 'rb') as f:
            f.seek(pos)
            return f.read(n)

    def fechar(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.fechar()


class Base(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.origem, self.info, _ = montar_imagem(self.trabalho)
        self.tam = os.path.getsize(self.origem)
        self.hash_origem = sha256_de(self.origem)
        self.store = JobStore(os.path.join(self.dados, 'jobs.db'))        # banco temporário, nunca o de %LOCALAPPDATA%
        self.addCleanup(self.store.fechar)
        self.executor = Executor(self.store, {'varredura': varredura})
        self.executor.iniciar()
        self.addCleanup(self.executor.encerrar, 5.0)

    def cartao(self, **kw):
        c = Cartao(self.origem, **kw)
        c.original = leitor.abrir
        p = mock.patch.object(leitor, 'abrir', c.abrir)
        p.start()
        self.addCleanup(p.stop)
        return c

    def rodar(self, modo='rapida', **opcoes):
        j = self.store.criar('varredura', self.origem, varredura.destino_de(self.origem),
                             dict(opcoes, modo=modo, bloco=BLOCO))
        self.executor.submeter(j['id'])
        return self.esperar_fim(j['id'])

    def esperar_fim(self, job_id):
        return esperar(lambda: (j := self.store.obter(job_id))['estado'] in ('pausado', 'concluido', 'falhou') and j,
                       30, 0.02, 'job não terminou')

    def achados(self, job_id):
        return [dict(l) for l in self.store._con().execute('SELECT * FROM achados WHERE job_id=? ORDER BY offset', (job_id,))]

    def retomar(self, job_id):
        self.executor.retomar(job_id)
        return self.esperar_fim(job_id)


class TestSumicoNaBuscaPorAssinatura(Base):
    def conferir(self, erro, modo='rapida', depois_max=None):
        c = self.cartao(limite=5 * 1024 * 1024, erro=erro)
        job = self.rodar(modo)
        self.assertEqual(job['estado'], 'pausado', job.get('erro'))
        self.assertEqual(job['mensagem'], MENSAGEM)
        cp = self.store.obter_checkpoint(job['id'])
        self.assertLessEqual(cp['pos'], 5 * 1024 * 1024)
        guardados = self.achados(job['id'])
        self.assertTrue(guardados, 'perdeu o que já tinha achado')
        self.assertLess(len(guardados), 7)
        self.assertTrue(all(a['offset'] < cp['pos'] for a in guardados))
        self.assertEqual(sha256_de(self.origem), self.hash_origem)           # a origem nunca é escrita
        return c, job, guardados

    def test_codigo_de_dispositivo_ausente_do_windows_pausa(self):
        self.conferir(erro_windows(1167))

    def test_eio_sozinho_pausa_quando_a_sonda_confirma(self):
        self.conferir(OSError(errno.EIO, 'erro de entrada/saída'))

    def test_profunda_tambem_pausa(self):
        self.conferir(erro_windows(1167), 'profunda')

    def test_retoma_de_onde_parou_sem_repetir_nem_perder_achado(self):
        c, job, guardados = self.conferir(erro_windows(1167))
        pos = self.store.obter_checkpoint(job['id'])['pos']
        lidas = []
        original = Aberto.ler

        def ler(self_, p, n):
            lidas.append(p)
            return original(self_, p, n)
        c.voltar()
        with mock.patch.object(Aberto, 'ler', ler):
            job = self.retomar(job['id'])
        self.assertEqual(job['estado'], 'concluido', job.get('erro'))
        self.assertGreaterEqual(min(lidas), pos - BLOCO, 'releu o que já estava feito')
        lista = self.achados(job['id'])
        self.assertEqual(len(lista), 7)
        self.assertEqual(len({a['offset'] for a in lista}), 7)
        self.assertEqual(sha256_de(self.origem), self.hash_origem)

    def test_sumico_no_meio_da_validacao_de_arquivo_que_comeca_em_bloco_bom(self):
        # o bloco do cabeçalho é lido bem, mas a leitura da validação (que começa no arquivo) já cai depois do sumiço:
        # o checkpoint não pode passar do fim declarado do arquivo, e a retomada tem de achá-lo
        alvo = [f for f in self.info if f['nome'] == 'VIDEO.MP4'][0]
        limite = alvo['offset']
        c = self.cartao(limite=limite, erro=erro_windows(1167), so_inicio=True)
        job = self.rodar()
        self.assertEqual(job['estado'], 'pausado', job.get('erro'))
        self.assertEqual(job['mensagem'], MENSAGEM)
        self.assertLessEqual(self.store.obter_checkpoint(job['id'])['pos'], alvo['offset'] // BLOCO * BLOCO + BLOCO)
        self.assertNotIn(alvo['offset'], [a['offset'] for a in self.achados(job['id'])])
        c.voltar()
        job = self.retomar(job['id'])
        self.assertEqual(job['estado'], 'concluido', job.get('erro'))
        lista = self.achados(job['id'])
        self.assertEqual(len(lista), 7)
        self.assertIn(alvo['offset'], [a['offset'] for a in lista])
        self.assertEqual(next(a for a in lista if a['offset'] == alvo['offset'])['tamanho'], len(alvo['dados']))

    def test_sumico_nos_ultimos_blocos_tambem_pausa(self):
        # menos de 4 blocos ruins antes de acabar: a conferência final é que decide, e não pode "concluir"
        self.cartao(limite=self.tam - 2 * BLOCO, erro=erro_windows(1167))
        job = self.rodar()
        self.assertEqual(job['estado'], 'pausado', job.get('erro'))
        self.assertEqual(job['mensagem'], MENSAGEM)
        self.assertLessEqual(self.store.obter_checkpoint(job['id'])['pos'], self.tam - 2 * BLOCO)

    def test_sumico_antes_da_primeira_leitura_boa_pausa(self):
        self.cartao(limite=0, erro=erro_windows(1167))
        job = self.rodar()
        self.assertEqual(job['estado'], 'pausado', job.get('erro'))
        self.assertEqual(job['mensagem'], MENSAGEM)

    def test_com_sistema_antes_o_sumico_na_fase_do_carving_tambem_pausa(self):
        self.cartao(limite=5 * 1024 * 1024, erro=erro_windows(1167))
        job = self.rodar(sistema_antes=True)
        self.assertEqual(job['estado'], 'pausado', job.get('erro'))
        self.assertEqual(job['mensagem'], MENSAGEM)


class TestSumicoNaListaPeloSistemaDeArquivos(Base):
    N = 30

    def setUp(self):
        super().setUp()
        f = im.FatImg('FAT32')
        for i in range(self.N):
            f.mkdir('/', 'Pasta%02d' % i)
            f.add('/Pasta%02d' % i, 'arquivo %02d.txt' % i, conteudo(700, i))
        self.origem = f.gravar(os.path.join(self.trabalho, 'cartao.img'))
        self.hash_origem = sha256_de(self.origem)

    def pausa_com(self, leituras_antes_de_sumir):
        # a lista engole erro de leitura e conclui "incompleta" (ou "sem sistema de arquivos"): com o disco fora, tem de pausar
        c = self.cartao(leituras_ok=leituras_antes_de_sumir, erro=erro_windows(1167))
        job = self.rodar('sistema')
        self.assertEqual(job['estado'], 'pausado', job.get('erro'))
        self.assertEqual(job['mensagem'], MENSAGEM)
        self.assertTrue(c.sumiu)
        self.assertEqual(sha256_de(self.origem), self.hash_origem)
        return c, job

    def test_sumico_ao_reconhecer_o_sistema_de_arquivos_pausa(self):
        self.pausa_com(3)

    def test_sumico_no_meio_da_lista_pausa(self):
        self.pausa_com(30)

    def test_retoma_e_termina_com_a_lista_inteira(self):
        c, job = self.pausa_com(30)
        c.voltar()
        job = self.retomar(job['id'])
        self.assertEqual(job['estado'], 'concluido', job.get('erro'))
        lista = [a for a in self.achados(job['id']) if a['caminho']]
        self.assertEqual(len(lista), self.N)
        self.assertEqual(len({a['caminho'] for a in lista}), self.N)


class TestSetorRuimNaoPausa(Base):
    def test_setores_ruins_espalhados_com_o_disco_conectado_terminam_como_antes(self):
        ruins = [100, 101, 3000, 6000, 9000]
        c = self.cartao(ruins=ruins, erro=erro_windows(1167))
        job = self.rodar()
        self.assertEqual(job['estado'], 'concluido', job.get('erro'))
        self.assertFalse(c.sumiu)
        self.assertNotEqual(job['mensagem'], MENSAGEM)
        self.assertTrue(self.achados(job['id']))

    def test_faixa_ruim_longa_com_o_disco_conectado_nao_e_sumico(self):
        # 10 blocos seguidos ilegíveis: passa de 4 blocos ruins seguidos, a sonda reabre, e a varredura segue
        area = range(2 * BLOCO // S, 12 * BLOCO // S)
        c = self.cartao(ruins=area, erro=erro_windows(1167))
        job = self.rodar()
        self.assertEqual(job['estado'], 'concluido', job.get('erro'))
        self.assertFalse(c.sumiu)
        self.assertEqual(self.store.obter_checkpoint(job['id'])['pos'], self.tam)
        self.assertGreater(job['bytes_ruins'] if 'bytes_ruins' in job else 1, 0)

    def test_disco_ruim_nos_ultimos_blocos_conclui(self):
        area = range((self.tam - 2 * BLOCO) // S, self.tam // S)
        self.cartao(ruins=area, erro=erro_windows(1167))
        job = self.rodar()
        self.assertEqual(job['estado'], 'concluido', job.get('erro'))

    def test_lista_pelo_sistema_com_setor_ruim_conectado_nao_pausa(self):
        f = im.FatImg('FAT32')
        for i in range(10):
            f.add('/', 'arquivo %02d.txt' % i, conteudo(700, i))
        self.origem = f.gravar(os.path.join(self.trabalho, 'ruim.img'))
        c = self.cartao(ruins=range(40, 400), erro=erro_windows(1167))     # vários blocos seguidos ilegíveis
        job = self.rodar('sistema')
        self.assertNotEqual(job['estado'], 'pausado')
        self.assertFalse(c.sumiu)


if __name__ == '__main__':
    unittest.main()
