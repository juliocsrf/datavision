"""Regras de correlação documentadas pela YUV (docs/yuv/) — US-02/T-02.1.

pushAlarm traz alarmLabel com vírgulas: "30,31,35,33,..." .
pushAlarmFile chega em DOIS formatos observados em produção:
  1) "{imei}_{alarmLabel-sem-vírgulas}_{tipo}_{seq}.ext"  → correlação pelo label;
  2) "EVENT_{imei}_{seq}_{AAAA}_{MM}_{DD}_{hh}_{mm}_{ss}[_{I|F}]_{cod}.ext"
     (formato real das câmeras) → SEM label; correlação por IMEI + caso aberto
     (o alarme sempre chega antes — pré-fila). I = câmera interna (canal 2),
     F = frontal (canal 1); sem sufixo, canal desconhecido (0 = não filtra).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

RE_FILENAME = re.compile(
    r"^(?P<imei>\d{5,20})_(?P<label>[0-9A-Fa-f]{8,64})_(?P<tipo>\d+)_(?P<seq>\d+)\.(?P<ext>\w+)$"
)
RE_EVENT = re.compile(
    r"^EVENT_(?P<imei>\d{5,20})_(?P<seq>\d+)"
    r"_(?P<dt>\d{4}_\d{2}_\d{2}_\d{2}_\d{2}_\d{2})"
    r"(?:_(?P<face>[IF]))?_(?P<cod>\d{1,4})\.(?P<ext>\w+)$"
)
# I/F do nome EVENT_ vira MARCADOR (o canal numérico da DMS varia por modelo —
# JC450=3, JC400/JC371/JC181=2 — ver config.canal_dms_do_modelo):
_CANAL_DA_FACE = {"I": 99, "F": 98}        # 99=interna(DMS) · 98=frontal · 0=desconhecido

VIDEO_EXTS = {"mp4", "avi", "mov", "mkv", "h264", "ts"}


def normalize_alarm_label(label: str | None) -> str:
    """Remove vírgulas/espacos do alarmLabel do pushAlarm."""
    if not label:
        return ""
    return label.replace(",", "").replace(" ", "").strip()


@dataclass
class ParsedFileName:
    imei: str
    label: str
    tipo: int
    seq: int
    ext: str

    @property
    def kind(self) -> str:
        return "video" if self.ext.lower() in VIDEO_EXTS else "image"


def parse_file_name(file_name: str) -> ParsedFileName | None:
    nome = file_name.strip()
    m = RE_FILENAME.match(nome)
    if m:
        return ParsedFileName(
            imei=m.group("imei"),
            label=m.group("label"),
            tipo=int(m.group("tipo")),
            seq=int(m.group("seq")),
            ext=m.group("ext").lower(),
        )
    m = RE_EVENT.match(nome)
    if m:                       # formato EVENT_ real: sem label → correlaciona por IMEI
        return ParsedFileName(
            imei=m.group("imei"),
            label="",
            tipo=_CANAL_DA_FACE.get(m.group("face") or "", 0),   # 0 = canal desconhecido
            seq=int(m.group("seq")),
            ext=m.group("ext").lower(),
        )
    return None
