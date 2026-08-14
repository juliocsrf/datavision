import { Boxes, Sparkles, Check, ArrowUpRight, Ban } from "lucide-react";
import { CORES, estadoDeteccao } from "./DetectionOverlay";
import { brl } from "@/lib/api";
import { Card } from "./ui/card";

const ROT: Record<string, string> = { capacete: "Capacete", oculos: "Óculos", cinto: "Cinto", celular: "Celular", sonolencia: "Sonolência", passageiro: "Passageiro", distracao: "Distração" };

type Fase = {
  fase: string; modelo: string; status: string; detalhe: string;
  latencia_ms: number; custo_brl: number;
  resolvidos?: string[]; escalados?: string[];
  itens: { deteccao: string; veredito: string; confianca: number }[];
};

/** Fluxo explícito da cadeia: YOLO → VLM, com custo e latência de cada fase. */
export function PhaseFlow({ fases }: { fases: Fase[] }) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {fases.map((f, idx) => <FaseCard key={idx} f={f} n={idx + 1} />)}
    </div>
  );
}

function FaseCard({ f, n }: { f: Fase; n: number }) {
  const isYolo = f.fase === "yolo";
  const inativo = f.status === "indisponivel" || f.status === "erro";
  const Icon = isYolo ? Boxes : Sparkles;

  return (
    <Card className="p-5">
      <div className="mb-3 flex items-center gap-2.5">
        <div className={"flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-[7px] " + (isYolo ? "bg-secondary" : "bg-primary/10")}>
          <Icon className={"h-4 w-4 " + (isYolo ? "text-muted-foreground" : "text-primary")} />
        </div>
        <div>
          <div className="text-xs font-medium text-muted-foreground">Etapa {n}</div>
          <div className="text-[15px] font-semibold">{isYolo ? "YOLO próprio" : "VLM"}</div>
        </div>
      </div>

      <div className="font-mono text-xs text-muted-foreground">{f.modelo}</div>
      <p className="mt-2 text-sm font-light leading-relaxed text-muted-foreground">{f.detalhe}</p>

      {!inativo && f.itens.length > 0 && (
        <div className="mt-3.5 flex flex-col gap-2">
          {f.itens.map((it, i) => {
            const escalado = isYolo && f.escalados?.includes(it.deteccao);
            return (
              <div key={i} className="flex items-center justify-between gap-2 text-[13px]">
                <span className="flex items-center gap-2">
                  <span className="h-[7px] w-[7px] rounded-[2px]" style={{ background: escalado ? CORES.nao_visivel : CORES[estadoDeteccao(it)] || "#71717a" }} />
                  {ROT[it.deteccao] || it.deteccao}
                </span>
                <span className="flex items-center gap-1 font-mono text-xs text-muted-foreground">
                  {escalado ? (
                    <><ArrowUpRight className="h-3 w-3" /> escalou {it.confianca}</>
                  ) : (
                    <><Check className="h-3 w-3" /> {it.veredito} {it.confianca}</>
                  )}
                </span>
              </div>
            );
          })}
        </div>
      )}

      {inativo && (
        <div className="mt-3.5 flex items-center gap-1.5 text-[13px] text-muted-foreground">
          <Ban className="h-3.5 w-3.5" /> {f.status === "indisponivel" ? "não configurado" : "erro"}
        </div>
      )}

      <div className="mt-3.5 flex gap-4 border-t border-border/55 pt-3 font-mono text-xs text-muted-foreground">
        <span>{f.latencia_ms} ms</span>
        <span>{f.custo_brl > 0 ? brl(f.custo_brl) : "R$ 0"}</span>
      </div>
    </Card>
  );
}
