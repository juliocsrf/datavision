# Obter Alarmes

## OpenAPI Specification

```yaml
openapi: 3.0.1
info:
  title: ''
  description: ''
  version: 1.0.0
paths:
  /alarms:
    get:
      summary: Obter Alarmes
      deprecated: false
      description: Obter a lista de Alarmes de um IMEI
      tags:
        - API/Alarmes
        - alarmes
      parameters: []
      requestBody:
        content:
          application/json:
            schema:
              type: object
              properties:
                deviceImei:
                  type: string
                startDate:
                  type: string
                endDate:
                  type: string
                page:
                  type: integer
                  nullable: true
              required:
                - deviceImei
                - startDate
                - endDate
              x-apidog-orders:
                - deviceImei
                - startDate
                - endDate
                - page
            example:
              deviceImei: '12345678'
              startDate: '2025-08-13 00:00:00'
              endDate: '2025-08-13 23:59:59'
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
                        deviceImei:
                          type: string
                        assetPrefix:
                          type: string
                        assetIdentifier:
                          type: string
                        driverId:
                          type: integer
                        driverName:
                          type: string
                        customerName:
                          type: string
                        alarmName:
                          type: string
                        alarmLatitude:
                          type: string
                        alarmLongitude:
                          type: string
                        alarmTime:
                          type: string
                        alarmFiles:
                          type: array
                          items:
                            type: string
                      x-apidog-orders:
                        - deviceImei
                        - assetPrefix
                        - assetIdentifier
                        - driverId
                        - driverName
                        - customerName
                        - alarmName
                        - alarmLatitude
                        - alarmLongitude
                        - alarmTime
                        - alarmFiles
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
                  - deviceImei: '12345678'
                    assetPrefix: '123'
                    assetIdentifier: IFU2718
                    driverId: 2
                    driverName: João Francisco
                    customerName: ''
                    alarmName: Distração
                    alarmLatitude: '-19.535233'
                    alarmLongitude: '-42.667904'
                    alarmTime: '2025-08-13 02:57:35'
                    alarmFiles:
                      - https://link-to-alarm.com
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
      x-apidog-folder: API/Alarmes
      x-apidog-status: released
      x-run-in-apidog: https://app.apidog.com/web/project/922569/apis/api-20496434-run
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
