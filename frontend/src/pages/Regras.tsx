import { useEffect, useState } from "react";
import { Upload, FlaskConical } from "lucide-react";
import { api } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export function Regras() {
  const [r, setR] = useState<any>(null);
  const [cfg, setCfg] = useState<any>(null);
  const [autor, setAutor] = useState("");
  const [msg, setMsg] = useState("");

  const load = () => api.regras().then((d) => { setR(d); setCfg(JSON.parse(JSON.stringify(d.config))); });
  useEffect(() => { load(); }, []);
  if (!r || !cfg) return null;

  const set = (det: string, patch: any) =>
    setCfg((c: any) => ({ ...c, deteccoes: { ...c.deteccoes, [det]: { ...c.deteccoes[det], ...patch } } }));

  const publicar = () =>
    api.publicarRegras(cfg, autor || "portal")
      .then((x) => { setMsg(`Política v${x.versao} publicada`); setTimeout(load, 600); })
      .catch((e) => setMsg(e.message));

  return (
    <div>
      <PageHeader
        title="Regras de negócio"
        desc={`Política v${r.versao} ativa. Publicar cria uma nova versão auditada, sem deploy.`}
        actions={
          <>
            <Input className="w-52" placeholder="seu e-mail" value={autor} onChange={(e) => setAutor(e.target.value)} />
            <Button variant="secondary"><FlaskConical /> Simular impacto</Button>
            <Button onClick={publicar}><Upload /> Publicar v{r.versao + 1}</Button>
          </>
        }
      />

      {msg && (
        <div className="mb-5 rounded-lg border border-primary/25 bg-primary/[0.07] px-4 py-3 text-sm text-primary">{msg}</div>
      )}

      <Card className="mb-7 overflow-hidden">
        <Table className="min-w-[900px]">
          <TableHeader>
            <TableRow>
              <TableHead>Detecção</TableHead>
              <TableHead>Ativa</TableHead>
              <TableHead className="text-right">Frames</TableHead>
              <TableHead className="text-right">Confirma acima de</TableHead>
              <TableHead className="text-right">Rejeita abaixo de</TableHead>
              <TableHead>Notificação</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {Object.entries(r.catalogo).map(([key, meta]: any) => {
              const d = cfg.deteccoes[key] || {};
              return (
                <TableRow key={key}>
                  <TableCell>
                    <div className="text-sm font-medium text-foreground">{meta.rotulo}</div>
                    <div className="mt-1 font-mono text-[11px] text-muted-foreground/80">
                      gatilhos: {(d.gatilhos || meta.gatilhos).join(", ")}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Switch checked={!!d.ativa} onCheckedChange={(v) => set(key, { ativa: v })} />
                  </TableCell>
                  <TableCell className="text-right">
                    <Input
                      type="number"
                      className="ml-auto h-9 w-16 text-right font-mono text-[13px]"
                      value={d.frames ?? 4}
                      onChange={(e) => set(key, { frames: +e.target.value })}
                    />
                  </TableCell>
                  <TableCell className="text-right">
                    <Input
                      type="number"
                      step="0.01"
                      className="ml-auto h-9 w-20 text-right font-mono text-[13px]"
                      value={d.faixas?.confirma ?? 0.85}
                      onChange={(e) => set(key, { faixas: { ...d.faixas, confirma: +e.target.value } })}
                    />
                  </TableCell>
                  <TableCell className="text-right">
                    <Input
                      type="number"
                      step="0.01"
                      className="ml-auto h-9 w-20 text-right font-mono text-[13px]"
                      value={d.faixas?.rejeita ?? 0.3}
                      onChange={(e) => set(key, { faixas: { ...d.faixas, rejeita: +e.target.value } })}
                    />
                  </TableCell>
                  <TableCell className="text-[13px] text-muted-foreground">{d.notificacao || "—"}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </Card>

      <section>
        <SectionHeader className="mb-4" title="Histórico de versões" desc="Cada publicação fica registrada com autor e data" />
        <div className="flex flex-wrap gap-2.5">
          {r.historico.map((h: any) => (
            <div
              key={h.versao}
              className={
                "flex items-center gap-2.5 rounded-lg border px-3.5 py-2.5 " +
                (h.ativa ? "border-success/25 bg-success/10" : "border-border bg-card")
              }
            >
              <span className={"font-mono text-[13px] font-medium " + (h.ativa ? "text-success" : "text-muted-foreground")}>
                v{h.versao}
              </span>
              <span className="h-3.5 w-px bg-border" />
              <span className="text-[13px] font-light text-muted-foreground">{h.autor}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
