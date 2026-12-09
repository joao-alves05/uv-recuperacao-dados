# -*- coding: utf-8 -*-
"""O .exe (PyInstaller) sobe o serviço chamando a si mesmo com --servico, na pasta do .exe."""
import importlib.util
import os
import sys
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

import iniciar  # noqa: E402


def carregar(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestComandoDoServico(unittest.TestCase):
    def test_em_python_usa_python_m_na_pasta_do_programa(self):
        args, pasta = iniciar.comando_servico()
        self.assertEqual(args, [sys.executable, '-m', 'recuperacao.servico'])
        self.assertEqual(pasta, iniciar.PASTA)

    def test_no_exe_chama_o_proprio_exe_com_servico_na_pasta_dele(self):
        exe = os.path.join(os.sep, 'loja', 'programas', 'RecuperacaoDeDados.exe')
        with mock.patch.object(sys, 'frozen', True, create=True), mock.patch.object(sys, 'executable', exe):
            args, pasta = iniciar.comando_servico()
        self.assertEqual(args, [exe, '--servico'])
        self.assertEqual(pasta, os.path.dirname(os.path.abspath(exe)))

    def test_no_exe_o_servico_tem_pasta_temporaria_propria(self):
        """Sem isso o serviço usava a pasta do iniciador, que é apagada quando ele fecha (Painel em construção)."""
        with mock.patch.object(sys, 'frozen', True, create=True):
            env = iniciar.ambiente_servico()
        self.assertEqual(env.get('PYINSTALLER_RESET_ENVIRONMENT'), '1')
        self.assertIsNone(iniciar.ambiente_servico())   # em Python, o ambiente não muda

    def test_no_exe_espera_mais_o_servico_subir(self):
        """O serviço do .exe extrai a própria pasta antes de subir: 10 s não bastam num PC lento."""
        self.assertEqual(iniciar.prazo_subida(), iniciar.PRAZO_SUBIDA_S)
        with mock.patch.object(sys, 'frozen', True, create=True):
            self.assertGreaterEqual(iniciar.prazo_subida(), 60)

    def test_subir_servico_no_exe_passa_o_ambiente(self):
        with mock.patch.object(sys, 'frozen', True, create=True), \
                mock.patch.object(iniciar.subprocess, 'Popen') as popen, \
                mock.patch.object(iniciar.config, 'pasta_logs', return_value=os.environ.get('TEMP', '.')):
            iniciar.subir_servico()
        self.assertEqual(popen.call_args.kwargs['env'].get('PYINSTALLER_RESET_ENVIRONMENT'), '1')


class TestEntradaDoExe(unittest.TestCase):
    def setUp(self):
        self.entrada = carregar('entrada_exe', os.path.join(RAIZ, 'empacotar', 'entrada_exe.py'))

    def test_com_servico_roda_o_servico(self):
        with mock.patch.object(sys, 'argv', ['x.exe', '--servico']), \
                mock.patch('recuperacao.servico.principal', return_value=0) as servico:
            self.assertEqual(self.entrada.main(), 0)
        servico.assert_called_once_with()

    def test_sem_argumento_abre_o_programa_exigindo_administrador(self):
        with mock.patch.object(sys, 'argv', ['x.exe']), mock.patch('iniciar.principal', return_value=0) as abrir:
            self.assertEqual(self.entrada.main(), 0)
        abrir.assert_called_once_with(exigir_admin=True)


class TestConstrucao(unittest.TestCase):
    def setUp(self):
        self.construir = carregar('construir', os.path.join(RAIZ, 'empacotar', 'construir.py'))

    def test_exe_pede_administrador_e_leva_painel_e_assinaturas(self):
        args = self.construir.argumentos()
        self.assertIn('--uac-admin', args)
        self.assertIn('--onefile', args)
        dados = [args[i + 1] for i, a in enumerate(args) if a == '--add-data']
        self.assertTrue(any(os.path.join('recuperacao', 'painel') in d for d in dados))
        self.assertTrue(any(d.startswith(os.path.join(RAIZ, 'recuperacao', 'assinaturas') + os.pathsep) for d in dados))
        self.assertFalse(any('assinaturas.json' in d for d in dados))
        self.assertTrue(args[-1].endswith(os.path.join('empacotar', 'entrada_exe.py')))

    def test_versao_de_teste_nao_pede_administrador(self):
        self.assertNotIn('--uac-admin', self.construir.argumentos(sem_admin=True))


if __name__ == '__main__':
    unittest.main()
