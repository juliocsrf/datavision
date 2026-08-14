import { useEffect, useRef, useState } from "react";
import { Card, CardHeader, CardTitle, CardDescription } from "./ui/card";

// Linguagem dos mostradores: DETECTADO (verde) / NÃO DETECTADO (vermelho).
// Cada detecção tem um alvo; este mapa diz qual veredito significa "alvo presente".
// EPIs: presente = conforme. Comportamentos (celular, fumar…): presente = infracao.
export const DETECTADO_QUANDO: Record<string, string> = {
  capacete: "conforme", oculos: "conforme", cinto: "conforme",
};

export const estadoDeteccao = (i: { deteccao: string; veredito: string }) =>
  i.veredito === "nao_visivel"
    ? "nao_visivel"
    : i.veredito === (DETECTADO_QUANDO[i.deteccao] || "infracao") ? "detectado" : "nao_detectado";

// Cor por estado — o mesmo código de cor em toda a plataforma (chaves antigas mantidas).
export const CORES: Record<string, string> = {
  detectado: "#12B76A",
  nao_detectado: "#F04438",
  nao_visivel: "#F79009",
  infracao: "#F04438",
  conforme: "#12B76A",
};
const LABEL: Record<string, string> = { detectado: "detectado", nao_detectado: "não detectado", nao_visivel: "não visível" };
const ROT: Record<string, string> = { capacete: "Capacete", oculos: "Óculos", cinto: "Cinto", celular: "Celular", sonolencia: "Sonolência", passageiro: "Passageiro", distracao: "Distração", fumar: "Fumar", camera_obstruida: "Câmera obstruída", fone: "Fone", comer_beber: "Comer/beber", maos_fora_volante: "Mãos fora do volante", motorista_ausente: "Motorista ausente" };

type Item = { deteccao: string; veredito: string; confianca: number; box_2d?: number[] | null };

/**
 * Pinta, sobre a grade de keyframes, a região onde a IA baseou cada veredito.
 * box_2d vem do VLM em [ymin,xmin,ymax,xmax] normalizado 0..1000.
 */
export function DetectionOverlay({
  src, itens, titulo = "Evidência", desc,
}: { src: string; itens: Item[]; titulo?: string; desc?: string }) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [dims, setDims] = useState({ w: 0, h: 0 });
  const [show, setShow] = useState(true);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setDims({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const comBox = itens.filter((i) => Array.isArray(i.box_2d) && i.box_2d.length === 4);

  return (
    <Card className="overflow-hidden">
      <CardHeader className="flex-row items-center justify-between gap-4 space-y-0">
        <div>
          <CardTitle>{titulo}</CardTitle>
          {desc && <CardDescription className="mt-1">{desc}</CardDescription>}
        </div>
        <div className="flex flex-wrap items-center gap-3.5">
          {Object.entries(LABEL).map(([k, v]) => (
            <span key={k} className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
              <span className="h-2 w-2 rounded-[2px]" style={{ background: CORES[k] }} />
              {v}
            </span>
          ))}
          <button
            onClick={() => setShow((s) => !s)}
            className="text-xs font-medium text-primary transition-colors hover:text-primary/80"
          >
            {show ? "ocultar caixas" : "mostrar caixas"}
          </button>
        </div>
      </CardHeader>

      <div ref={wrapRef} className="relative overflow-hidden bg-[#101126]">
        <img src={src} alt="grade de keyframes analisada" className="block w-full" />
        {show &&
          comBox.map((i, idx) => {
            const [ymin, xmin, ymax, xmax] = i.box_2d as number[];
            const cor = CORES[estadoDeteccao(i)] || "#71717a";
            return (
              <div
                key={idx}
                className="pointer-events-none absolute"
                style={{
                  left: (xmin / 1000) * dims.w,
                  top: (ymin / 1000) * dims.h,
                  width: ((xmax - xmin) / 1000) * dims.w,
                  height: ((ymax - ymin) / 1000) * dims.h,
                }}
              >
                <div className="absolute inset-0 rounded-sm" style={{ border: `2.5px solid ${cor}`, boxShadow: "0 0 0 1px rgba(0,0,0,.5)" }} />
                <div
                  className="absolute -top-[23px] -left-0.5 whitespace-nowrap rounded px-1.5 py-0.5 font-mono text-[11px] font-medium"
                  style={{ background: cor, color: "#101126" }}
                >
                  {ROT[i.deteccao] || i.deteccao} · {i.confianca}
                </div>
              </div>
            );
          })}
      </div>

      {comBox.length === 0 && (
        <div className="border-t border-border bg-[hsl(var(--surface-subtle))] px-5 py-3 text-xs font-light text-muted-foreground">
          Sem caixas retornadas para este caso — o veredito veio da grade inteira.
        </div>
      )}
    </Card>
  );
}
