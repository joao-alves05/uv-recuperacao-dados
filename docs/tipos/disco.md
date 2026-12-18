# Tipos: disco

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/disco.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| ISO | iso | outro | 01434430303101 | 32768 |  | 68719476736 | iso9660 | ISO9660: PVD em 0x8000 (CD001) com campos duplos e diretorio raiz coerentes e descritores ate o terminador; tamanho = volume space size x block size |
| VHD | vhd | outro | 636F6E6563746978 | 0 |  | 2199023255552 | vhd | VHD dinamico/diferencial: copia do rodape conectix no inicio e BAT; o fim e o maior bloco alocado mais o rodape final. VHD fixo so tem o rodape no fim: nao da para achar o comeco pela assinatura |
| VHDX | vhdx | outro | 7668647866696C65 | 0 |  | 17592186044416 | vhdx | VHDX: cabecalhos head e tabela de regioes com CRC-32C; o fim e o maior entre regioes, log e blocos que a BAT aponta (diferencial: pontuacao 80) |
| VDI | vdi | outro | 3C3C3C204F7261636C6520564D205669727475616C426F78204469736B20496D | 0 |  | 17592186044416 | vdi | VirtualBox VDI: mapa de blocos conferido; fim = offsetData + alocados x (bloco + extra) |
| VMDK | vmdk | outro | 4B444D56 | 0 |  | 17592186044416 | vmdk | VMDK sparse sem compressao: fim pelos graos das tabelas; streamOptimized e descritor de texto avulso nao sao achados |
| QCOW2 | qcow2 | outro | 514649FB | 0 |  | 17592186044416 | qcow2 | QCOW2 v2/v3: fim pelo maior cluster das tabelas L1, L2, refcount e dos dados |
| WIM | wim | outro | 4D5357494D000000 | 0 |  | 274877906944 | wim | WIM: fim pelo maior offset + tamanho entre tabela de arquivos, XML, metadados de boot e integridade |
