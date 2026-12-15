# Tipos: sistema

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/sistema.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| PFX | pfx | documento | 3082 | 0 |  | 16777216 | pfx | PFX/P12 (certificado A1): DER 3082, versao 3, authSafe com OID pkcs7-data e MacData que fecha o tamanho; tamanho = 4 + comprimento |
| CRT | crt | documento | 2D2D2D2D2D424547494E20 | 0 |  | 4194304 | pem | PEM: -----BEGIN rotulo----- ate -----END mesmo rotulo-----; CERTIFICATE sai CRT, chave privada sai KEY, o resto PEM |
| EXE | exe | outro | 4D5A | 0 |  | 536870912 | pe | PE (EXE, DLL, SYS): maior PointerToRawData + SizeOfRawData mais a tabela de certificados; pontuacao ate 70 porque o overlay de instalador, anexado depois das secoes, fica de fora |
| TTF | ttf | outro | 00010000 | 0 |  | 67108864 | fonte | TrueType: diretorio de tabelas coerente e head com numero magico; fim = maior offset + length alinhado a 4 |
| TTF | ttf | outro | 74727565 | 0 |  | 67108864 | fonte | TrueType da Apple (true) |
| OTF | otf | outro | 4F54544F | 0 |  | 67108864 | fonte | OpenType com CFF (OTTO) |
| REG | reg | outro | 72656766 | 0 |  | 1073741824 | reg | hive do registro do Windows: regf com checksum, 4096 + tamanho dos hbins do cabecalho, hbins conferidos um a um |
