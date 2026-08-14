import { useEffect, useState } from "react";
import { ArrowLeft, Coins, Gauge, Target, Boxes, Download, FileText, Mail, UserCheck } from "lucide-react";
import { api, dt, brl, ROTULOS } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { DetectionOverlay } from "@/components/DetectionOverlay";
import { PhaseFlow } from "@/components/PhaseFlow";
import { VeredictoBadge, TOM, estadoDeteccao } from "@/components/verdict";

export function CaseDetail({ id }: { id: string }) {
  const [c, setC] = useState<any>(null);
  useEffect(() => { api.caso(id).then(setC).catch(() => setC({ erro: true })); }, [id]);

  if (!c) return <div className="flex flex-col gap-4"><Skeleton className="h-9 w-72" /><Skeleton className="h-80 w-full" /></div>;
  if (c.erro) return <div className="text-destructive">Caso não encontrado.</div>;

  const meta = [
    ["Veículo", c.placa || c.imei],
    ["Alerta da câmera", c.alerta_camera?.nome || "—"],
    ["Motorista", c.motorista || "não identificado"],
    ["Quando", dt(c.gate_time || c.criado_em)],
    ["Câmera", c.camera],
    ["Velocidade", c.gps?.speed != null ? `${c.gps.speed} km/h` : "—"],
    ["Alarmes", `${c.alarmes_agregados} agregados`],
  ];

  return (
    <div>
      <a href="#resultados" className="mb-5 inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground">
        <ArrowLeft className="h-4 w-4" /> Resultados
      </a>

      {/* Cabeçalho: identidade do caso, veredito e metadados em pares label/valor legíveis */}
      <div className="mb-7 flex flex-wrap items-end justify-between gap-5 border-b border-border pb-6">
        <div>
          <div className="mb-2 flex items-center gap-2.5">
            <span className="font-mono text-xs text-muted-foreground">CASO C-{c.id}</span>
            <span className="h-3 w-px bg-border" />
            <VeredictoBadge v={c.veredito} />
            {c.revisao && (
              <span className="inline-flex h-6 items-center rounded border border-primary/25 bg-primary/10 px-2 text-xs font-semibold text-primary">
                Revisado por humano
              </span>
            )}
          </div>
          <h1>{c.deteccoes.map((d: string) => ROTULOS[d] || d).join(" · ")}</h1>
          <div className="mt-3.5 flex flex-wrap gap-x-5 gap-y-2">
            {meta.map(([label, value]) => (
              <div key={label as string} className="flex items-center gap-2">
                <span className="text-[13px] text-muted-foreground">{label}</span>
                <span className="font-mono text-[13px] font-medium text-foreground">{value as string}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="flex gap-2">
          {c.status === "concluido" && (
            <Button variant="secondary"
              title="Discorda do resultado? O caso volta à revisão e o rótulo humano retreina as IAs"
              onClick={() =>
                confirm("Enviar este caso para reavaliação humana?\nA revisão finalizada vira rótulo de retreino (YOLO/MediaPipe/prompt).") &&
                api.reavaliar(c.id).then(() => (location.hash = "#revisao"))
              }>
              <UserCheck /> Reavaliar
            </Button>
          )}
          <Button variant="secondary" onClick={() => {
            const url = c.amostra_url || c.grid_url
              || (c.midias || []).find((m: any) => m.tipo === "video" && m.url)?.url;
            if (!url) return;
            const a = document.createElement("a");
            a.href = url;
            a.download = `caso-${c.id}-evidencia.jpg`;
            document.body.appendChild(a); a.click(); a.remove();
          }}><Download /> Evidência</Button>
          <Button><FileText /> Gerar relatório</Button>
        </div>
      </div>

      <div className="mb-7 grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(212px,1fr))]">
        <Metric icon={Gauge} label="Latência total" value={`${((c.latencia_ms || 0) / 1000).toFixed(1)} s`} />
        <Metric icon={Coins} label="Custo total" value={brl(c.custo_brl)} />
        <Metric icon={Target} label="Confiança" value={c.confianca ?? "—"} />
        <Metric icon={Boxes} label="Decidido por" value={(c.modelo || "—").split(" ")[0]} mono />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-6">
          {c.grid_url && (
            <DetectionOverlay
              src={c.grid_url}
              itens={c.resultados || []}
              desc={`Grade de keyframes · câmera ${c.camera} · caixas retornadas pelo modelo`}
            />
          )}
          {!c.grid_url && (c.midias || []).some((m: any) => m.tipo === "video" && m.url) && (
            <Card className="p-4">
              <div className="mb-1 text-[15px] font-semibold">Vídeo do evento</div>
              <p className="mb-3 text-[13px] font-light text-muted-foreground">
                Caso sem grade (não chegou a ser analisado) — veja o vídeo bruto.
              </p>
              <div className="grid gap-3 md:grid-cols-2">
                {(c.midias || []).filter((m: any) => m.tipo === "video" && m.url).map((m: any) => (
                  <div key={m.id}>
                    <video controls preload="metadata" className="w-full rounded-lg border border-border" src={m.url} />
                    <div className="mt-1 font-mono text-[11px] text-muted-foreground">canal {m.canal} · {m.arquivo}</div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          <section>
            <SectionHeader
              className="mb-4"
              title="Itens avaliados"
              desc="Um veredito por item, com a evidência que o sustenta"
            />
            <div className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(248px,1fr))]">
              {(c.resultados || []).map((r: any, i: number) => {
                const t = TOM[estadoDeteccao(r)] || TOM.nao_visivel;
                return (
                  <Card key={i} className="overflow-hidden">
                    <div className="h-[3px]" style={{ background: t.dot }} />
                    <div className="p-[18px]">
                      <div className="flex items-center justify-between gap-2.5">
                        <span className="text-[15px] font-semibold">{ROTULOS[r.deteccao] || r.deteccao}</span>
                        <span
                          className="inline-flex h-[22px] items-center rounded border px-2 text-[11px] font-semibold"
                          style={{ background: t.bg, borderColor: t.bc, color: t.fg }}
                        >
                          {t.rotulo}
                        </span>
                      </div>
                      <p className="mt-2.5 text-sm font-light leading-relaxed text-muted-foreground">{r.evidencia}</p>
                      <div className="mt-3.5 flex gap-3.5 border-t border-border/55 pt-3 font-mono text-xs text-muted-foreground">
                        <span>conf {r.confianca}</span>
                        <span>{r.estagio}</span>
                      </div>
                    </div>
                  </Card>
                );
              })}
            </div>
          </section>

          {c.fases?.length > 0 && (
            <section>
              <SectionHeader
                className="mb-4"
                title="Cadeia de análise"
                desc="O que cada etapa decidiu, quanto custou e quanto demorou"
              />
              <PhaseFlow fases={c.fases} />
            </section>
          )}
        </div>

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Linha do tempo</CardTitle>
              <CardDescription>Do alerta recebido ao veredito publicado</CardDescription>
            </CardHeader>
            <CardContent>
              <ol className="flex flex-col">
                {(c.timeline || []).map((t: any, i: number) => (
                  <li key={i} className="grid grid-cols-[16px_minmax(0,1fr)] gap-3.5">
                    <div className="flex flex-col items-center">
                      <span className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full bg-primary" />
                      {i < (c.timeline.length - 1) && <span className="min-h-[14px] w-px flex-1 bg-border" />}
                    </div>
                    <div className="pb-[18px]">
                      <div className="text-sm font-medium">{t.label}</div>
                      <div className="mt-1 font-mono text-xs text-muted-foreground">{dt(t.ts)}</div>
                      {t.detalhe && <div className="mt-1 text-[13px] font-light text-muted-foreground">{t.detalhe}</div>}
                    </div>
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>

          {c.notificacoes?.length > 0 && (
            <Card className="bg-[hsl(var(--surface-subtle))]">
              <CardHeader className="border-b-0 pb-0">
                <CardTitle>Notificações enviadas</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3.5 pt-3.5">
                {c.notificacoes.map((n: any, i: number) => (
                  <div key={i} className="flex items-start gap-3">
                    <Mail className="mt-0.5 h-[18px] w-[18px] shrink-0 text-muted-foreground" />
                    <div className="min-w-0">
                      <div className="text-sm font-medium">{n.assunto}</div>
                      {n.para && <div className="mt-0.5 text-[13px] font-light text-muted-foreground">{n.para}</div>}
                      <div className="mt-1 font-mono text-xs text-muted-foreground">{dt(n.em)}</div>
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

function Metric({ icon: Icon, label, value, mono }: any) {
  return (
    <Card className="p-[18px]">
      <div className="flex items-center gap-2 text-[13px] font-medium text-muted-foreground">
        <Icon className="h-4 w-4" /> {label}
      </div>
      <div className={"mt-2.5 text-2xl font-semibold leading-tight tracking-tight " + (mono ? "font-mono text-lg" : "")}>
        {value}
      </div>
    </Card>
  );
}
