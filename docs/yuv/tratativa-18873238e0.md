# Tratativa

## OpenAPI Specification

```yaml
openapi: 3.0.1
info:
  title: ''
  description: ''
  version: 1.0.0
paths:
  /occurrence/{occurrenceId}/handle:
    post:
      summary: Tratativa
      deprecated: false
      description: Realiza a tratativa de uma ocorrência
      tags:
        - API/Ocorrências
        - ocorrencias
      parameters:
        - name: occurrenceId
          in: path
          description: ID da ocorrência
          required: true
          example: '154872'
          schema:
            type: string
      requestBody:
        content:
          application/json:
            schema:
              type: object
              properties:
                driverId:
                  type: integer
                  description: ID do motorista
                status:
                  type: string
                  description: Status da ocorrência
                observations:
                  type: string
                  description: Observação da ocorrência
              required:
                - driverId
                - status
                - observations
              x-apidog-orders:
                - driverId
                - status
                - observations
            example:
              driverId: 102
              status: withRisk
              observations: COM RISCO
      responses:
        '200':
          description: ''
          content:
            application/json:
              schema:
                type: object
                properties: {}
              example:
                data: true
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
      x-apidog-folder: API/Ocorrências
      x-apidog-status: released
      x-run-in-apidog: https://app.apidog.com/web/project/922569/apis/api-18873238-run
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
