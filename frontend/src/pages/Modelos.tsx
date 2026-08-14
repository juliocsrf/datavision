import { useEffect, useState } from "react";
import { Boxes, Sparkles, ArrowRight, GraduationCap, RefreshCw, GitCompareArrows, Database, Download, Wand2 } from "lucide-react";
import { api, ROTULOS } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const statusVariant: Record<string, any> = { producao: "success", shadow: "warning", arquivada: "muted" };
const statusRotulo: Record<string, string> = { producao: "Produção", shadow: "Shadow", arquivada: "Arquivada" };
const etapaRotulo: Record<string, string> = { pre_filtro: "Pré-filtro", vlm: "VLM", regras: "Regras" };

export function Modelos() {
  const [m, setM] = useState<any>(null);
  const [msg, setMsg] = useState("");
  const load = () => api.modelos().then(setM).catch(() => {});
  useEffect(() => { load(); }, []);
  if (!m) return null;

  const ap = m.aprendizado || {};
  const pct = ap.limiar_retreino ? Math.min(100, (ap.rotulos_desde_ultimo_treino / ap.limiar_retreino) * 100) : 0;
  const porEtapa = (etapa: string) => m.modelos.filter((x: any) => x.etapa === etapa);

  const retreinar = () => {
    setMsg("retreinando a cadeia inteira (MediaPipe + YOLO + prompt)…");
    api.retreinarTudo()
      .then((r) => {
        const mp = r.mediapipe?.ok ? "MediaPipe recalibrado" : `MediaPipe: ${r.mediapipe?.motivo || "prévia"}`;
        const yo = r.yolo?.ok ? `YOLO treinando em background (${r.yolo.rotulos} caixas)` : `YOLO: ${r.yolo?.motivo}`;
        const pr = r.prompt_vlm?.ok ? `prompt ${r.prompt_vlm.versao} em shadow` : `prompt: ${r.prompt_vlm?.motivo || "sem rótulos"}`;
        setMsg(`${mp} · ${yo} · ${pr}`); load();
      })
      .catch((e) => setMsg(e.message));
  };
  const recalibrarFacial = () => {
    setMsg("recalibrando limiares faciais com os rótulos do VLM…");
    api.recalibrarFacial()
      .then((r) => {
        if (r.ok === false) return setMsg(r.motivo || "falhou");
        const reg = r.detalhe?._registrado;
        setMsg(reg ? `Recalibração: ${reg}` : "Recalibração concluída — dados ainda insuficientes p/ nova versão (prévia gerada)");
        load();
      })
      .catch((e) => setMsg(e.message));
  };
  const exportar = () => {
    setMsg("exportando dataset YOLO (a imagem volta rotulada p/ treino)…");
    api.exportarDataset()
      .then((r) => {
        setMsg(r.ok ? `Dataset YOLO gerado: ${r.rotulos} rótulo(s) [${Object.entries(r.por_classe || {}).map(([k, v]) => `${k}:${v}`).join(", ") || "—"}] em ${r.dir}` : (r.motivo || "sem exemplos"));
        load();
      })
      .catch((e) => setMsg(e.message));
  };
  const promover = (id: number) =>
    api.promover(id)
      .then((r) => { setMsg(r.aviso || `${r.key} ${r.versao} promovido a produção`); load(); })
      .catch((e) => {
        // guard-rail (409): promoção é decisão humana — confirma e força
        if (String(e.message).includes("guard-rail") &&
            confirm(`${e.message}\n\nPromover mesmo assim?`)) {
          api.promover(id, true)
            .then((r) => { setMsg(r.aviso || `${r.key} ${r.versao} promovido (forçado)`); load(); })
            .catch((e2) => setMsg(e2.message));
        } else setMsg(e.message);
      });
  const toggleAudita = (v: boolean) => {
    api.vlmAuditaYolo(v)
      .then(() => { setMsg(v
        ? "VLM audita YOLO LIGADO — o VLM revê tudo (gera destilação; custa mais)"
        : "Desligado — o que o YOLO resolve morre no YOLO; VLM só nos escalados"); load(); })
      .catch((e) => setMsg(e.message));
  };

  return (
    <div>
      <PageHeader
        title="Modelos de IA"
        desc={m.observacao}
        actions={
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-border px-3 py-2">
              <Switch checked={!!m.vlm_audita_yolo} onCheckedChange={toggleAudita} />
              <span className="text-[13px] font-medium">VLM audita YOLO</span>
              <span className="font-mono text-[11px] text-muted-foreground">
                {m.vlm_audita_yolo ? "revê tudo" : "só escalados"}
              </span>
            </label>
            <Button variant="secondary" onClick={retreinar}><RefreshCw /> Retreinar tudo (YOLO+MediaPipe+prompt)</Button>
          </div>
        }
      />

      {msg && (
        <div className="mb-5 rounded-lg border border-primary/25 bg-primary/[0.07] px-4 py-3 text-sm text-primary">{msg}</div>
      )}

      {/* Cadeia: pré-filtro → VLM */}
      <div className="mb-6 grid items-stretch gap-0 lg:grid-cols-[minmax(0,1fr)_32px_minmax(0,1fr)]">
        <StageCard icon={Boxes} etapa="Etapa 1" titulo="YOLO próprio · nuvem" modelos={porEtapa("pre_filtro")} />
        <div className="hidden items-center justify-center lg:flex">
          <ArrowRight className="h-[18px] w-[18px] text-muted-foreground/60" />
        </div>
        <StageCard icon={Sparkles} etapa="Etapa 2" titulo="VLM · reanálise" modelos={porEtapa("vlm")} destaque />
      </div>

      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2.5">
            <GraduationCap className="h-[19px] w-[19px] text-primary" /> Aprendizado contínuo
          </CardTitle>
          <CardDescription className="max-w-[80ch]">
            Cada revisão humana vira rótulo. A cada {ap.limiar_retreino} revisões, uma nova versão do modelo é gerada
            automaticamente em shadow — os erros corrigidos entram como exemplos calibradores.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="mb-2.5 flex items-baseline justify-between gap-4">
            <span className="text-sm">
              <span className="font-mono font-medium text-foreground">
                {ap.rotulos_desde_ultimo_treino} / {ap.limiar_retreino}
              </span>{" "}
              revisões até o próximo retreino
            </span>
            <span className="font-mono text-[13px] text-muted-foreground">{ap.rotulos_total} rótulos no total</span>
          </div>
          <Progress value={pct} className="h-2.5" />
        </CardContent>
      </Card>

      <Destilacao dist={m.distilacao} onRecalibrar={recalibrarFacial} onExportar={exportar} />

      <Card className="overflow-hidden">
        <CardHeader>
          <CardTitle>Catálogo</CardTitle>
          <CardDescription>Todas as versões, ativas e arquivadas</CardDescription>
        </CardHeader>
        <Table className="min-w-[900px]">
          <TableHeader>
            <TableRow>
              <TableHead>Modelo</TableHead>
              <TableHead>Versão</TableHead>
              <TableHead>Etapa</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Detecções</TableHead>
              <TableHead className="text-right">Execuções</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {m.modelos.map((x: any) => (
              <TableRow key={x.id}>
                <TableCell className="font-mono text-[13px] font-medium text-foreground">{x.key}</TableCell>
                <TableCell className="font-mono text-[13px] text-muted-foreground">{x.versao}</TableCell>
                <TableCell className="text-[13px] text-muted-foreground">{etapaRotulo[x.etapa] || x.etapa}</TableCell>
                <TableCell>
                  <Badge variant={statusVariant[x.status]}>{statusRotulo[x.status] || x.status}</Badge>
                </TableCell>
                <TableCell className="text-[13px] text-muted-foreground">{(x.deteccoes || []).join(", ")}</TableCell>
                <TableCell className="text-right font-mono text-[13px] text-foreground">
                  {x.metricas?.execucoes ?? "—"}
                </TableCell>
                <TableCell className="text-right">
                  {x.status !== "producao" && (
                    <Button size="sm" variant="secondary" onClick={() => promover(x.id)}>Promover</Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}

function StageCard({ icon: Icon, etapa, titulo, modelos, destaque }: any) {
  return (
    <Card className="p-5">
      <div className="mb-4 flex items-center gap-2.5">
        <div className={"flex h-8 w-8 shrink-0 items-center justify-center rounded-lg " + (destaque ? "bg-primary/10" : "bg-secondary")}>
          <Icon className={"h-[17px] w-[17px] " + (destaque ? "text-primary" : "text-muted-foreground")} />
        </div>
        <div>
          <div className="text-xs font-medium text-muted-foreground">{etapa}</div>
          <div className="text-base font-semibold">{titulo}</div>
        </div>
      </div>
      {modelos.length === 0 ? (
        <div className="text-sm font-light text-muted-foreground">Nenhum modelo nesta etapa.</div>
      ) : (
        modelos.map((x: any) => (
          <div key={x.id} className="flex items-center justify-between gap-3 border-t border-border/55 py-3">
            <div className="min-w-0">
              <div className="font-mono text-[13px] font-medium text-foreground">{x.key} {x.versao}</div>
              <div className="mt-1 text-[13px] font-light text-muted-foreground">{(x.deteccoes || []).join(", ")}</div>
            </div>
            <Badge variant={statusVariant[x.status]}>{statusRotulo[x.status] || x.status}</Badge>
          </div>
        ))
      )}
    </Card>
  );
}

// Destilação: o VLM (professor) corrige o pré-filtro grátis (aluno) e gera dataset de retreino.
function Destilacao({ dist, onRecalibrar, onExportar }: { dist: any; onRecalibrar: () => void; onExportar: () => void }) {
  if (!dist) return null;
  const geral = dist.concordancia_geral;
  const dets = Object.entries(dist.por_deteccao || {}) as [string, any][];
  const comCaixa = Object.entries(dist.exemplos_com_caixa || {}) as [string, number][];
  const candidatos: string[] = dist.detectores_candidatos || [];
  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle className="flex items-center gap-2.5">
          <GitCompareArrows className="h-[19px] w-[19px] text-primary" /> Destilação — o VLM ensina o modelo grátis
        </CardTitle>
        <CardDescription className="max-w-[80ch]">
          O VLM faz a análise completa e corrige o pré-filtro (YOLO + MediaPipe). Cada divergência vira um
          exemplo de treino rotulado pelo VLM. Quanto mais o modelo grátis concorda com o VLM, menos o VLM pago é necessário.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="mb-5 grid gap-4 sm:grid-cols-3">
          <div className="rounded-lg border-t-2 border-t-primary pt-3">
            <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">Concordância YOLO↔VLM</div>
            <div className="mt-1 text-2xl font-semibold">{geral != null ? `${(geral * 100).toFixed(0)}%` : "—"}</div>
            <div className="font-mono text-[11px] text-muted-foreground">{dist.amostras_comparadas} comparações</div>
          </div>
          <div className="rounded-lg border-t-2 border-t-border pt-3">
            <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">Exemplos p/ retreino</div>
            <div className="mt-1 text-2xl font-semibold">{dist.exemplos_para_retreino}</div>
            <div className="font-mono text-[11px] text-muted-foreground">rotulados pelo VLM</div>
          </div>
          <div className="rounded-lg border-t-2 border-t-border pt-3">
            <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">Dataset c/ caixa</div>
            <div className="mt-1 text-2xl font-semibold">{dist.total_com_caixa ?? 0}</div>
            <div className="font-mono text-[11px] text-muted-foreground">imagens + box p/ YOLO</div>
          </div>
        </div>
        {dets.length > 0 && (
          <div className="flex flex-col gap-3">
            {dets.map(([det, s]) => (
              <div key={det}>
                <div className="mb-1 flex items-baseline justify-between text-[13px]">
                  <span>{ROTULOS[det] || det}</span>
                  <span className="font-mono text-muted-foreground">
                    {(s.concordancia * 100).toFixed(0)}% concordância · {s.amostras} amostra(s)
                  </span>
                </div>
                <Progress value={s.concordancia * 100} className="h-2" />
              </div>
            ))}
          </div>
        )}
        {/* Dataset rotulado (com caixa) — o "a imagem volta para treinar o YOLO" */}
        {comCaixa.length > 0 && (
          <div className="mt-5 rounded-lg border border-border bg-secondary/40 p-4">
            <div className="mb-2 flex items-center gap-2 text-[13px] font-semibold">
              <Database className="h-4 w-4 text-primary" /> Dataset de treino (rotulado pelo VLM, com caixa)
            </div>
            <div className="flex flex-wrap gap-2">
              {comCaixa.map(([det, n]) => (
                <Badge key={det} variant="muted">{ROTULOS[det] || det}: {n}</Badge>
              ))}
            </div>
            {candidatos.length > 0 && (
              <p className="mt-2.5 text-[13px] font-light text-muted-foreground">
                <span className="font-medium text-foreground">Novos detectores em formação:</span>{" "}
                {candidatos.map((d) => ROTULOS[d] || d).join(", ")} — hoje só o VLM decide; com volume, o YOLO grátis
                aprende a caixa e passa a detectar sozinho (o custo do VLM cai).
              </p>
            )}
          </div>
        )}

        {/* Retreino: recalibrar o facial e exportar o dataset YOLO */}
        <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-border pt-4">
          <span className="mr-1 text-[13px] font-medium text-muted-foreground">Retreino:</span>
          <Button variant="secondary" size="sm" onClick={onRecalibrar}>
            <Wand2 /> Recalibrar facial (sonolência/distração)
          </Button>
          <Button variant="secondary" size="sm" onClick={onExportar}>
            <Download /> Exportar dataset YOLO
          </Button>
        </div>

        <p className="mt-4 text-[13px] font-light text-muted-foreground">
          Baixa concordância = o modelo grátis ainda erra e o VLM corrige. O facial recalibra os limiares pelos
          rótulos do VLM (nova versão nasce em <b>shadow</b>, abaixo). O dataset YOLO exporta as imagens+caixas para
          treinar o detector offline — a promoção para produção é sempre manual (tabela abaixo).
        </p>
      </CardContent>
    </Card>
  );
}
