// Cliente da API do portal (mesma origem; autenticação por token de sessão).
export const token = {
  get: () => localStorage.getItem("dv_token"),
  set: (t: string) => localStorage.setItem("dv_token", t),
  clear: () => localStorage.removeItem("dv_token"),
};

function authHeaders(): Record<string, string> {
  const t = token.get();
  return t ? { Authorization: `Bearer ${t}` } : {};
}

async function raw<T = any>(url: string, opts: RequestInit = {}): Promise<T> {
  const r = await fetch(url, {
    ...opts,
    headers: { "Content-Type": "application/json", ...authHeaders(), ...(opts.headers || {}) },
  });
  if (r.status === 401) {
    token.clear();
    if (!location.hash.startsWith("#login")) location.reload();
    throw new Error("sessão expirada");
  }
  if (!r.ok) {
    const detail = await r.json().catch(() => ({}));
    throw new Error(detail.detail || r.statusText);
  }
  return r.json();
}

async function req<T = any>(path: string, opts: RequestInit = {}): Promise<T> {
  return raw<T>("/api/portal" + path, opts);
}

export const authApi = {
  signup: (body: any) => raw("/api/auth/signup", { method: "POST", body: JSON.stringify(body) }),
  login: (body: any) => raw("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
};

export const api = {
  me: () => req("/me"),
  casos: (params: Record<string, string> = {}) =>
    req("/casos?" + new URLSearchParams(params).toString()),
  caso: (id: number | string) => req(`/casos/${id}`),
  reavaliar: (id: number | string) => req(`/casos/${id}/reavaliar`, { method: "POST" }),
  regras: () => req("/regras"),
  publicarRegras: (config: any, autor: string) =>
    req("/regras", { method: "POST", body: JSON.stringify({ config, autor }) }),
  grupos: () => req("/grupos"),
  criarGrupo: (nome: string, deteccoes: string[], alarmes?: number[]) =>
    req("/grupos", { method: "POST", body: JSON.stringify({ nome, deteccoes, alarmes, autor: "portal" }) }),
  editarGrupo: (nome: string, patch: { novo_nome?: string; deteccoes?: string[]; alarmes?: number[] }) =>
    req("/grupos/editar", { method: "POST", body: JSON.stringify({ nome, ...patch, autor: "portal" }) }),
  removerGrupo: (nome: string) =>
    req("/grupos/remover", { method: "POST", body: JSON.stringify({ nome, autor: "portal" }) }),
  somenteCadastrados: (ligado: boolean) =>
    req("/grupos/somente-cadastrados", { method: "POST", body: JSON.stringify({ ligado }) }),
  atribuirImei: (imei: string, grupo: string, canais?: number[]) =>
    req("/grupos/atribuir-imei", { method: "POST", body: JSON.stringify({ imei, grupo, canais, autor: "portal" }) }),
  atribuirModelo: (grupo: string, modelo: string | null) =>
    req("/grupos/atribuir-modelo", { method: "POST", body: JSON.stringify({ grupo, modelo, autor: "portal" }) }),
  modelos: () => req("/modelos"),
  promover: (id: number, forcar = false) =>
    req(`/modelos/${id}/promover${forcar ? "?forcar=true" : ""}`, { method: "POST" }),
  retreinar: () => req("/modelos/retreinar", { method: "POST" }),
  retreinarTudo: () => req("/modelos/retreinar-tudo", { method: "POST" }),
  recalibrarFacial: () => req("/modelos/recalibrar-facial", { method: "POST" }),
  exportarDataset: () => req("/modelos/exportar-dataset", { method: "POST" }),
  vlmAuditaYolo: (ligado: boolean) =>
    req("/modelos/vlm-audita-yolo", { method: "POST", body: JSON.stringify({ ligado }) }),
  integracao: () => req("/integracao"),
  configurarIntegracao: (body: any) =>
    req("/integracao", { method: "POST", body: JSON.stringify(body) }),
  testarRetorno: () => req("/integracao/testar", { method: "POST" }),
  revisao: () => req("/revisao"),
  decidir: (id: number, body: any) =>
    req(`/revisao/${id}`, { method: "POST", body: JSON.stringify(body) }),
  qualidade: () => req("/qualidade"),
  auditoria: () => req("/auditoria"),
  ingestLog: (motivo?: string) =>
    req("/ingest-log" + (motivo ? `?motivo=${encodeURIComponent(motivo)}` : "")),
  empresa: () => req("/empresa"),
  salvarEmpresa: (body: any) => req("/empresa", { method: "PUT", body: JSON.stringify(body) }),
  faturamento: (mes?: string) => req("/faturamento" + (mes ? `?mes=${mes}` : "")),
  monitoramento: () => req("/monitoramento"),
  automacoes: () => req("/automacoes"),
  criarAutomacao: (body: any) =>
    req("/automacoes", { method: "POST", body: JSON.stringify(body) }),
  atualizarAutomacao: (id: number, body: any) =>
    req(`/automacoes/${id}`, { method: "POST", body: JSON.stringify(body) }),
  excluirAutomacao: (id: number) => req(`/automacoes/${id}`, { method: "DELETE" }),
  testarAutomacao: (id: number) => req(`/automacoes/${id}/testar`, { method: "POST" }),
  entregasAutomacao: (id: number) => req(`/automacoes/${id}/entregas`),
};

export const adminApi = {
  visao: (mes?: string) => raw("/api/admin/visao" + (mes ? `?mes=${mes}` : "")),
  criarEmpresa: (body: any) =>
    raw("/api/admin/empresas", { method: "POST", body: JSON.stringify(body) }),
  setupEmpresa: (id: number, body: any) =>
    raw(`/api/admin/empresas/${id}`, { method: "PUT", body: JSON.stringify(body) }),
};

// ---- formatação ----
// O backend envia horários em UTC sem timezone — trata como UTC (senão a hora
// local exibida fica errada pelo offset do usuário).
export const dt = (iso?: string | null) => {
  if (!iso) return "—";
  const utc = /Z|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : iso + "Z";
  return new Date(utc).toLocaleString("pt-BR", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
  });
};

export const brl = (v?: number | null) =>
  "R$ " + (v ?? 0).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 4 });

export const ROTULOS: Record<string, string> = {
  capacete: "Capacete",
  oculos: "Óculos",
  cinto: "Cinto",
  celular: "Celular",
  sonolencia: "Sonolência",
  passageiro: "Passageiro / carona",
  distracao: "Distração",
  fumar: "Fumar",
  camera_obstruida: "Câmera obstruída",
  fone: "Fone de ouvido",
  comer_beber: "Comer/beber",
  maos_fora_volante: "Mãos fora do volante",
  motorista_ausente: "Motorista ausente",
};
