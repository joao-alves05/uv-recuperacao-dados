# -*- coding: utf-8 -*-
"""O registro dos validadores: `@validador('nome')` põe a função em REGISTRO, e a tabela de assinaturas
(`recuperacao/assinaturas/*.json`) a chama pelo campo "validar". Nome repetido é erro na hora do import."""

REGISTRO = {}


def validador(nome):
    def registrar(funcao):
        if nome in REGISTRO:
            raise ValueError('validador "%s" já registrado (%s)' % (nome, REGISTRO[nome].__module__))
        REGISTRO[nome] = funcao
        return funcao
    return registrar
