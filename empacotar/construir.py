# -*- coding: utf-8 -*-
"""Gera o .exe do programa com o PyInstaller (um arquivo só, para mandar para quem vai usar).

    python -m pip install --user pyinstaller
    python empacotar/construir.py              # dist/RecuperacaoDeDados.exe (pede administrador ao abrir)
    python empacotar/construir.py --sem-admin  # mesmo .exe sem o pedido de administrador (só para teste)

O .exe leva o painel e a pasta de assinaturas (um .json por família) dentro dele. Os dados (banco, token, logs, marca.json)
continuam em %LOCALAPPDATA%, como no programa em Python. O nome é neutro; a marca é a do marca.json.
"""
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOME = 'RecuperacaoDeDados'


def argumentos(sem_admin=False, saida=None):
    sep = os.pathsep
    args = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--console',
            '--name', NOME + ('-teste' if sem_admin else ''),
            '--paths', RAIZ,
            '--collect-submodules', 'recuperacao',
            '--hidden-import', 'iniciar',
            '--add-data', os.path.join(RAIZ, 'recuperacao', 'painel') + sep + os.path.join('recuperacao', 'painel'),
            '--add-data', os.path.join(RAIZ, 'recuperacao', 'assinaturas') + sep + os.path.join('recuperacao', 'assinaturas'),
            '--distpath', saida or os.path.join(RAIZ, 'dist'),
            '--workpath', os.path.join(RAIZ, 'build'),
            '--specpath', os.path.join(RAIZ, 'build')]
    if not sem_admin:
        args.append('--uac-admin')
    args.append(os.path.join(RAIZ, 'empacotar', 'entrada_exe.py'))
    return args


def main():
    sem_admin = '--sem-admin' in sys.argv[1:]
    r = subprocess.run(argumentos(sem_admin), cwd=RAIZ)
    if r.returncode:
        return r.returncode
    print('pronto:', os.path.join(RAIZ, 'dist', NOME + ('-teste' if sem_admin else '') + '.exe'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
