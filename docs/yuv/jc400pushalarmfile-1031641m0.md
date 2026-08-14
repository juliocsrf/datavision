# /jc400/pushAlarmFile

*http://your-webhook-endpoint.com/jc400/pushAlarmFile*

## Descrição
O endpoint `/jc400/pushAlarmFile` recebe notificações sobre arquivos de eventos gerados pelas JC400. Ele fornece informações sobre o IMEI do dispositivo, o nome do arquivo e a URL de acesso ao arquivo armazenado.

## Estrutura do Payload
O payload é um array de objetos JSON, onde cada objeto representa um arquivo diferente.

| Campo       | Tipo   | Descrição                                      |
|-------------|--------|------------------------------------------------|
| deviceImei  | string | IMEI do dispositivo que gerou o evento.        |
| fileName    | string | Nome do arquivo gerado pelo dispositivo.       |
| url         | string | URL de acesso ao arquivo armazenado.           |


## Exemplo de Envio

```json
[
  {
    "deviceImei": "12345678910",
    "fileName": "EVENT_12345678910_00000000_2025_01_28_17_42_37_I_15.mp4",
    "url": "https://d2n7l7azmzl3pj.cloudfront.net/12345678910/EVENT_12345678910_00000000_2025_01_28_17_42_37_I_15.mp4"
  }
]
```
