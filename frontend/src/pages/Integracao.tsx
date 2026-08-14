import { useEffect, useState } from "react";
import {
  Webhook, KeyRound, ShieldCheck, Send, RefreshCw, Copy, Check,
  ExternalLink, ArrowLeftRight, Lock,
} from "lucide-react";
import { api, dt } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const POLITICAS: Record<string, string> = {
  confirmado: "Só infrações confirmadas",
  confirmado_incerto: "Confirmadas + incertas",
  todos: "Todos os resultados",
  nenhum: "Não enviar (desligado)",
};

const STATUS_VARIANT: Record<string, any> = {
  entregue: "success", pendente: "warning", falha: "danger",
};

function Copiavel({ valor }: { valor: string }) {
  const [ok, setOk] = useState(false);
  return (
    <button
      onClick={() => { navigator.clipboard.writeText(valor); setOk(true); setTimeout(() => setOk(false), 1200); }}
      className="group flex w-full items-center gap-2 rounded-md border border-border bg-secondary/60 px-2.5 py-1.5 text-left"
      title="Copiar"
    >
      <span className="min-w-0 flex-1 truncate font-mono text-[12px] text-muted-foreground">{valor}</span>
      {ok ? <Check className="h-3.5 w-3.5 shrink-0 text-success" /> : <Copy className="h-3.5 w-3.5 shrink-0 text-muted-foreground/60 group-hover:text-foreground" />}
    </button>
  );
}

// Um segredo só aparece UMA vez, logo após ser gerado (guardado cifrado em repouso).
function SegredoNovo({ label, valor }: { label: string; valor: string }) {
  return (
    <div className="mt-3 rounded-lg border border-warning/40 bg-warning/[0.07] p-3">
      <div className="mb-1.5 flex items-center gap-1.5 text-[13px] font-semibold text-warning">
        <Lock className="h-4 w-4" /> {label} — copie agora
      </div>
      <Copiavel valor={valor} />
      <p className="mt-1.5 text-[12px] font-light text-warning/90">
        Guardado cifrado em repouso; não será exibido de novo. Configure-o no lado de quem assina/verifica.
      </p>
    </div>
  );
}

export function Integracao() {
  const [d, setD] = useState<any>(null);
  const [callbackUrl, setCallbackUrl] = useState("");
  const [politica, setPolitica] = useState("confirmado");
  const [msg, setMsg] = useState("");
  const [teste, setTeste] = useState<any>(null);
  const [segredos, setSegredos] = useState<{ webhook?: string; callback?: string; yuvToken?: string }>({});
  const [busy, setBusy] = useState(false);

  const load = () =>
    api.integracao().then((x: any) => {
      setD(x);
      setCallbackUrl(x.retorno.callback_url || "");
      setPolitica(x.retorno.politica || "confirmado");
    });
  useEffect(() => { load(); }, []);
  if (!d) return null;

  const salvar = (extra: any = {}) => {
    setBusy(true); setMsg("salvando…");
    api.configurarIntegracao({ result_callback_url: callbackUrl, result_callback_policy: politica, ...extra })
      .then((r: any) => {
        setMsg("configuração salva");
        if (r.webhook_secret || r.callback_secret || r.yuv_push_token)
          setSegredos({ webhook: r.webhook_secret, callback: r.callback_secret, yuvToken: r.yuv_push_token });
        return load();
      })
      .catch((e: any) => setMsg(e.message))
      .finally(() => setBusy(false));
  };

  const testar = () => {
    setTeste({ carregando: true });
    api.testarRetorno().then((r: any) => setTeste(r)).catch((e: any) => setTeste({ ok: false, erro: e.message }));
  };

  const e = d.entrada, r = d.retorno, s = d.seguranca;

  return (
    <div>
      <PageHeader
        title="Integração"
        desc="A conexão segura com a YUV: a entrada do Data Push e o retorno assinado da análise. Guia completo em /guia-integracao."
        actions={
          <a href="/guia-integracao" target="_blank" rel="noreferrer">
            <Button variant="secondary"><ExternalLink /> Guia de conexão</Button>
          </a>
        }
      />

      {/* Segurança — resumo */}
      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        <Card><CardContent className="flex items-center gap-3 p-4">
          <ShieldCheck className="h-5 w-5 text-primary" />
          <div>
            <div className="text-[13px] font-semibold">Segredos em repouso</div>
            <Badge variant={s.segredos_cifrados_em_repouso ? "success" : "warning"}>
              {s.segredos_cifrados_em_repouso ? "cifrados (AES)" : "sem cifra — dev"}
            </Badge>
          </div>
        </CardContent></Card>
        <Card><CardContent className="flex items-center gap-3 p-4">
          <KeyRound className="h-5 w-5 text-primary" />
          <div>
            <div className="text-[13px] font-semibold">Assinatura do retorno</div>
            <Badge variant={r.ed25519_disponivel ? "success" : "muted"}>
              HMAC {r.ed25519_disponivel ? "+ Ed25519" : "(Ed25519 off)"}
            </Badge>
          </div>
        </CardContent></Card>
        <Card><CardContent className="flex items-center gap-3 p-4">
          <Webhook className="h-5 w-5 text-primary" />
          <div>
            <div className="text-[13px] font-semibold">HMAC de entrada</div>
            <Badge variant={e.hmac_exigido ? "success" : "muted"}>
              {e.hmac_exigido ? "exigido" : "opcional"}
            </Badge>
          </div>
        </CardContent></Card>
      </div>

      {/* Entrada */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <SectionHeader title="Entrada · Data Push" desc="Configure estes endpoints no Data Push da YUV." />
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <div className="flex flex-col gap-2">
              <Label>pushAlarm</Label><Copiavel valor={e.urls.pushAlarm} />
              <Label>pushAlarmFile</Label><Copiavel valor={e.urls.pushAlarmFile} />
              <Label>eco (teste)</Label><Copiavel valor={e.urls.eco} />
            </div>
            <div className="flex flex-col gap-2">
              <Label>Token do Data Push (cadastro do webhook na YUV)</Label>
              <div className="rounded-lg border border-border p-3 text-[13px] font-light text-muted-foreground">
                O formulário da YUV pede <b>endereço + token</b>. Gere aqui e cole lá — validamos em toda
                entrada (aceito como <code className="font-mono text-foreground">Bearer</code>, header{" "}
                <code className="font-mono text-foreground">token</code> ou <code className="font-mono text-foreground">?token=</code>).
                <div className="mt-2">
                  Status: {e.yuv_push_token_configurado
                    ? <Badge variant="success">token configurado</Badge>
                    : <Badge variant="muted">sem token — entrada só pela webhook key</Badge>}
                </div>
              </div>
              <Button variant="secondary" disabled={busy}
                onClick={() => salvar({ gerar_yuv_push_token: true })}>
                <KeyRound /> {e.yuv_push_token_configurado ? "Rotacionar" : "Gerar"} token da YUV
              </Button>
              {segredos.yuvToken && <SegredoNovo label="Token do Data Push (cole no cadastro da YUV)" valor={segredos.yuvToken} />}

              <Label className="mt-2">Assinatura HMAC (opcional, recomendada)</Label>
              <div className="rounded-lg border border-border p-3 text-[13px] font-light text-muted-foreground">
                Cabeçalhos <code className="font-mono text-foreground">{e.cabecalhos.assinatura}</code> e{" "}
                <code className="font-mono text-foreground">{e.cabecalhos.timestamp}</code> sobre{" "}
                <code className="font-mono text-foreground">{"{ts}."}+corpo</code>. Tolerância {e.tolerancia_seg}s.
                <div className="mt-2">
                  Status: {e.hmac_configurado
                    ? <Badge variant="success">segredo configurado</Badge>
                    : <Badge variant="muted">sem segredo</Badge>}
                </div>
              </div>
              <Button variant="secondary" disabled={busy}
                onClick={() => salvar({ gerar_webhook_secret: true })}>
                <RefreshCw /> {e.hmac_configurado ? "Rotacionar" : "Gerar"} segredo de entrada
              </Button>
              {segredos.webhook && <SegredoNovo label="Segredo de entrada (webhook_secret)" valor={segredos.webhook} />}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Retorno */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <SectionHeader title="Retorno · Result Callback"
            desc="Para onde devolvemos o resultado + a amostra. O receptor (YUV ou seu TMS) responde 2xx." />
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <div className="flex flex-col gap-2">
              <Label>URL do callback (HTTPS)</Label>
              <Input placeholder="https://seu-sistema.com.br/datavision/retorno"
                value={callbackUrl} onChange={(ev) => setCallbackUrl(ev.target.value)} />
              <Label>Política de envio</Label>
              <select value={politica} onChange={(ev) => setPolitica(ev.target.value)}
                className="h-10 rounded-md border border-input bg-background px-3 text-sm">
                {Object.entries(POLITICAS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <Button onClick={() => salvar()} disabled={busy}><Check /> Salvar</Button>
                <Button variant="secondary" disabled={busy}
                  onClick={() => salvar({ gerar_callback_secret: true })}>
                  <RefreshCw /> {r.callback_secret_configurado ? "Rotacionar" : "Gerar"} segredo do retorno
                </Button>
                <Button variant="secondary" disabled={!r.callback_url} onClick={testar}><Send /> Testar</Button>
              </div>
              {msg && <span className="font-mono text-xs text-primary">{msg}</span>}
              {segredos.callback && <SegredoNovo label="Segredo do retorno (callback_secret)" valor={segredos.callback} />}
              {teste && (
                <div className="mt-2 text-[13px]">
                  {teste.carregando ? <span className="text-muted-foreground">enviando teste…</span> :
                    teste.ok
                      ? <Badge variant="success">teste entregue · HTTP {teste.http_status}</Badge>
                      : <Badge variant="danger">falhou · {teste.erro || `HTTP ${teste.http_status}`}</Badge>}
                </div>
              )}
            </div>
            <div className="flex flex-col gap-2">
              <Label>Assinatura</Label>
              <div className="rounded-lg border border-border p-3 text-[13px] font-light text-muted-foreground">
                Cada entrega leva <code className="font-mono text-foreground">{r.cabecalhos.hmac}</code> (HMAC) e{" "}
                <code className="font-mono text-foreground">{r.cabecalhos.ed25519}</code> (assimétrica).
                O receptor verifica o Ed25519 com a nossa chave pública:
              </div>
              <Copiavel valor={e.urls.pubkey_ed25519} />
              <Label className="mt-1">Amostra</Label>
              <div className="rounded-lg border border-border p-3 text-[13px] font-light text-muted-foreground">
                A <code className="font-mono text-foreground">amostra_url</code> é a grade anotada com as caixas da
                detecção, servida por URL assinada e expirável (validade {Math.round(r.amostra_ttl_seg / 86400)} dias).
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Entregas recentes */}
      <Card>
        <CardContent className="p-5">
          <SectionHeader title="Entregas recentes" desc="Últimos retornos enviados (com retry/backoff)." />
          {d.entregas_recentes.length === 0 ? (
            <p className="mt-4 text-[13px] font-light text-muted-foreground">
              Nenhuma entrega ainda. Configure o callback e uma análise confirmada dispara o retorno.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead>
                  <tr className="text-left font-mono text-[11px] uppercase tracking-wide text-muted-foreground">
                    <th className="py-2 pr-3">#</th><th className="pr-3">Caso</th><th className="pr-3">Status</th>
                    <th className="pr-3">HTTP</th><th className="pr-3">Tentativas</th><th className="pr-3">Host</th>
                    <th className="pr-3">Quando</th>
                  </tr>
                </thead>
                <tbody>
                  {d.entregas_recentes.map((x: any) => (
                    <tr key={x.id} className="border-t border-border">
                      <td className="py-2 pr-3 font-mono text-muted-foreground">{x.id}</td>
                      <td className="pr-3 font-mono"><a className="text-primary" href={`#caso/${x.caso_id}`}>{x.caso_id}</a></td>
                      <td className="pr-3"><Badge variant={STATUS_VARIANT[x.status] || "muted"}>{x.status}</Badge></td>
                      <td className="pr-3 font-mono text-muted-foreground">{x.http ?? "—"}</td>
                      <td className="pr-3 font-mono text-muted-foreground">{x.tentativas}</td>
                      <td className="pr-3 font-mono text-muted-foreground">{x.host || "—"}</td>
                      <td className="pr-3 text-muted-foreground">{dt(x.entregue_em || x.em)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function Label({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={"text-[12px] font-medium text-muted-foreground " + className}>{children}</div>;
}
