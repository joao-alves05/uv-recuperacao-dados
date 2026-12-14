# Tipos: email_banco

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/email_banco.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| SQLITE | sqlite | banco | 53514C69746520666F726D6174203300 | 0 |  | 4294967296 | sqlite |  |
| PST | pst | documento | 2142444E | 0 |  | 68719476736 | pst | Outlook PST/OST/PAB (!BDN): o fim vem do ibFileEof do cabeçalho; tipo e extensão pelo wMagicClient |
| DBF | dbf | banco | 02 | 0 |  | 2147483648 | dbf | dBase/FoxPro/Clipper (1 byte de versão): só vale com data, campos, tam_cab, tam_reg e marcas de apagado coerentes; fim = cab + n*reg + 1 (1A) |
| DBF | dbf | banco | 03 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 04 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 05 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 30 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 31 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 32 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 43 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 63 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 83 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | 8B | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | CB | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | F5 | 0 |  | 2147483648 | dbf |  |
| DBF | dbf | banco | FB | 0 |  | 2147483648 | dbf |  |
| MDB | mdb | banco | 5374616E64617264204A657420444200 | 4 |  | 2147483648 | mdb | Access Jet 3/4 (Standard Jet DB): sem tamanho no cabeçalho; o fim é a primeira página (2048/4096) sem tipo 1 a 5 e byte 01 |
| ACCDB | accdb | banco | 5374616E646172642041434520444200 | 4 |  | 2147483648 | mdb | Access 2007 em diante (Standard ACE DB): mesmo método do MDB; banco criptografado não é achado |
| KDBX | kdbx | banco | 03D9A29A67FB4BB5 | 0 |  | 268435456 | kdbx | KeePass 2.x: cabeçalho com SHA-256 conferido; KDBX 4 vai pelos blocos até o de tamanho 0 (bom); KDBX 3, cifrado sem tamanho, vai até os zeros (parcial) |
| KDB | kdb | banco | 03D9A29A65FB4BB5 | 0 |  | 268435456 | kdb | KeePass 1.x: cabeçalho de 124 bytes conferido; corpo cifrado sem tamanho, vai até os zeros (parcial, pontuação baixa) |
| MBOX | mbox | documento | 46726F6D20 | 0 |  | 1073741824 | mbox | Caixa de e-mail em texto: linha From estrita + cabeçalho de mensagem; o fim é a última linha de texto antes do trecho binário ou zerado (bom no máximo 60) |
| VCF | vcf | documento | 424547494E3A5643415244 | 0 |  | 67108864 | vcf | Contatos vCard: cadeia de cartões (VERSION logo após o BEGIN, nome, END:VCARD); o fim é o último END:VCARD da cadeia |
| ICS | ics | documento | 424547494E3A5643414C454E444152 | 0 |  | 67108864 | ics | Agenda iCalendar: componentes BEGIN/END bem aninhados, VERSION e rodapé END:VCALENDAR; sem rodapé, parcial até o último componente fechado |
