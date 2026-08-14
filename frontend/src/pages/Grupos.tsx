import { useEffect, useState } from "react";
import { Layers, Plus, Boxes, Pencil, Trash2, Check, X } from "lucide-react";
import { api } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";

type Editor = { modo: "novo" | "editar"; nomeOriginal?: string; nome: string; dets: string[]; alarmes: number[] } | null;

// Grupos de detecção: o cliente cria/edita o nome e escolhe quais verificações rodam.
// Um IMEI só passa pelas detecções do seu grupo — nem todo veículo faz todas.
export function Grupos() {
  const [d, setD] = useState<any>(null);
  const [editor, setEditor] = useState<Editor>(null);
  const [erro, setErro] = useState("");
  const [imei, setImei] = useState("");
  const [canais, setCanais] = useState("");
  const [grupo, setGrupo] = useState("");
  const [msg, setMsg] = useState("");
  const [grupoM, setGrupoM] = useState("");
  const [modeloSel, setModeloSel] = useState("");
  const [msgM, setMsgM] = useState("");

  const load = () => api.grupos().then((x: any) => {
    setD(x);
    setGrupo((g) => g || x.grupos[0]?.nome || "");
    setGrupoM((g) => g || x.grupos[0]?.nome || "");
  });
  useEffect(() => { load(); }, []);
  if (!d) return null;

  const catalogo: Record<string, any> = d.catalogo || {};
  const chaves = Object.keys(catalogo);

  const abrirNovo = () => { setErro(""); setEditor({ modo: "novo", nome: "", dets: [], alarmes: [] }); };
  const abrirEditar = (g: any) =>
    { setErro(""); setEditor({ modo: "editar", nomeOriginal: g.nome, nome: g.nome,
                               dets: [...g.deteccoes_ativas], alarmes: [...(g.alarmes || [])] }); };

  const toggleDet = (k: string) =>
    setEditor((e) => e && ({ ...e, dets: e.dets.includes(k) ? e.dets.filter((x) => x !== k) : [...e.dets, k] }));
  const toggleAlarme = (id: number) =>
    setEditor((e) => e && ({ ...e, alarmes: e.alarmes.includes(id) ? e.alarmes.filter((x) => x !== id) : [...e.alarmes, id] }));

  const salvar = () => {
    if (!editor) return;
    setErro("");
    const p = editor.modo === "novo"
      ? api.criarGrupo(editor.nome.trim(), editor.dets, editor.alarmes)
      : api.editarGrupo(editor.nomeOriginal!, { novo_nome: editor.nome.trim(), deteccoes: editor.dets, alarmes: editor.alarmes });
    p.then(() => { setEditor(null); load(); }).catch((e: any) => setErro(e.message));
  };

  const remover = (g: any) => {
    if (!confirm(`Remover o grupo "${g.nome}"? Os IMEIs dele voltam para o grupo padrão.`)) return;
    api.removerGrupo(g.nome).then(() => load()).catch((e: any) => setErro(e.message));
  };

  const atribuir = () => {
    if (!imei.trim()) return;
    setMsg("atribuindo…");
    const lista = canais.split(/[,\s]+/).map((c) => parseInt(c, 10)).filter((n) => !isNaN(n));
    api.atribuirImei(imei.trim(), grupo, lista.length ? lista : undefined)
      .then((r: any) => {
        setMsg(`IMEI ${r.imei} → ${r.grupo} · canais: ${Array.isArray(r.canais) ? r.canais.join(", ") : r.canais} (v${r.versao})`);
        setImei(""); setCanais(""); load();
      })
      .catch((e: any) => setMsg(e.message));
  };

  const vincularModelo = () => {
    setMsgM("vinculando…");
    api.atribuirModelo(grupoM, modeloSel || null)
      .then((r: any) => { setMsgM(`${r.grupo} → ${r.modelo || "padrão do tenant"} (v${r.versao})`); load(); })
      .catch((e: any) => setMsgM(e.message));
  };

  return (
    <div>
      <PageHeader title="Grupos de detecção"
        desc="Crie grupos, escolha quais verificações cada um roda e vincule IMEIs. Nem todo veículo passa por todas as detecções."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-border px-3 py-2"
              title="A YUV manda a frota toda — ligado, IMEI fora dos grupos é arquivado sem análise (sem custo)">
              <Switch checked={!!d.somente_imeis_cadastrados}
                onCheckedChange={(v: boolean) => api.somenteCadastrados(v).then(load).catch((e: any) => setErro(e.message))} />
              <span className="text-[13px] font-medium">Somente IMEIs cadastrados</span>
            </label>
            {!editor && <Button onClick={abrirNovo}><Plus /> Novo grupo</Button>}
          </div>
        } />

      {/* Editor (criar / editar) */}
      {editor && (
        <Card className="mb-5 border-primary/30">
          <CardContent className="p-5">
            <div className="mb-3 text-[15px] font-semibold">
              {editor.modo === "novo" ? "Novo grupo" : `Editar grupo · ${editor.nomeOriginal}`}
            </div>
            <div className="mb-1.5 text-[12px] font-medium text-muted-foreground">Nome do grupo</div>
            <Input className="mb-4 max-w-md" placeholder="ex.: Frota São Paulo" value={editor.nome}
              onChange={(e) => setEditor({ ...editor, nome: e.target.value })}
              onKeyDown={(e) => e.key === "Enter" && salvar()} />
            <div className="mb-1.5 text-[12px] font-medium text-muted-foreground">
              Detecções deste grupo <span className="text-muted-foreground/60">({editor.dets.length} selecionada(s))</span>
            </div>
            <div className="mb-4 flex flex-wrap gap-2">
              {chaves.map((k) => {
                const on = editor.dets.includes(k);
                return (
                  <button key={k} onClick={() => toggleDet(k)}
                    className={
                      "rounded-md border px-2.5 py-1.5 text-[13px] transition-colors " +
                      (on ? "border-primary/30 bg-primary/10 font-medium text-primary"
                          : "border-border text-muted-foreground hover:bg-secondary")
                    }>
                    {on ? <Check className="mr-1 inline h-3.5 w-3.5" /> : null}
                    {catalogo[k]?.rotulo || k}
                    <span className="ml-1 font-mono text-[10px] opacity-60">{catalogo[k]?.metodo}</span>
                  </button>
                );
              })}
            </div>
            <div className="mb-1.5 text-[12px] font-medium text-muted-foreground">
              Alarmes da YUV que disparam análise{" "}
              <span className="text-muted-foreground/60">
                ({editor.alarmes.length ? `${editor.alarmes.length} selecionado(s)` : "vazio = gatilhos padrão por detecção"})
              </span>
            </div>
            <div className="mb-4 flex max-h-44 flex-wrap gap-1.5 overflow-y-auto rounded-lg border border-border p-2.5">
              {Object.entries(d.catalogo_alarmes || {}).map(([id, nome]: [string, any]) => {
                const n = parseInt(id, 10);
                const on = editor.alarmes.includes(n);
                return (
                  <button key={id} onClick={() => toggleAlarme(n)}
                    className={
                      "rounded-md border px-2 py-1 text-[12px] transition-colors " +
                      (on ? "border-primary/30 bg-primary/10 font-medium text-primary"
                          : "border-border text-muted-foreground hover:bg-secondary")
                    }>
                    <span className="font-mono text-[10.5px] opacity-70">{id}</span> {nome}
                  </button>
                );
              })}
            </div>
            <div className="flex items-center gap-2">
              <Button onClick={salvar} disabled={!editor.nome.trim() || editor.dets.length === 0}>
                <Check /> {editor.modo === "novo" ? "Criar grupo" : "Salvar"}
              </Button>
              <Button variant="ghost" onClick={() => { setEditor(null); setErro(""); }}><X /> Cancelar</Button>
              {erro && <span className="font-mono text-xs text-destructive">{erro}</span>}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Cartões dos grupos */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {d.grupos.map((g: any) => (
          <Card key={g.nome}>
            <CardContent className="p-5">
              <div className="mb-2 flex items-center gap-2">
                <Layers className="h-4 w-4 text-primary" />
                <span className="flex-1 text-[15px] font-semibold">{g.nome}</span>
                {g.default && <Badge variant="muted">padrão</Badge>}
              </div>
              <div className="mb-3 flex flex-wrap gap-1.5">
                {g.deteccoes_ativas.length === 0
                  ? <span className="text-[13px] font-light text-muted-foreground">sem detecções</span>
                  : g.deteccoes_ativas.map((k: string) => (
                      <Badge key={k} variant="default">{catalogo[k]?.rotulo || k}</Badge>
                    ))}
              </div>
              <div className="font-mono text-xs text-muted-foreground">
                {g.imeis.length} IMEI(s) vinculado(s){g.default && " · + os não atribuídos"}
              </div>
              <div className="mt-1 font-mono text-xs text-muted-foreground">
                alarmes: {(g.alarmes || []).length ? g.alarmes.join(", ") : "gatilhos padrão por detecção"}
              </div>
              {g.modelo && (
                <div className="mt-2 flex items-center gap-1.5">
                  <Boxes className="h-3.5 w-3.5 text-primary" />
                  <Badge variant="default">modelo: {g.modelo}</Badge>
                </div>
              )}
              <div className="mt-4 flex items-center gap-2 border-t border-border pt-3">
                <Button variant="secondary" size="sm" onClick={() => abrirEditar(g)}><Pencil /> Editar</Button>
                {!g.default && (
                  <Button variant="destructive" size="sm" onClick={() => remover(g)}><Trash2 /> Remover</Button>
                )}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Vincular IMEI */}
      <Card className="mt-6">
        <CardContent className="p-5">
          <div className="mb-3 text-[15px] font-semibold">Vincular IMEI a um grupo</div>
          <div className="flex flex-wrap items-center gap-2.5">
            <Input className="w-56" placeholder="IMEI do equipamento" value={imei}
              onChange={(e) => setImei(e.target.value)} onKeyDown={(e) => e.key === "Enter" && atribuir()} />
            <Input className="w-44" placeholder="Canais (ex.: 1,2) — vazio = todos" value={canais}
              onChange={(e) => setCanais(e.target.value)} onKeyDown={(e) => e.key === "Enter" && atribuir()}
              title="Canais de câmera que validamos para este IMEI (mídia de outros canais é ignorada)" />
            <select value={grupo} onChange={(e) => setGrupo(e.target.value)}
              className="h-10 rounded-md border border-input bg-background px-3 text-sm">
              {d.grupos.map((g: any) => <option key={g.nome} value={g.nome}>{g.nome}</option>)}
            </select>
            <Button onClick={atribuir}><Plus /> Vincular</Button>
            {msg && <span className="font-mono text-xs text-primary">{msg}</span>}
          </div>
          <p className="mt-3 text-[13px] font-light text-muted-foreground">
            Cada IMEI pertence a um único grupo. IMEIs não vinculados usam o grupo padrão.
            Para o ajuste fino de cada detecção (gatilhos, faixas, amostragem), use a aba Regras.
          </p>
        </CardContent>
      </Card>

      {/* Vincular modelo */}
      <Card className="mt-4">
        <CardContent className="p-5">
          <div className="mb-1 flex items-center gap-2 text-[15px] font-semibold">
            <Boxes className="h-4 w-4 text-primary" /> Vincular modelo ao grupo
          </div>
          <p className="mb-3 text-[13px] font-light text-muted-foreground">
            Modelos treinados para projetos especiais podem ser vinculados a um grupo — só os IMEIs
            dele passam a usar aquele modelo (params/few-shot). Sem vínculo, usa-se o modelo padrão do tenant.
          </p>
          <div className="flex flex-wrap items-center gap-2.5">
            <select value={grupoM} onChange={(e) => setGrupoM(e.target.value)}
              className="h-10 rounded-md border border-input bg-background px-3 text-sm">
              {d.grupos.map((g: any) => <option key={g.nome} value={g.nome}>{g.nome}</option>)}
            </select>
            <select value={modeloSel} onChange={(e) => setModeloSel(e.target.value)}
              className="h-10 rounded-md border border-input bg-background px-3 text-sm">
              <option value="">(padrão do tenant)</option>
              {(d.modelos_disponiveis || []).map((m: any) => (
                <option key={m.key} value={m.key}>{m.key} · {m.versao} ({m.etapa})</option>
              ))}
            </select>
            <Button onClick={vincularModelo}><Plus /> Vincular</Button>
            {msgM && <span className="font-mono text-xs text-primary">{msgM}</span>}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
