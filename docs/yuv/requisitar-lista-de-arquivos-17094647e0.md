# Requisitar lista de arquivos

## OpenAPI Specification

```yaml
openapi: 3.0.1
info:
  title: ''
  description: ''
  version: 1.0.0
paths:
  /download/request-file-list:
    post:
      summary: Requisitar lista de arquivos
      deprecated: false
      description: >-
        Esse endpoint permite solicitar a lista de arquivos da memória interna
        da câmera.

        A resposta da requisição inclui um requestId.

        Quando a câmera enviar a lista de arquivos para nossos servidores, ela
        será encaminhada para o seu Webhook via Data Push, junto com o mesmo
        requestId, permitindo rastrear a requisição.
      tags:
        - API/Downloads
        - downloads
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
                  description: Canal da câmera. (Apenas para protocolo de equipamentos JTT)
                date:
                  type: string
                  format: date
                  examples:
                    - '2025-05-20'
                  description: >-
                    Data dos arquivos. Formato AAAA-MM-DD. Obrigatório em JC181
                    e JC450
              x-apidog-orders:
                - deviceImei
                - channel
                - date
              required:
                - deviceImei
            examples:
              '1':
                value:
                  deviceImei: '12345678910'
                summary: JC400
              '2':
                value:
                  deviceImei: '12345678910'
                  channel: 1
                  date: '2025-05-20'
                summary: JC450
      responses:
        '200':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties:
                  requestId:
                    type: integer
                    description: ID da requisição
                x-apidog-orders:
                  - requestId
                required:
                  - requestId
              example:
                requestId: 869308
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
      x-apidog-folder: API/Downloads
      x-apidog-status: released
      x-run-in-apidog: https://app.apidog.com/web/project/922569/apis/api-17094647-run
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
