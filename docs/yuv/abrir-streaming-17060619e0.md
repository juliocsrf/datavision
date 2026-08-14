# Abrir streaming

## OpenAPI Specification

```yaml
openapi: 3.0.1
info:
  title: ''
  description: ''
  version: 1.0.0
paths:
  /device/open-streaming:
    post:
      summary: Abrir streaming
      deprecated: false
      description: >-
        Realiza a abertura do canal de streaming do equipamento, retornando uma
        URL para consumo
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
                channel:
                  type: integer
                  description: Canal (Câmera)
              x-apidog-orders:
                - deviceImei
                - channel
              required:
                - deviceImei
                - channel
            example:
              deviceImeis: '12345678910'
              channel: 1
      responses:
        '200':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties:
                  urlRtmp:
                    type: string
                    description: URL para consumir o streaming utilizando o protocolo RTMP
                  urlFlv:
                    type: string
                    description: URL para consumir o streaming utilizando o protocolo FLV
                  urlHls:
                    type: string
                    description: URL para consumir o streaming utilizando o protocolo HLS
                x-apidog-orders:
                  - urlRtmp
                  - urlFlv
                  - urlHls
                required:
                  - urlRtmp
                  - urlFlv
                  - urlHls
              example:
                urlRtmp: rtmp://live.iothub.yuv.com.br:1936/live/1234567890
                urlFlv: https://live.iothub.yuv.com.br/live/1234567890.flv
                urlHls: https://live.iothub.yuv.com.br/live/1234567890/hls.m3u8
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
      x-run-in-apidog: https://app.apidog.com/web/project/922569/apis/api-17060619-run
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
