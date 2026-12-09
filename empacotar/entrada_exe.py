# -*- coding: utf-8 -*-
"""Ponto de entrada do .exe (gerado por empacotar/construir.py com o PyInstaller).

Sem argumentos: faz o que o iniciar-admin.cmd faz. Sobe o serviço com administrador (o .exe já
pede a elevação pelo manifesto) e abre o painel no navegador.
Com --servico: é o próprio serviço. O iniciar chama o .exe assim quando está empacotado.
"""
import multiprocessing
import os
import sys

PASTA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PASTA not in sys.path:
    sys.path.insert(0, PASTA)


def main():
    multiprocessing.freeze_support()   # a varredura profunda usa processos filhos; no .exe eles voltam por aqui
    if '--servico' in sys.argv[1:]:
        from recuperacao import servico
        return servico.principal()
    import iniciar
    codigo = iniciar.principal(exigir_admin=True)
    if codigo and sys.stdin and sys.stdin.isatty():
        try:
            input('Aperte Enter para fechar.')   # a janela não some antes de a pessoa ler o erro
        except (EOFError, KeyboardInterrupt):
            pass
    return codigo


if __name__ == '__main__':
    sys.exit(main())
