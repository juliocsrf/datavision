# Obter lista

## OpenAPI Specification

```yaml
openapi: 3.0.1
info:
  title: ''
  description: ''
  version: 1.0.0
paths:
  /device:
    get:
      summary: Obter lista
      deprecated: false
      description: |-
        Obter a lista de todos os equipamentos cadastrados

        Lista de modelos de equipamentos e firmwares:
        https://app.apidog.com/project/922569/apis/doc-1335233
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
                search:
                  type: string
                  description: Pesquisa
                  nullable: true
                page:
                  type: integer
                  description: Página
                  nullable: true
              x-apidog-orders:
                - search
                - page
            example:
              search: '12345678'
              page: 1
      responses:
        '200':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties:
                  currentPage:
                    type: integer
                  data:
                    type: array
                    items:
                      type: object
                      properties:
                        deviceId:
                          type: integer
                        deviceModelId:
                          type: integer
                        deviceImei:
                          type: string
                        deviceLastHeartbeat:
                          type: string
                          nullable: true
                        deviceLastGps:
                          type: string
                          nullable: true
                        deviceFirmwareId:
                          type: integer
                          nullable: true
                        deviceIsEnabled:
                          type: boolean
                        deviceNetworkType:
                          type: string
                          nullable: true
                        deviceManufacturerName:
                          type: string
                        deviceModelName:
                          type: string
                        deviceOnline:
                          type: boolean
                        assetId:
                          type: integer
                          nullable: true
                        assetPrefix:
                          type: string
                          nullable: true
                        assetIdentifier:
                          type: string
                          nullable: true
                        customerId:
                          type: integer
                          nullable: true
                        customerName:
                          type: string
                          nullable: true
                        simCardId:
                          type: integer
                          nullable: true
                        simCardNumber:
                          type: string
                          nullable: true
                      x-apidog-orders:
                        - deviceId
                        - deviceModelId
                        - deviceImei
                        - deviceLastHeartbeat
                        - deviceLastGps
                        - deviceFirmwareId
                        - deviceIsEnabled
                        - deviceNetworkType
                        - deviceManufacturerName
                        - deviceModelName
                        - deviceOnline
                        - assetId
                        - assetPrefix
                        - assetIdentifier
                        - customerId
                        - customerName
                        - simCardId
                        - simCardNumber
                  lastPage:
                    type: integer
                  perPage:
                    type: integer
                  total:
                    type: integer
                required:
                  - currentPage
                  - data
                  - lastPage
                  - perPage
                  - total
                x-apidog-orders:
                  - currentPage
                  - data
                  - lastPage
                  - perPage
                  - total
              example:
                currentPage: 1
                data:
                  - deviceId: 12345
                    deviceModelId: 16
                    deviceImei: '12345678912'
                    deviceLastHeartbeat: '2025-10-08T14:35:12Z'
                    deviceLastGps: '2025-10-08T14:34:00Z'
                    deviceFirmwareId: 42
                    deviceIsEnabled: true
                    deviceNetworkType: 4G
                    deviceManufacturerName: Jimi Brasil
                    deviceModelName: JC450
                    deviceOnline: true
                    assetId: 9876
                    assetPrefix: INF
                    assetIdentifier: INF-400-2
                    customerId: 321
                    customerName: Jurandir Brasil
                    simCardId: 5555
                    simCardNumber: '+5511999999999'
                lastPage: 1
                perPage: 20
                total: 1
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
      x-run-in-apidog: https://app.apidog.com/web/project/922569/apis/api-19848705-run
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
