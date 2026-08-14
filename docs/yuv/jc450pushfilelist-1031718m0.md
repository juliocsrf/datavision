# /jc450/pushFileList

*http://your-webhook-endpoint.com/jc450/pushFileList*

## Descrição
O endpoint `/jc450/pushFileList` recebe notificações sobre a lista de arquivos requisitada na API [Requisitar lista de arquivos](https://docs.yuv.com.br/requisitar-lista-de-arquivos-17094647e0.md)

## Estrutura do Payload
O payload é um objeto com as informações da lista de arquivos.

| Campo             | Tipo                        | Descrição                                        |
|-------------------|-----------------------------|--------------------------------------------------|
| fileListRequestId | int                         | ID da requisição da lista de arquivos.           |
| deviceImei        | string                      | IMEI do dispositivo.                             |
| resources         | array\<object\>     | Lista de arquivos retornado pelo dispositivo.   |

## resources
| Campo        | Tipo   | Descrição                                                  |
|--------------|--------|------------------------------------------------------------|
| channel      | int    | Canal da câmera.                                           |
| beginTime    | string | Data/hora de início do arquivo.                            |
| endTime      | string | Data/hora de fim do arquivo.                               |
| alarmFlag    | int    |*[Consultar documentação Iothub](https://docs.jimicloud.com/integration/integration.html#_2-4-query-video-list-prono-37381)*|
| resourceType | int    | *[Consultar documentação Iothub](https://docs.jimicloud.com/integration/integration.html#_2-4-query-video-list-prono-37381)*                       |
| codeType     | int    | *[Consultar documentação Iothub](https://docs.jimicloud.com/integration/integration.html#_2-4-query-video-list-prono-37381)*                            |
| storageType  | int    | *[Consultar documentação Iothub](https://docs.jimicloud.com/integration/integration.html#_2-4-query-video-list-prono-37381)*       |
| fileSize     | int    | Tamanho do arquivo em bytes.                               |



## Exemplo de Envio

```json
{
  "fileListRequestId": 8723493,
  "deviceImei": "12345678910",
  "resources": [
      {
      "alarmFlag": 0,
      "beginTime": "2025-05-19 12:28:14",
      "channel": 5,
      "codeType": 0,
      "endTime": "2025-05-19 12:31:14",
      "fileSize": 721456,
      "resourceType": 0,
      "storageType": 0
    },
    {
      "alarmFlag": 0,
      "beginTime": "2025-05-19 12:31:14",
      "channel": 1,
      "codeType": 0,
      "endTime": "2025-05-19 12:32:09",
      "fileSize": 425984,
      "resourceType": 0,
      "storageType": 0
    },
  ]
}
```
