import { useEffect, useState, useCallback } from "react";
import { Check, CheckCircle2, SkipForward, UserCheck } from "lucide-react";
import { api, dt, ROTULOS } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { DetectionOverlay } from "@/components/DetectionOverlay";
import { TOM, DETECTADO_QUANDO, estadoDeteccao } from "@/components/verdict";
import { cn } from "@/lib/utils";

// Linguagem do revisor: DETECTADO / NÃO DETECTADO (mapeia para o veredito interno
// de cada detecção — EPI presente = conforme; comportamento presente = infracao).
const opcoesDe = (det: string) => {
  const quandoDetectado = DETECTADO_QUANDO[det] || "infracao";
  const quandoNao = quandoDetectado === "conforme" ? "infracao" : "conforme";
  return [
    { v: quandoDetectado, label: "Detectado", tom: "detectado" },
    { v: quandoNao, label: "Não detectado", tom: "nao_detectado" },
    { v: "nao_visivel", label: "Não visível", tom: "nao_visivel" },
  ];
};

const ESTADO_TXT: Record<string, string> = {
  detectado: "detectado", nao_detectado: "não detectado", nao_visivel: "não visível",
};

const ATALHOS = [
  { k: "Enter", label: "finaliza" },
  { k: "S", label: "pula" },
];

export function Revisao() {
  const [fila, setFila] = useState<any[]>([]);
  const [idx, setIdx] = useState(0);
  const [caso, setCaso] = useState<any>(null);
  const [correcoes, setCorrecoes] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");

  const carregarFila = useCallback(() => {
    api.revisao().then((f) => { setFila(f); setIdx((i) => Math.min(i, Math.max(0, f.length - 1))); });
  }, []);
  useEffect(() => { carregarFila(); }, [carregarFila]);

  const atual = fila[idx];
  useEffect(() => {
    if (!atual) { setCaso(null); return; }
    api.caso(atual.id).then((c) => {
      setCaso(c);
      const init: Record<string, string> = {};
      (c.resultados || []).forEach((r: any) => (init[r.deteccao] = r.veredito));
      setCorrecoes(init);
    });
  }, [atual?.id]);

  const finalizar = useCallback(() => {
    if (!atual) return;
    const itens = Object.entries(correcoes).map(([deteccao, veredito]) => ({ deteccao, veredito }));
    // decisão do caso deriva dos itens: qualquer infração presente → confirmado
    const decisao = itens.some((i) => i.veredito === "infracao") ? "confirmado" : "rejeitado";
    api.decidir(atual.id, { decisao, autor: "analista", itens }).then((r) => {
      setMsg("Revisão finalizada — rótulos enviados à fila de dataset de treinamento"
        + (r.retreino?.ok ? ` · retreino disparado: ${r.retreino.modelo} ${r.retreino.versao} em shadow` : ""));
      const nova = fila.filter((_, i) => i !== idx);
      setFila(nova);
      setIdx((i) => Math.min(i, Math.max(0, nova.length - 1)));
    });
  }, [atual, correcoes, fila, idx]);

  const pular = () => setIdx((i) => (i + 1) % Math.max(fila.length, 1));

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (!fila.length) return;
      if (e.key === "Enter") finalizar();
      if (e.key === "s" || e.key === "S") pular();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [finalizar, fila.length]);

  return (
    <div>
      <PageHeader
        title="Revisão humana"
        desc="Marque cada detecção como detectado / não detectado e finalize — a revisão vira rótulo ground-truth na fila de dataset de treinamento."
        actions={
          <div className="flex items-center gap-2">
            {ATALHOS.map((a) => (
              <span key={a.k} className="inline-flex h-[30px] items-center gap-2 rounded-md bg-secondary px-2.5 text-[13px] text-muted-foreground">
                <kbd className="rounded border border-border bg-card px-1.5 font-mono text-[11px] font-medium text-foreground">{a.k}</kbd>
                {a.label}
              </span>
            ))}
          </div>
        }
      />

      {msg && (
        <div className="mb-5 rounded-lg border border-primary/25 bg-primary/[0.07] px-4 py-3 text-sm text-primary">{msg}</div>
      )}

      {fila.length === 0 ? (
        <Card className="flex flex-col items-center gap-3 p-16 text-center">
          <UserCheck className="h-8 w-8 text-muted-foreground" />
          <div className="text-[15px] font-medium">Fila vazia</div>
          <p className="text-sm font-light text-muted-foreground">Nenhum caso incerto aguardando revisão.</p>
        </Card>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[288px_minmax(0,1fr)]">
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-2.5 border-b border-border bg-[hsl(var(--surface-subtle))] px-4 py-3.5">
              <span className="text-sm font-semibold">Fila</span>
              <span className="font-mono text-xs text-muted-foreground">{fila.length} casos</span>
            </div>
            {fila.map((c, i) => (
              <button
                key={c.id}
                onClick={() => setIdx(i)}
                className={cn(
                  "flex w-full flex-col items-start gap-1 border-b border-border/55 border-l-[3px] px-4 py-3.5 text-left transition-colors last:border-b-0",
                  i === idx
                    ? "border-l-primary bg-primary/[0.07]"
                    : "border-l-transparent hover:bg-secondary/60"
                )}
              >
                <span className={cn("text-sm", i === idx ? "font-semibold" : "font-medium")}>
                  {(c.deteccoes || []).map((d: string) => ROTULOS[d] || d).join(", ")}
                </span>
                <span className="font-mono text-xs text-muted-foreground">
                  {c.placa || c.imei} · {dt(c.criado_em)}
                </span>
              </button>
            ))}
          </Card>

          <div className="flex flex-col gap-5">
            {!caso?.grid_url && (caso?.midias || []).some((m: any) => m.tipo === "video" && m.url) && (
              <Card className="p-4">
                <div className="mb-1 text-[15px] font-semibold">Vídeo do evento</div>
                <p className="mb-3 text-[13px] font-light text-muted-foreground">
                  Caso sem grade (não chegou a ser analisado) — avalie pelo vídeo bruto.
                </p>
                <div className="grid gap-3 md:grid-cols-2">
                  {(caso.midias || []).filter((m: any) => m.tipo === "video" && m.url).map((m: any) => (
                    <div key={m.id}>
                      <video controls preload="metadata" className="w-full rounded-lg border border-border" src={m.url} />
                      <div className="mt-1 font-mono text-[11px] text-muted-foreground">canal {m.canal} · {m.arquivo}</div>
                    </div>
                  ))}
                </div>
              </Card>
            )}
            {caso?.grid_url && (
              <DetectionOverlay
                src={caso.grid_url}
                itens={caso.resultados || []}
                titulo={`Caso C-${caso.id} · ${caso.placa || caso.imei}`}
                desc={`${caso.motorista || "motorista não identificado"} · câmera ${caso.camera} · ${dt(caso.criado_em)}`}
              />
            )}

            <div className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(248px,1fr))]">
              {(caso?.resultados || []).map((r: any) => (
                <Card key={r.deteccao} className="p-[18px]">
                  <div className="mb-3.5 flex items-baseline justify-between gap-2.5">
                    <span className="text-[15px] font-semibold">{ROTULOS[r.deteccao] || r.deteccao}</span>
                    <span className="font-mono text-xs text-muted-foreground">
                      IA: {ESTADO_TXT[estadoDeteccao(r)]} · {r.confianca}
                    </span>
                  </div>
                  <div className="flex flex-col gap-1.5">
                    {opcoesDe(r.deteccao).map((opt) => {
                      const sel = correcoes[r.deteccao] === opt.v;
                      const t = TOM[opt.tom];
                      return (
                        <button
                          key={opt.v}
                          onClick={() => setCorrecoes((c) => ({ ...c, [r.deteccao]: opt.v }))}
                          className={cn(
                            "flex min-h-[38px] w-full items-center gap-2.5 rounded-[7px] border px-3 text-sm transition-colors",
                            sel ? "font-semibold" : "border-border font-normal text-muted-foreground hover:bg-secondary"
                          )}
                          style={sel ? { background: t.bg, borderColor: t.bc, color: t.fg } : undefined}
                        >
                          <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: t.dot, opacity: sel ? 1 : 0.35 }} />
                          <span className="flex-1 text-left">{opt.label}</span>
                          {sel && <Check className="h-3.5 w-3.5" />}
                        </button>
                      );
                    })}
                  </div>
                </Card>
              ))}
            </div>

            <div className="flex flex-wrap gap-3 rounded-[10px] border border-border bg-[hsl(var(--surface-subtle))] p-5">
              <Button size="lg" className="flex-1" onClick={finalizar}>
                <CheckCircle2 /> Revisão finalizada
                <kbd className="ml-1 font-mono text-[11px] font-normal opacity-60">Enter</kbd>
              </Button>
              <Button variant="secondary" size="lg" onClick={pular}>
                <SkipForward /> Pular
                <kbd className="ml-1 font-mono text-[11px] font-normal opacity-60">S</kbd>
              </Button>
            </div>
            <p className="-mt-2 text-[12.5px] font-light text-muted-foreground">
              Ao finalizar, os itens marcados viram rótulos ground-truth (fila de dataset de treinamento)
              e o caso é decidido: alguma infração detectada → infração; nada detectado → sem infração.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
