# -*- coding: utf-8 -*-
"""Desempenho da lista de achados com centenas de milhares de linhas: os filtros e a ordenação precisam usar índice
(nada de varredura da tabela inteira). Banco temporário com achados sintéticos."""
import os
import random
import shutil
import tempfile
import time
import unittest

import auxiliar  # noqa: F401  (põe a raiz do projeto no sys.path)
from recuperacao import achados
from recuperacao.jobs import JobStore

JOBS = ('j1', 'j2', 'j3')
POR_JOB = 100_000                     # 300 mil achados no total
TIPOS = ('JPG', 'PNG', 'PDF', 'DOCX', 'MP4', 'MP3', 'ZIP', 'SQLITE')
GRUPOS = ('foto', 'video', 'audio', 'documento', 'compactado', 'banco', 'outro')
ESTADOS = achados.ESTADOS


class AchadosEmEscala(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pasta = tempfile.mkdtemp()
        cls.store = JobStore(os.path.join(cls.pasta, 'jobs.db'))
        rnd = random.Random(7)
        con = cls.store._con()
        con.execute('BEGIN')
        for job in JOBS:
            con.executemany(
                'INSERT INTO achados (job_id, nome, caminho, apagado, grupo, tipo, extensao, tamanho, offset, estado, data)'
                ' VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                [(job, 'f%07d.jpg' % i, None, 1, rnd.choice(GRUPOS), rnd.choice(TIPOS), 'jpg', rnd.randrange(1, 1 << 30),
                  i * 512, rnd.choice(ESTADOS), '2021-05-%02d' % rnd.randrange(1, 29)) for i in range(POR_JOB)])
        con.execute('COMMIT')

    @classmethod
    def tearDownClass(cls):
        cls.store.fechar() if hasattr(cls.store, 'fechar') else None
        shutil.rmtree(cls.pasta, ignore_errors=True)

    def _planos(self, filtros, ordem='nome', sentido='asc'):
        """Roda `listar` e devolve (tempo, planos): o plano de cada SELECT em achados que ele emitiu."""
        con = self.store._con()
        consultas = []
        con.set_trace_callback(lambda s: consultas.append(s) if s.lstrip().startswith('SELECT') else None)
        try:
            t0 = time.perf_counter()
            r = achados.listar(self.store, 'j2', filtros, ordem, sentido, 1, 50)
            tempo = time.perf_counter() - t0
        finally:
            con.set_trace_callback(None)
        self.assertGreater(r['total'], 0)
        planos = []
        for sql in consultas:
            planos += [l[3] for l in con.execute('EXPLAIN QUERY PLAN ' + sql)]
        self.assertTrue(planos)
        print('listar %s ordem=%s: %.3f s' % (filtros, ordem, tempo))
        return planos

    def _sem_varredura(self, planos, coluna=None, sem_ordenacao=False):
        """Sem SCAN; com `coluna`, o índice precisa filtrar por ela (e não só por job_id, que ainda lê 1/3 da tabela);
        com `sem_ordenacao`, o índice já entrega a ordem (nada de ordenar à parte)."""
        varreduras = [p for p in planos if p.startswith('SCAN') and 'achados' in p]
        self.assertEqual(varreduras, [], 'varredura da tabela: %s' % planos)
        if coluna:
            self.assertTrue(any('USING INDEX' in p and coluna + '=?' in p for p in planos),
                            'o índice não filtra por %s: %s' % (coluna, planos))
        if sem_ordenacao:
            self.assertFalse(any('FOR ORDER BY' in p for p in planos), 'ordena fora do índice: %s' % planos)

    def test_filtro_tipo(self):
        self._sem_varredura(self._planos({'tipo': ['JPG']}), 'tipo')

    def test_filtro_estado(self):
        self._sem_varredura(self._planos({'estado': ['ruim']}), 'estado')

    def test_filtro_grupo(self):
        self._sem_varredura(self._planos({'grupo': ['foto']}), 'grupo')

    def test_ordem_tamanho(self):
        self._sem_varredura(self._planos({}, 'tamanho', 'desc'), sem_ordenacao=True)
        self._sem_varredura(self._planos({'grupo': ['foto']}, 'tamanho', 'asc'), 'grupo')

    def test_ordem_nome(self):
        """A ordem padrão (por nome) sai do índice: sem ordenar à parte, sem filtro, em ordem crescente e decrescente."""
        self._sem_varredura(self._planos({}, 'nome', 'asc'), sem_ordenacao=True)
        self._sem_varredura(self._planos({}, 'nome', 'desc'), sem_ordenacao=True)

    def test_indices_nos_bancos_antigos(self):
        """Banco criado só com o índice antigo ganha os novos ao abrir."""
        caminho = os.path.join(self.pasta, 'antigo.db')
        s = JobStore(caminho)
        s._con().execute('DROP INDEX ix_achados_tipo')
        s2 = JobStore(caminho)
        nomes = {l['name'] for l in s2._con().execute("PRAGMA index_list(achados)")}
        self.assertIn('ix_achados_tipo', nomes)


if __name__ == '__main__':
    unittest.main()
