# /pushFileDownloadRequest

*http://your-webhook-endpoint.com/pushFileDownloadRequest*

## Descrição
O endpoint `/pushFileDownloadRequest` recebe notificações de quando um arquivo solicitado pela API [Requisitar arquivo](https://docs.yuv.com.br/requisitar-arquivo-17097334e0.md) completou o upload.

## Estrutura do Payload
O payload é um objeto com as informações do arquivo

| Campo             | Tipo   | Descrição                                              |
|-------------------|--------|--------------------------------------------------------|
| deviceImei        | string | IMEI do dispositivo que gerou o arquivo.               |
| fileName          | string | Nome do arquivo solicitado.                            |
| url               | string | URL para download do arquivo.                          |
| downloadRequestId | int    | ID da requisição de download para rastreamento.        |



## Exemplo de Envio

```json
{
  "deviceImei": "12345678910",
  "fileName": "EVENT_12345678910_00000000_2025_01_28_17_42_37_I_15.mp4",
  "url": "https://d2n7l7azmzl3pj.cloudfront.net/12345678910/EVENT_12345678910_00000000_2025_01_28_17_42_37_I_15.mp4",
  "downloadRequestId": 84754763
}

```
