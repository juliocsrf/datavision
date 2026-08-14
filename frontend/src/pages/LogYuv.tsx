import { useEffect, useState } from "react";
import { ShieldAlert, RefreshCw } from "lucide-react";
import { api, dt } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// recusado (nunca entrou) = vermelho · ignorado (ack 200, sem processar) = âmbar · duplicado = cinza
const MOTIVOS: Record<string, { rotulo: string; tipo: "recusado" | "ignorado" | "info" }> = {
  token_invalido: { rotulo: "Token inválido", tipo: "recusado" },
  assinatura_invalida: { rotulo: "Assinatura inválida", tipo: "recusado" },
  webhook_key_invalida: { rotulo: "Webhook key inválida", tipo: "recusado" },
  corpo_grande: { rotulo: "Corpo acima do limite", tipo: "recusado" },
  imei_nao_cadastrado: { rotulo: "IMEI não cadastrado", tipo: "ignorado" },
  imagem_descartada: { rotulo: "Imagem descartada", tipo: "ignorado" },
  canal_nao_liberado: { rotulo: "Canal não liberado", tipo: "ignorado" },
  nome_fora_padrao: { rotulo: "Nome fora do padrão", tipo: "ignorado" },
  alarme_nao_mapeado: { rotulo: "Alarme não mapeado", tipo: "ignorado" },
  video_nao_dms: { rotulo: "Vídeo frontal (não-DMS)", tipo: "ignorado" },
  empresa_suspensa: { rotulo: "Empresa suspensa", tipo: "ignorado" },
  duplicado: { rotulo: "Duplicado (retransmissão)", tipo: "info" },
};
const VARIANTE: Record<string, any> = { recusado: "destructive", ignorado: "warning", info: "muted" };

export function LogYuv() {
  const [d, setD] = useState<any>(null);
  const [filtro, setFiltro] = useState<string>("");
  const [auto, setAuto] = useState(true);

  const load = (m = filtro) => api.ingestLog(m || undefined).then(setD).catch(() => {});
  useEffect(() => { load(); }, [filtro]);
  useEffect(() => {
    if (!auto) return;
    const t = setInterval(() => load(), 8000);
    return () => clearInterval(t);
  }, [auto, filtro]);

  if (!d) return null;
  const total = Object.values(d.total_por_motivo || {}).reduce((a: number, b: any) => a + b, 0);

  return (
    <div>
      <PageHeader
        title="Log YUV — recusados & ignorados"
        desc="Tudo que a API da YUV tentou mandar e não virou análise: recusas de segurança (401/413) e descartes de política (IMEI, canal, imagem, duplicado)."
        actions={
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" onClick={() => load()}><RefreshCw /> Atualizar</Button>
            <label className="flex items-center gap-1.5 text-[12.5px] text-muted-foreground">
              <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />
              auto (8s)
            </label>
          </div>
        }
      />

      {/* contadores por motivo (clicáveis = filtro) */}
      <div className="mb-5 flex flex-wrap gap-2">
        <button onClick={() => setFiltro("")}
          className={cn("rounded-md border px-2.5 py-1.5 text-[13px]",
            !filtro ? "border-primary/30 bg-primary/10 font-semibold text-primary" : "border-border text-muted-foreground hover:bg-secondary")}>
          Todos <span className="font-mono text-[11px]">{total}</span>
        </button>
        {Object.entries(d.total_por_motivo || {}).map(([m, n]: [string, any]) => {
          const meta = MOTIVOS[m] || { rotulo: m, tipo: "info" as const };
          return (
            <button key={m} onClick={() => setFiltro(filtro === m ? "" : m)}
              className={cn("rounded-md border px-2.5 py-1.5 text-[13px]",
                filtro === m ? "border-primary/30 bg-primary/10 font-semibold text-primary" : "border-border text-muted-foreground hover:bg-secondary")}>
              {meta.rotulo} <span className="font-mono text-[11px]">{n}</span>
            </button>
          );
        })}
      </div>

      {d.linhas.length === 0 ? (
        <Card className="flex flex-col items-center gap-3 p-16 text-center">
          <ShieldAlert className="h-8 w-8 text-muted-foreground" />
          <div className="text-[15px] font-medium">Nada recusado ou ignorado{filtro ? " nesse filtro" : ""}</div>
          <p className="text-sm font-light text-muted-foreground">Tudo que a YUV mandou virou caso/análise.</p>
        </Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-border text-left font-mono text-[11px] uppercase tracking-wide text-muted-foreground">
                <th className="px-4 py-2.5">Quando</th>
                <th className="px-3 py-2.5">Motivo</th>
                <th className="px-3 py-2.5">HTTP</th>
                <th className="px-3 py-2.5">Endpoint</th>
                <th className="px-3 py-2.5">IMEI</th>
                <th className="px-3 py-2.5">Detalhe / arquivo</th>
              </tr>
            </thead>
            <tbody>
              {d.linhas.map((l: any) => {
                const meta = MOTIVOS[l.motivo] || { rotulo: l.motivo, tipo: "info" as const };
                return (
                  <tr key={l.id} className="border-b border-border/55 last:border-b-0">
                    <td className="whitespace-nowrap px-4 py-2.5 font-mono text-xs text-muted-foreground">{dt(l.em)}</td>
                    <td className="px-3 py-2.5"><Badge variant={VARIANTE[meta.tipo]}>{meta.rotulo}</Badge></td>
                    <td className="px-3 py-2.5 font-mono text-xs text-muted-foreground">{l.http}</td>
                    <td className="px-3 py-2.5 font-mono text-xs text-muted-foreground">{l.endpoint}</td>
                    <td className="px-3 py-2.5 font-mono text-xs">{l.imei || "—"}</td>
                    <td className="max-w-[420px] px-3 py-2.5">
                      <div className="truncate text-muted-foreground" title={`${l.detalhe || ""} ${l.arquivo || ""}`}>
                        {l.detalhe}{l.arquivo ? <span className="font-mono text-[11px]"> · {l.arquivo}</span> : null}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}

      <p className="mt-4 text-[12.5px] font-light text-muted-foreground">
        <b className="font-medium">Recusado</b> = nem entrou (401/413: token/assinatura/chave/corpo).{" "}
        <b className="font-medium">Ignorado</b> = recebemos com ack 200 (contrato YUV) mas não processamos
        (IMEI fora dos grupos, canal não liberado, imagem descartada, nome fora do padrão).{" "}
        <b className="font-medium">Duplicado</b> = retransmissão idempotente da YUV.
      </p>
    </div>
  );
}
