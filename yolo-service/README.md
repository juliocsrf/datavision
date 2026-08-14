# yolo-service — o YOLO próprio da DataVision

Serviço de inferência independente: recebe **frames** (as imagens extraídas dos vídeos/fotos dos alarmes) e devolve as detecções do **seu** modelo YOLO. O backend agrega por item de EPI (capacete, óculos, cinto) e **escala ao VLM só o que ficar abaixo da faixa** — o roteamento em faixas do blueprint.

## API

- `GET /health` → `{ok, pesos, classes, epi_pronto}` — o backend só usa o serviço quando `epi_pronto=true`
- `POST /inferir` (multipart `files[]`) → `{"resultados": [[{classe, confianca, bbox}] por frame]}`

## Rodar local

```bash
cd yolo-service
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
DV_YOLO_WEIGHTS=modelos/epi.pt .venv/bin/uvicorn app:app --port 8400
```

O backend descobre o serviço por `DV_YOLO_URL` (default `http://localhost:8400`).

## Rodar em nuvem (container)

```bash
docker build -t datavision-yolo .
docker run -p 8400:8400 -v $PWD/modelos:/models -e DV_YOLO_WEIGHTS=/models/epi.pt datavision-yolo
```

Publique a imagem no seu registry e suba em **OCI Container Instances** (referência do blueprint), Cloud Run ou ECS Fargate. Depois aponte o backend: `DV_YOLO_URL=https://seu-endpoint:8400`.

## Treinar o modelo de EPI (caminho recomendado)

O serviço precisa de um `.pt` com classes de EPI. Sem ele, sobe com `epi_pronto=false` e o backend segue pelo VLM — nada quebra.

1. Datasets abertos no Roboflow Universe: busque `hard hat detection`, `safety glasses`, `seatbelt detection` (exportar em formato YOLO).
2. Treino (US-18 do blueprint):
   ```bash
   pip install ultralytics
   yolo train model=yolo11n.pt data=epi.yaml epochs=80 imgsz=640
   ```
3. Valide com imagens reais da frota (ângulo interno JC450/JC400AD) — meta do blueprint: mAP@50 ≥ 0,85 (capacete) e ≥ 0,75 (cinto).
4. Copie `best.pt` para `modelos/epi.pt` e reinicie o serviço.

Nomes de classe reconhecidos pelo backend (mapa em `backend/app/analyzers.py`, `YOLO_CLASS_MAP`): `helmet/hardhat/no-helmet/head`, `glasses/goggles`, `seatbelt/no-seatbelt` e equivalentes em pt-BR (`com_capacete/sem_capacete`, ...). Classes diferentes? Ajuste o mapa.
