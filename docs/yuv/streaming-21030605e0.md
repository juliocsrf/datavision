# Streaming

## OpenAPI Specification

```yaml
openapi: 3.0.1
info:
  title: ''
  description: ''
  version: 1.0.0
paths:
  /playback/open-streaming:
    post:
      summary: Streaming
      deprecated: false
      description: >-
        Realiza a abertura do canal de playback streaming do equipamento,
        retornando uma URL para consumo.


        `OBS: Esse endpoint conta com a utilização da lista de arquivos que é
        obtido através do Webhook`


        ## JC400

        - Para a JC400, os únicos campos obrigatórios são `deviceImei`,
        `channel` e `filename`.

        - No campo `filename`, envie exatamente o nome do arquivo como recebido
        no seu Webhook via Data Push.


        ## JC450, JC181 e JC371

        - Para JC450, JC181 e JC371, os campos obrigatórios são: `deviceImei`,
        `channel`, `beginTime` e `endTime`.

        - Ao receber a lista de arquivos no seu Webhook, o conteúdo será
        parecido com:


        ```json

        [{
          "alarmFlag": 0,
          "beginTime": "2025-05-20 07:42:30",
          "channel": 2,
          "codeType": 0,
          "endTime": "2025-05-20 07:45:30",
          "fileSize": 24605816,
          "resourceType": 2,
          "storageType": 0
        },

        {
          "alarmFlag": 0,
          "beginTime": "2025-05-20 07:42:30",
          "channel": 3,
          "codeType": 0,
          "endTime": "2025-05-20 07:45:30",
          "fileSize": 23741016,
          "resourceType": 2,
          "storageType": 0
        }],

        ```


        - Para o campo `filename`, use apenas o `beginTime` do arquivo desejado.

        Exemplo: para solicitar o arquivo de 20/05/2025 07:42:30 a 07:45:30, o
        `filename` deve ser 2025-05-20 07:42:30.
      tags:
        - API/Playback
        - playback
      parameters: []
      requestBody:
        content:
          application/json:
            schema:
              type: object
              properties:
                deviceImei:
                  type: string
                  title: ''
                  description: IMEI do equipamento
                channel:
                  type: integer
                  description: Canal da câmera
                filename:
                  type: string
                  description: Arquivo desejado
                beginTime:
                  type: string
                  description: Data de inicio do arquivo
                  examples:
                    - '2025-05-20 07:42:30'
                endTime:
                  type: string
                  description: Data de fim do arquivo
                  examples:
                    - '2025-05-20 07:42:30'
              x-apidog-orders:
                - deviceImei
                - filename
                - channel
                - beginTime
                - endTime
              required:
                - deviceImei
                - filename
                - beginTime
                - endTime
                - channel
            examples:
              '1':
                value:
                  deviceImei: '12345678910'
                  filename: 2025_05_20_09_24_55_01.mp4
                  channel: 1
                summary: JC400
              '2':
                value:
                  deviceImei: '869247060253256'
                  channel: 1
                  beginTime: '2025-05-20 09:28:38'
                  endTime: '2025-05-20 09:31:38'
                summary: JC450 & JC181 & JC371
      responses:
        '200':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties:
                  data:
                    type: object
                    properties:
                      url:
                        type: string
                      hls:
                        type: string
                      rtmp:
                        type: string
                    required:
                      - url
                      - hls
                      - rtmp
                    x-apidog-orders:
                      - url
                      - hls
                      - rtmp
                required:
                  - data
                x-apidog-orders:
                  - data
              example:
                data:
                  url: https://link-to-streaming.com
                  hls: https://link-to-streaming.com
                  rtmp: https://link-to-streaming.com
          headers: {}
          x-apidog-name: Success
        '400':
          description: ''
          content:
            application/json:
              schema:
                title: ''
                type: object
                properties:
                  errors:
                    type: array
                    items:
                      type: string
                      description: Campo com mensagem de erro
                    description: Array com mensagens de erros
                x-apidog-orders:
                  - errors
                required:
                  - errors
              example:
                errors:
                  - DeviceImei is required
          headers: {}
          x-apidog-name: Bad request
        '403':
          description: ''
          content:
            application/json:
              schema:
                title: ''
                type: object
                properties:
                  error:
                    type: string
                    description: Mensagem de erro
                x-apidog-orders:
                  - error
                required:
                  - error
              example:
                error: Missing or invalid Authorization Bearer
          headers: {}
          x-apidog-name: Forbidden
        '405':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties: {}
          headers: {}
          x-apidog-name: Method not allowed
        '429':
          description: Too Many Request Exceeded
          content:
            application/json:
              schema:
                type: object
                properties:
                  error:
                    type: string
                    description: Mensagem de erro
                x-apidog-orders:
                  - error
                required:
                  - error
              example:
                error: Too Many Requests
          headers: {}
          x-apidog-name: Too Many Request
        '500':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties: {}
          headers: {}
          x-apidog-name: Internal server error
      security:
        - bearer: []
      x-apidog-folder: API/Playback
      x-apidog-status: released
      x-run-in-apidog: https://app.apidog.com/web/project/922569/apis/api-21030605-run
components:
  schemas: {}
  securitySchemes:
    bearer:
      type: http
      scheme: bearer
servers:
  - url: https://api.cloud-services.yuv.com.br
    description: Prod Env
security:
  - bearer: []

```
