# frontend — Portal DataVision

Portal do cliente em **React + TypeScript + Vite + Tailwind + shadcn/ui**. O build sai
direto para `backend/app/static/portal/`, servido pelo FastAPI em `/portal/`.

## Desenvolver

```bash
npm install
npm run dev      # http://localhost:5273 (proxy /api → :8300)
```

## Build (o backend serve o resultado)

```bash
npm run build
```

## Estrutura (`src/`)

| Pasta | O que é |
|---|---|
| `components/ui/` | componentes shadcn/ui (button, card, badge, table, select, switch…) |
| `components/` | `Logo`, `DetectionOverlay` (caixas coloridas sobre os frames), `PhaseFlow` (fluxo YOLO→VLM), `AppShell` (navegação), `verdict` (badges) |
| `pages/` | Overview, Resultados, CaseDetail, Regras, Grupos, **Automacoes**, Modelos, Revisao, Qualidade, Auditoria |
| `lib/` | `api.ts` (cliente da API), `utils.ts` |
| `App.tsx` | roteador por hash (leve, sem react-router) |

## Identidade

Segue o [design system](../docs/design-system.md): dark-first, acento ciano `#4FD4E8`,
Sora + JetBrains Mono, logo das 3 lâminas. Os tokens do shadcn/ui estão mapeados nas
cores da marca em `src/index.css`.

## Cor por veredito (debug visual)

`infração` = vermelho · `conforme` = verde · `não visível` = âmbar. O mesmo código de cor
nas caixas de detecção, nos chips e nas bordas dos cartões (`components/DetectionOverlay.tsx`).
