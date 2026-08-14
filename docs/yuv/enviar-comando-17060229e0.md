# Enviar comando

## OpenAPI Specification

```yaml
openapi: 3.0.1
info:
  title: ''
  description: ''
  version: 1.0.0
paths:
  /device/send-command:
    post:
      summary: Enviar comando
      deprecated: false
      description: Envia comandos de maneira síncrona para um equipamento
      tags:
        - API/Equipamentos
        - equipamentos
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
                commandString:
                  type: string
                  description: String do comando
              x-apidog-orders:
                - deviceImei
                - commandString
              required:
                - deviceImei
                - commandString
            example:
              deviceImei: '864123123123123'
              commandString: STATUS
      responses:
        '200':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties:
                  commandResponse:
                    type: string
                    description: Resposta do comando
                x-apidog-orders:
                  - commandResponse
                required:
                  - commandResponse
              example:
                commandResponse: >-
                  GPRS: Connected;GSM Signal Level: Strong;GPS: Successful
                  Positioning,SVS Used in fix: 15(20),GPS Signal Level:
                  31,27,17,35,34,31,33,37,33,33,27,26,33,32,22;ACC:
                  ON;NETWORKTYPE:4g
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
        '404':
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
                error: 'Registry: 12345678910 not found'
          headers: {}
          x-apidog-name: Registry not found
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
      x-apidog-folder: API/Equipamentos
      x-apidog-status: released
      x-run-in-apidog: https://app.apidog.com/web/project/922569/apis/api-17060229-run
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
