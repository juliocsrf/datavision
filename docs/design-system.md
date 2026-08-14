# DataVision — Design System

Documento de referência para a plataforma nascer com o mesmo layout, tipografia e ícones da identidade e da apresentação institucional.

Esta é a identidade **tech** da DataVision: interface escura por padrão, tipografia geométrica, um único acento ciano e nenhum elemento decorativo. A régua é sempre a mesma — se um elemento não comunica estado, dado ou ação, ele sai.

---

## 1. Marca

### Símbolo — 3 lâminas

Três quadrados vazados de cantos levemente arredondados, deslocados na diagonal (para baixo e para a direita), com opacidade crescente até o da frente. Representa a mesma cena passando por camadas de processamento.

Construção (base 82px):

| Lâmina | Offset | Tamanho | Borda | Opacidade |
| --- | --- | --- | --- | --- |
| fundo | 0, 0 | 58×58 | 4px | 0.32 |
| meio | +12, +12 | 58×58 | 4px | 0.62 |
| frente | +24, +24 | 58×58 | 4px | 1.0 |

- `border-radius`: 4px na base 82px (escala proporcional: ~5% do lado).
- Espessura da borda escala com o símbolo: 4px em 82px, 3px em 48px, 8px em 168px.
- Abaixo de 32px de altura total, use apenas a lâmina da frente (as outras somem e viram sujeira).

### Wordmark

Duas linhas, caixa alta, `Sora 600`, `letter-spacing: -0.02em`, `line-height: 1.0`:

- `DATA` — cor de texto primária
- `VISION` — cor de acento

O wordmark nunca é usado em uma linha só. O símbolo fica à esquerda, alinhado verticalmente ao centro do bloco de duas linhas, com gap de aproximadamente 40% da altura do símbolo.

### Lockups

- **Completo** (símbolo + wordmark) — login, splash, header do produto, capa e fechamento de apresentação.
- **Só símbolo** — favicon, avatar, canto de tela interna, selo de parceiro.
- **Monocromático** — quando o fundo não permite o par de cores: tudo em `--dv-text` (fundo escuro) ou `--dv-accent-ink` (fundo claro).

### Não faça

Não incline, não aplique sombra ou glow, não troque a tipografia, não separe o wordmark do símbolo por mais de uma largura de símbolo, não coloque o lockup sobre imagem sem véu de contraste.

---

## 2. Cor

Um único acento. Nenhum gradiente decorativo — degradê existe apenas como véu funcional sobre imagem ou vídeo.

```css
:root {
  /* Fundos escuros (padrão da plataforma) */
  --dv-bg:            #08090B;  /* fundo raiz, telas de foco total */
  --dv-surface:       #0E1114;  /* superfície principal de tela */
  --dv-surface-2:     #131719;  /* cabeçalhos, barras, cartões */
  --dv-line:          #2A3239;  /* divisórias e bordas em fundo escuro */

  /* Fundos claros (relatórios, impressão, telas de leitura) */
  --dv-paper:         #F2F5F7;
  --dv-paper-line:    #C6CED6;
  --dv-ink:           #12171B;
  --dv-ink-2:         #44525E;  /* texto secundário em fundo claro */
  --dv-ink-3:         #5C6773;  /* labels e metadados em fundo claro */

  /* Texto em fundo escuro */
  --dv-text:          #F2F5F7;
  --dv-text-strong:   #FFFFFF;  /* títulos */
  --dv-text-2:        #9DAAB6;  /* corpo secundário */
  --dv-text-3:        #6F7D8A;  /* labels, metadados, rodapé */

  /* Acento */
  --dv-accent:        #4FD4E8;  /* acento em fundo escuro */
  --dv-accent-soft:   #8AE6F2;  /* hover em fundo escuro */
  --dv-accent-ink:    #0F7E93;  /* acento em fundo claro */
  --dv-accent-ink-2:  #0B5C6E;  /* texto de acento em fundo claro */
  --dv-accent-tint:   #9FCBD6;  /* borda/divisória de acento em fundo claro */

  /* Estado (uso restrito a status, nunca decorativo) */
  --dv-danger:        #FF6B6B;
  --dv-warning:       #E8B84F;
  --dv-success:       #4FE8A8;
}
```

**Regras de uso**

- `--dv-accent` marca o que é interativo, o dado em destaque e o caminho ativo. Nada mais.
- Em fundo claro, texto de acento em tamanho de corpo usa `--dv-accent-ink-2`; `--dv-accent` puro não tem contraste suficiente sobre papel.
- Cores de estado aparecem só onde há estado real (detecção negativa, fila travada, falha de ingestão). Não use vermelho como ênfase visual.
- Nunca dois acentos no mesmo componente.

---

## 3. Tipografia

Duas famílias, sem exceção.

```css
:root {
  --dv-font-display: 'Sora', system-ui, sans-serif;   /* títulos, números, marca */
  --dv-font-body:    'Sora', system-ui, sans-serif;   /* corpo de texto */
  --dv-font-mono:    'JetBrains Mono', ui-monospace, monospace; /* labels, dados, IDs */
}
```

Carregamento:

```html
<link href="https://fonts.googleapis.com/css2?family=Sora:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
```

### Escala — interface (base 16px)

| Papel | Tamanho | Peso | Tracking | Família |
| --- | --- | --- | --- | --- |
| Título de tela | 32px | 600 | -0.02em | Sora |
| Título de seção | 24px | 600 | -0.02em | Sora |
| Título de cartão | 18px | 600 | -0.01em | Sora |
| Corpo | 15px | 400 | 0 | Sora |
| Corpo secundário | 15px | 300 | 0 | Sora |
| Label / eyebrow | 12px | 400 | 0.14em, caixa alta | JetBrains Mono |
| Dado numérico, ID, confiança | 13px | 500 | 0.04em | JetBrains Mono |
| Métrica em destaque | 48–72px | 600 | -0.035em | Sora |

### Escala — apresentação (canvas 1920×1080)

| Papel | Tamanho | Peso |
| --- | --- | --- |
| Título de capa | 104px | 600 |
| Título de slide | 72px | 600 |
| Título de slide longo | 56–62px | 600 |
| Subtítulo | 36–44px | 300 |
| Título de coluna | 40–42px | 600 |
| Corpo de coluna | 30–32px | 300 |
| Eyebrow / label | 24px | 400, mono, 0.14em, caixa alta |
| Métrica gigante | 300px | 600, -0.04em |

Mínimo absoluto em slide: 24px.

### Regras

- Títulos em `600`. Nunca `700` — o peso bold da Sora fecha demais em tela.
- Corpo secundário e texto de apoio em `300`. Isso é o que dá o ar da identidade.
- Tracking negativo só em título; nunca em corpo.
- `text-wrap: pretty` em todo parágrafo e título com mais de uma linha.
- Mono é para o que a máquina diz: label de campo, ID de evento, timestamp, nível de confiança, nome de modelo, status. Nunca para frase corrida.

---

## 4. Layout e espaçamento

Escala de 4px. Use os degraus, não valores soltos.

```css
:root {
  --dv-s1: 4px;   --dv-s2: 8px;   --dv-s3: 12px;  --dv-s4: 16px;
  --dv-s5: 24px;  --dv-s6: 32px;  --dv-s7: 44px;  --dv-s8: 64px;
  --dv-s9: 96px;
  --dv-radius-sm: 3px;
  --dv-radius:    6px;
  --dv-radius-lg: 8px;
}
```

- **Alinhamento à esquerda.** Títulos e blocos partem da mesma margem. Centralização só no lockup de abertura e fechamento.
- **Sem caixas para estruturar.** A hierarquia vem de escala tipográfica, espaço em branco e, quando necessário, uma divisória de 1px (`--dv-line`) ou uma régua superior de 2px sobre a coluna.
- **Régua superior** é o marcador de coluna: `border-top: 2px solid` em `--dv-line` (neutro) ou no acento (coluna em destaque), com `padding-top` de `--dv-s6`.
- **Grid** de 12 colunas no produto, gap de `--dv-s5`. Em apresentação, colunas iguais com gap de 56–72px.
- **Raio** de 6px em cartões e campos, 3px em chips e badges, 8px em imagem grande e vídeo. Nada de pílula, exceto o toggle.
- **Sombra** só em imagem sobreposta a fundo claro (`0 18px 44px rgba(18,23,27,0.16)`) e em modal. Superfícies escuras se separam por cor, não por sombra.

### Densidade

Altura mínima de alvo de toque: 44px. Linha de tabela: 48px (densa) ou 56px (padrão). Nunca menos.

---

## 5. Ícones

**Phosphor Icons**, peso `regular` para uso geral e `bold` apenas em ícone dentro de botão primário. Nunca duotone, nunca fill, nunca mistura de pesos na mesma tela.

```html
<script src="https://unpkg.com/@phosphor-icons/web@2.1.1/src/regular/style.css"></script>
<i class="ph ph-shield-check"></i>
```

- Tamanhos: 16px (inline em texto), 20px (padrão de interface), 24px (barra de navegação), 32px (estado vazio).
- Traço óptico do Phosphor regular casa com o peso 400 da Sora; não escale ícone para além de 32px — acima disso use ilustração ou o símbolo da marca.
- Cor: herda do texto. Acento só quando o ícone representa ação ou estado ativo.
- Ícone sozinho como botão precisa de `aria-label`.

**Mapa canônico** — use sempre o mesmo ícone para o mesmo conceito:

| Conceito | Ícone |
| --- | --- |
| Evento / alerta | `ph-warning-circle` |
| Vídeo / mídia | `ph-video-camera` |
| Frame / imagem | `ph-image-square` |
| Modelo de visão | `ph-cube-transparent` |
| Fila de processamento | `ph-queue` |
| Confirmado / aprovado | `ph-check-circle` |
| Descartado / falso positivo | `ph-x-circle` |
| Revisão humana | `ph-user-focus` |
| Acurácia / métrica | `ph-target` |
| EPI / conformidade | `ph-shield-check` |
| Contagem de pessoas | `ph-users-three` |
| Motorista / fadiga | `ph-steering-wheel` |
| Veículo | `ph-truck` |
| Política / regra | `ph-sliders-horizontal` |
| Integração / API | `ph-plugs-connected` |
| Custo | `ph-currency-circle-dollar` |
| Relatório | `ph-file-text` |

---

## 6. Componentes

### Botão

| Variante | Fundo | Texto | Borda |
| --- | --- | --- | --- |
| Primário | `--dv-accent` | `--dv-bg` | — |
| Secundário | transparente | `--dv-text` | 1px `--dv-line` |
| Ghost | transparente | `--dv-text-2` | — |
| Perigo | transparente | `--dv-danger` | 1px `--dv-danger` |

- Altura 40px (padrão) / 44px (principal de tela). Padding horizontal `--dv-s5`. Raio `--dv-radius`.
- Texto em Sora 500, 15px, sem caixa alta.
- `:hover` primário → `--dv-accent-soft`. Secundário/ghost → fundo `rgba(79,212,232,0.08)`.
- `:active` → escurece um passo e `transform: translateY(1px)`.
- `:focus-visible` → `outline: 2px solid var(--dv-accent); outline-offset: 2px`.
- `:disabled` → `opacity: 0.45`, sem hover.

### Campo de formulário

Label em mono 12px caixa alta `--dv-text-3` acima do campo. Input com fundo `--dv-bg`, borda 1px `--dv-line`, raio `--dv-radius`, altura 40px, texto Sora 400 15px. Foco: borda `--dv-accent` + `outline` de foco. Erro: borda `--dv-danger` e mensagem em 13px `--dv-danger` abaixo.

### Cartão

Fundo `--dv-surface-2`, sem borda, raio `--dv-radius`, padding `--dv-s5`. Estrutura: eyebrow mono → título Sora 600 18px → corpo 15px `--dv-text-2` → metadados mono 13px `--dv-text-3`. Cartão clicável ganha borda 1px `--dv-line` que vira `--dv-accent` no hover.

### Badge de status

Altura 24px, padding `0 --dv-s3`, raio `--dv-radius-sm`, mono 12px caixa alta tracking `0.08em`. Fundo é o tint 12% da cor de estado, texto na cor de estado. Estados: confirmado (`--dv-success`), descartado (`--dv-danger`), em fila (`--dv-text-3`), em revisão (`--dv-warning`), processado (`--dv-accent`).

### Chip de confiança

Mono 13px `500`. Formato `MODELO · 0.97`. Fundo `--dv-accent` com texto `--dv-bg` quando acima do limiar; fundo `--dv-danger` com texto `--dv-bg` quando abaixo. Raio `--dv-radius-sm`, padding `4px 10px`.

### Caixa de detecção (overlay sobre frame)

Borda 3–4px na cor do resultado (acento quando conforme, `--dv-danger` quando não conforme), raio `--dv-radius-sm`, sem preenchimento. O chip de confiança ancora no canto superior esquerdo, deslocado para fora da caixa.

### Tabela

Cabeçalho em mono 12px caixa alta `--dv-text-3`, sem fundo. Linhas separadas por 1px `--dv-line`. Célula em Sora 400 15px; primeira coluna em `500`. Coluna de destaque recebe régua superior no acento. Sem zebra, sem borda externa.

### Navegação

Barra de 64px, fundo `--dv-surface-2`, lockup completo à esquerda em 28px de altura, itens em Sora 400 15px `--dv-text-2`; item ativo em `--dv-text` com régua de 2px `--dv-accent` embaixo.

### Modal

Backdrop `rgba(8,9,11,0.72)`. Painel `--dv-surface-2`, raio `--dv-radius-lg`, largura máxima 560px, padding `--dv-s7`, sombra `0 40px 90px rgba(0,0,0,0.55)`. Título Sora 600 24px, ações alinhadas à direita.

### Imagem, vídeo e mídia

- Raio `--dv-radius-lg`, sem borda.
- Vídeo e imagem de operação usam `object-fit: contain` quando o conteúdo importa inteiro; `cover` com `object-position: top left` em thumbnail de tela de produto.
- Texto sobre mídia exige véu: degradê linear da cor de fundo (opacidade 0.95 → 0) cobrindo no máximo 35% da altura, do lado onde o texto está. Nunca texto direto sobre frame.

---

## 7. Movimento

Uma curva, três durações. Animação comunica ordem de leitura e mudança de estado — nunca chama atenção para si.

```css
:root {
  --dv-ease:     cubic-bezier(0.22, 0.7, 0.25, 1);
  --dv-fast:     150ms;  /* hover, foco, toggle */
  --dv-base:     280ms;  /* entrada de painel, troca de aba */
  --dv-enter:    500ms;  /* entrada em cascata de conteúdo */
}
```

**Entrada em cascata** — o padrão de abertura de tela e de slide: `opacity 0 → 1` com `translateY(20px) → 0`, `--dv-enter` com a curva padrão, atraso de 90ms entre elementos irmãos, no máximo quatro degraus.

**Regras**

- Nada pisca, pulsa em loop ou flutua sem motivo.
- Transição de cor e borda em `--dv-fast`; transição de layout em `--dv-base`.
- `prefers-reduced-motion: reduce` desliga translação e cascata, mantendo só a mudança de opacidade.
- Em impressão e exportação, toda animação é congelada no estado final.

---

## 8. Voz

- Português direto, sem jargão de marketing e sem superlativo.
- Frases curtas. Uma ideia por frase.
- Label de interface é substantivo, não instrução: "Modelos ativos", não "Gerencie seus modelos".
- Número sempre com unidade e recorte: "97% de assertividade nos alertas", não "97% de acurácia".
- Nunca prometa o que o modelo não mede. Se o dado é amostrado, diga que é amostrado.
- Sem emoji na interface e em material institucional.

---

## 9. Checklist de nova tela

1. Fundo é `--dv-surface` (escuro) ou `--dv-paper` (leitura/relatório)? Não invente um terceiro.
2. Título alinhado à margem esquerda, com eyebrow em mono acima?
3. Existe exatamente um uso de acento por hierarquia — o que é interativo ou o dado em destaque?
4. Nenhuma caixa foi usada só para agrupar? Espaço em branco e régua resolvem?
5. Todo ícone vem do mapa canônico, no peso regular?
6. Alvos de toque com 44px, corpo de texto com 15px ou mais?
7. Estados de hover, foco visível e desabilitado definidos?
8. Cascata de entrada com no máximo quatro degraus?
9. Texto sobre mídia tem véu de contraste?
10. O lockup aparece uma vez, no lugar certo, sem competir com o conteúdo?
