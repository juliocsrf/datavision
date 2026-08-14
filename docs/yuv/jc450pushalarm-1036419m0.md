# /jc450/pushAlarm

*http://your-webhook-endpoint.com/jc450/pushAlarm*

## Descrição
O endpoint `/jc450/pushAlarm` contém informações de alarmes gerados pela JC450, podendo conter alarmes de ADAS ou DMS, dependendo do firmware e modelo da câmera.

## AlarmLabel
Todo alarme que pode possuir mídias, possui um campo `alarmLabel`. Esse campo é um identificador único daquele alarme. Quando você receber um arquivo no endpoint [/jc450/pushAlarmFile](https://docs.yuv.com.br/jc450pushalarmfile-1036444m0.md), o nome do arquivo terá o seguinte formato:

`12345678910111213_30313533313236250522105127000500_3_01.jpg`

No arquivo acima, o `alarmLabel` é o `30313533313236250522105127000500`.
Quando você recebe uma informação de alarme no endpoint [/jc450/pushAlarm](https://docs.yuv.com.br/jc450pushalarm-1036419m0.md), o campo `alarmLabel` vem no seguinte formato:

`30,31,35,33,31,32,36,25,05,22,10,51,27,00,05,00`

Para vincular os arquivos ao alarme, basta você remover as vírgulas do campo `alarmLabel` e fazer a vinculação entre ambos.


## Estrutura do Payload
O payload é um array de objetos JSON, onde cada objeto contém um pacote de alarme de um equipamento, podendo existir N pacotes de diferentes equipamento.

| Campo         | Tipo           | Descrição                                                                 |
|---------------|----------------|---------------------------------------------------------------------------|
| imei          | string         | IMEI do dispositivo de rastreamento.                                     |
| licensePlate  | string         | Placa do veículo associado ao evento.                                    |
| latitude      | float          | Coordenada de latitude.                                                  |
| longitude     | float          | Coordenada de longitude.                                                 |                     |
| speed         | int            | Velocidade do veículo no momento do evento (km/h).                       |
| gpsTime       | string         | Data e hora da captura do GPS no formato ISO 8601 (`YYYY-MM-DDTHH:MM:SS.sssZ`). |
| gateTime      | string         | Data e hora do evento no formato ISO 8601 (`YYYY-MM-DDTHH:MM:SS.sssZ`).  |
| alarmTypeId   | int            | Código identificador do tipo de alarme gerado.                           |
| alarmLabel         | string | Identificador único do alarme         |
| driverId        | int \| null | ID do motorista associado ao alarme, se identificado.                                   |
| driverName      | string \| null | Nome do motorista associado ao alarme, se identificado.                               |

## Descrição do campo `alarmTypeId`
Você encontrará uma tabela relacionando cada `alarmTypeId` com sua descrição em: [Referências de Alarmes](https://docs.yuv.com.br/refer%C3%AAncias-1335233m0)


## Exemplo de Envio

```json
[
    {
        "imei": "123456789101112",
        "licensePlate": "ABC1234",
        "latitude": -19.876813,
        "longitude": -43.402465,
        "speed": 31,
        "gpsTime": "2025-05-22T13:06:36.000Z",
        "gateTime": "2025-05-22T13:06:48.873Z",
        "alarmTypeId": 10,
        "alarmLabel": "30,32,35,35,39,37,30,25,05,22,10,06,36,00,05,00",
        "driverId": 42,
        "driverName": "João da Silva",
    }
]
```
