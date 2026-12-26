"""Segunda passagem seletiva de OCR (checkpoint 004-C §7 a §9).

A primeira passagem lê a página inteira. Esta passagem volta **só** às regiões
suspeitas e a candidatos a texto que a primeira não achou, com recortes
transformados (ampliação, contraste, inversão, binarização, rotação). As
estratégias são escolhidas pelo motivo da suspeita, nunca todas para todas as
regiões. Há limites de regiões, de tentativas e de tempo por página.

Reconciliação (não é "maior confiança vence"):

- a alternativa precisa estar na mesma posição (sobreposição geométrica);
- precisa ser mais plausível como texto do idioma (palavras com vogais, sem
  mistura de escritas, sem caixa trocada no meio da palavra), ou igualmente
  plausível e mais completa;
- confiança mínima, e nunca muito abaixo da original;
- não pode repetir o texto de uma região vizinha (duplicação).

Tudo fica registrado: o OCR bruto da primeira passagem, cada tentativa com a
estratégia, o resultado escolhido e o motivo. Quando a leitura continua incerta,
a região é marcada (``uncertain``) e a unidade vai para revisão.

Correções manuais: regiões de unidades corrigidas à mão nunca são relidas, e,
em página com correção manual, texto novo só é sugerido (não entra na página),
porque mudaria a numeração dos grupos.

Texto ausente (§9): procura balões claros com tinta de aparência tipográfica
(vários componentes de altura parecida, alinhados) e sem região de OCR. Um
candidato só vira região se o OCR o ler com confiança e texto plausível;
retícula e desenho não passam nesse filtro na prática, mas o resultado é
marcado ``ocr_pass: "missing"`` e a unidade vai para revisão.
"""

from __future__ import annotations

import itertools
import logging
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

import numpy as np

from mcp_translate_img.models import BoundingBox, TextRegion

logger = logging.getLogger(__name__)

#: 2 (F4-01): faixa que cobre região já lida não vira texto ausente.
SECOND_PASS_VERSION = "3"
STRATEGIES = ("upscale", "contrast", "invert", "binarize", "rotate_cw", "rotate_ccw")
_VOWELS = set("aeiouyáéíóúâêôãõàüïöäëAEIOUYÁÉÍÓÚÂÊÔÃÕÀÜÏÖÄË")
_LATIN_LANGS = {"en", "pt", "es", "fr", "it", "de", "nl", "ca", "ro", "pl", "sv", "id", "vi"}
_SINGLE_OK = set("aeiouyAEIOUY")


class CropReader(Protocol):
    """Motor capaz de reconhecer uma linha já recortada (BGR uint8), sem detecção."""

    def read_line(self, bgr: np.ndarray) -> tuple[str, float]: ...


@dataclass(frozen=True, slots=True)
class SecondPassSettings:
    enabled: bool = True
    max_targets: int = 40
    max_attempts: int = 3
    max_seconds: float = 30.0
    max_missing: int = 12
    missing_text: bool = True
    min_gain: float = 0.15
    min_confidence: float = 0.6
    low_confidence: float = 0.85
    small_text_px: int = 14

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": SECOND_PASS_VERSION,
            "enabled": self.enabled,
            "max_targets": self.max_targets,
            "max_attempts": self.max_attempts,
            "max_seconds": self.max_seconds,
            "max_missing": self.max_missing,
            "missing_text": self.missing_text,
            "min_gain": self.min_gain,
            "min_confidence": self.min_confidence,
            "low_confidence": self.low_confidence,
            "small_text_px": self.small_text_px,
        }


@dataclass
class SecondPassRecord:
    """Registro completo (vai para ``analysis.json`` → ``ocr_second_pass``)."""

    settings: dict[str, Any]
    first_pass: list[dict[str, Any]]
    targets: list[dict[str, Any]] = field(default_factory=list)
    missing: list[dict[str, Any]] = field(default_factory=list)
    limits_hit: list[str] = field(default_factory=list)
    protected_regions: list[str] = field(default_factory=list)
    attempts: int = 0
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": SECOND_PASS_VERSION,
            "settings": self.settings,
            "first_pass_regions": self.first_pass,
            "targets": self.targets,
            "missing": self.missing,
            "limits_hit": self.limits_hit,
            "protected_regions": self.protected_regions,
            "attempts": self.attempts,
            "seconds": round(self.seconds, 3),
        }


# --------------------------------------------------------------------------- plausibilidade


def _token_ok(token: str) -> bool:
    if len(token) == 1:
        return token in _SINGLE_OK
    if len(set(token.lower())) == 1 or re.fullmatch(r"(?i)([a-z]{1,3})\1+[a-z]?", token):
        return True  # onomatopeia de repetição (AAAH, GRRR, HAHA)
    if not any(c in _VOWELS for c in token):
        # Siglas curtas em maiúsculas (QC, TL) e interjeições com letra dobrada (HMM).
        if token.isupper() and len(token) <= 3:
            return True
        return len(token) <= 5 and any(a == b for a, b in itertools.pairwise(token))
    lower = token[1:]
    # Caixa trocada no meio da palavra ("WhyB", "tHE"): típica de leitura errada.
    return not (any(c.isupper() for c in lower) and any(c.islower() for c in lower))


def plausibility(text: str, language: str = "en") -> float:
    """0..1: quanto o texto parece texto real do idioma (sem dicionário)."""
    text = text.strip()
    if not text:
        return 0.0
    letters = [c for c in text if c.isalpha()]
    if not letters:
        # Só números e pontuação: plausível se houver dígitos (capítulo, valores).
        return 1.0 if any(c.isdigit() for c in text) else 0.0
    lang = language.split("-")[0].lower()
    if lang in _LATIN_LANGS:
        latin = sum(1 for c in letters if c.isascii() or "\u00c0" <= c <= "\u024f")
        script = latin / len(letters)
        tokens = re.findall(r"[^\W\d_]+", text)
        good = sum(len(t) for t in tokens if _token_ok(t))
        words = good / max(1, sum(len(t) for t in tokens))
        odd = sum(
            1 for c in text if not (c.isalnum() or c.isspace() or c in ".,!?'\"-…:;()~*&%$#@/+")
        )
        noise = min(1.0, odd / max(1, len(text)) * 4)
        return round(max(0.0, script * words - noise * 0.5), 3)
    ranges = {
        "ja": ("\u3040", "\u30ff", "\u4e00", "\u9fff"),
        "zh": ("\u4e00", "\u9fff", "\u3400", "\u4dbf"),
        "ko": ("\uac00", "\ud7af", "\u1100", "\u11ff"),
    }.get(lang)
    if ranges is None:
        return 1.0
    ok = sum(1 for c in letters if ranges[0] <= c <= ranges[1] or ranges[2] <= c <= ranges[3])
    return round(ok / len(letters), 3)


def is_credible(region: TextRegion, language: str = "en") -> bool:
    """Leitura que conta como "área já lida" na busca de texto ausente."""
    confidence = region.confidence if region.confidence is not None else 1.0
    return confidence >= 0.5 or plausibility(region.text, language) >= 0.5


def _letters(text: str) -> int:
    return sum(1 for c in text if c.isalpha())


# --------------------------------------------------------------------------- seleção


def select_targets(
    regions: Sequence[TextRegion],
    width: int,
    height: int,
    language: str,
    settings: SecondPassSettings,
    protected: frozenset[str] = frozenset(),
) -> list[tuple[TextRegion, list[str]]]:
    """Regiões suspeitas e o motivo de cada uma (só elas são relidas)."""
    found: list[tuple[float, TextRegion, list[str]]] = []
    for region in regions:
        if region.id in protected:
            continue
        box = region.bbox
        reasons: list[str] = []
        conf = region.confidence if region.confidence is not None else 1.0
        plaus = plausibility(region.text, language)
        if conf < settings.low_confidence:
            reasons.append("low_confidence")
        if _letters(region.text) < 2:
            reasons.append("few_letters")
        if plaus < 0.7:
            reasons.append("implausible_text")
        if box.height < settings.small_text_px:
            reasons.append("small_text")
        if box.height > 0.12 * width:
            reasons.append("large_lettering")
        if box.height > 2.5 * box.width and len(region.text.strip()) >= 2:
            reasons.append("vertical_text")
        touches = box.y <= 2 or box.y + box.height >= height - 2
        if touches:
            reasons.append("edge_cut")
        if reasons and reasons != ["edge_cut"]:
            priority = (1 - plaus) + (1 - conf)
            found.append((priority, region, reasons))
    found.sort(key=lambda t: -t[0])
    return [(r, why) for _, r, why in found[: settings.max_targets]]


def strategies_for(reasons: Sequence[str], dark: bool, limit: int) -> list[str]:
    """Estratégias pelo motivo (nunca todas para todas as regiões)."""
    plan: list[str] = []
    if "vertical_text" in reasons:
        plan += ["rotate_cw", "rotate_ccw"]
    if dark:
        plan.append("invert")
    if {"small_text", "low_confidence", "few_letters"} & set(reasons):
        plan.append("upscale")
    if {"large_lettering", "implausible_text"} & set(reasons):
        plan.append("binarize")
    plan.append("contrast")
    seen: list[str] = []
    for s in plan:
        if s not in seen:
            seen.append(s)
    return seen[:limit]


# --------------------------------------------------------------------------- transformações


def _crop_box(box: BoundingBox, width: int, height: int) -> tuple[int, ...]:
    """Recorte justo de UMA linha: margem horizontal maior, vertical pequena."""
    mx = max(4, int(box.height * 0.3))
    my = max(2, int(box.height * 0.12))
    x0, y0 = max(0, box.x - mx), max(0, box.y - my)
    x1 = min(width, box.x + box.width + mx)
    y1 = min(height, box.y + box.height + my)
    return x0, y0, x1, y1


def transform(rgb: np.ndarray, strategy: str) -> np.ndarray:
    """Recorte transformado (BGR uint8) para o reconhecimento de linha."""
    import cv2

    h = rgb.shape[0]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if strategy == "upscale":
        factor = 3.0 if h < 24 else 2.0
        out = cv2.resize(rgb, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        return np.ascontiguousarray(out[:, :, ::-1])
    if strategy == "contrast":
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4))
        eq = clahe.apply(gray)
        if h < 48:
            eq = cv2.resize(eq, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        return np.ascontiguousarray(cv2.cvtColor(eq, cv2.COLOR_GRAY2BGR))
    if strategy == "invert":
        return np.ascontiguousarray(255 - rgb[:, :, ::-1])
    if strategy == "binarize":
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        if np.mean(binary) < 127:
            binary = 255 - binary  # letras escuras em fundo claro
        return np.ascontiguousarray(cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR))
    if strategy == "rotate_cw":
        return np.ascontiguousarray(cv2.rotate(rgb, cv2.ROTATE_90_CLOCKWISE)[:, :, ::-1])
    if strategy == "rotate_ccw":
        out = cv2.rotate(rgb, cv2.ROTATE_90_COUNTERCLOCKWISE)
        return np.ascontiguousarray(out[:, :, ::-1])
    raise ValueError(f"estratégia desconhecida: {strategy}")


def _attempt(
    reader: CropReader, rgb: np.ndarray, crop: tuple[int, ...], strategy: str
) -> tuple[str, float]:
    x0, y0, x1, y1 = crop
    text, score = reader.read_line(transform(rgb[y0:y1, x0:x1], strategy))
    return text.strip(), float(score)


def split_lines(gray: np.ndarray, dark: int = 110) -> list[tuple[int, int]]:
    """Faixas ``[y0, y1)`` de linhas de texto pela projeção da tinta escura."""
    rows = (gray < dark).sum(axis=1)
    threshold = max(1, int(0.02 * gray.shape[1]))
    lines: list[tuple[int, int]] = []
    start: int | None = None
    for y, count in enumerate(rows):
        if count >= threshold and start is None:
            start = y
        elif count < threshold and start is not None:
            if y - start >= 5:
                lines.append((start, y))
            start = None
    if start is not None and gray.shape[0] - start >= 5:
        lines.append((start, gray.shape[0]))
    return lines


def _overlap(a: BoundingBox, b: BoundingBox) -> float:
    iw = max(0, min(a.x + a.width, b.x + b.width) - max(a.x, b.x))
    ih = max(0, min(a.y + a.height, b.y + b.height) - max(a.y, b.y))
    return iw * ih / max(1, min(a.area, b.area))


def choose(
    original: TextRegion,
    alternatives: Sequence[tuple[str, BoundingBox, str, float]],
    language: str,
    settings: SecondPassSettings,
    neighbours: Sequence[str] = (),
) -> tuple[int | None, str]:
    """Índice da alternativa escolhida (ou None) e o motivo, por vários critérios."""
    base_conf = original.confidence if original.confidence is not None else 1.0
    base_plaus = plausibility(original.text, language)
    best: tuple[float, int] | None = None
    reason = "nenhuma alternativa melhor que a primeira passagem"
    for index, (_strategy, box, text, conf) in enumerate(alternatives):
        if not text or _overlap(box, original.bbox) < 0.5:
            continue
        if " ".join(text.split()).lower() == " ".join(original.text.split()).lower():
            continue  # mesma leitura: não é substituição
        if not _letters(text) and not any(c.isdigit() for c in original.text):
            continue  # leitura sem letras só substitui leitura numérica
        if conf < settings.min_confidence or conf < base_conf - 0.15:
            continue
        if any(text.strip().lower() == n.strip().lower() for n in neighbours if n.strip()):
            continue  # duplicaria uma região vizinha
        plaus = plausibility(text, language)
        old_letters, new_letters = _letters(original.text), _letters(text)
        if old_letters < 2 and not (new_letters >= 3 and plaus >= 0.8 and conf >= 0.9):
            continue  # traço de arte lido como letra solta não vira texto fraco
        if new_letters < 0.6 * old_letters and base_plaus >= 0.3:
            continue  # releitura que perde conteúdo (ex.: endereço encurtado)
        gain = plaus - base_plaus
        more_complete = (
            plaus >= base_plaus - 0.02
            and _letters(text) >= 1.3 * max(1, _letters(original.text))
            and original.text.strip().lower().replace(" ", "")
            in text.strip().lower().replace(" ", "")
        )
        # Salto de confiança: a mesma linha relida com segurança muito maior, texto
        # plausível e comprimento compatível (não é "maior confiança vence").
        confident = (
            conf >= 0.9
            and conf - base_conf >= 0.15
            and plaus >= max(0.8, base_plaus - 0.05)
            and _letters(text) >= 0.7 * _letters(original.text)
        )
        if gain >= settings.min_gain or (more_complete and conf >= 0.8) or confident:
            score = gain + 0.1 * (conf - base_conf)
            if best is None or score > best[0]:
                best = (score, index)
                reason = (
                    f"plausibilidade {base_plaus:.2f}→{plaus:.2f}, confiança "
                    f"{base_conf:.2f}→{conf:.2f}"
                    + (
                        "; leitura mais completa"
                        if more_complete and gain < settings.min_gain
                        else ""
                    )
                    + (
                        "; releitura muito mais segura"
                        if confident and gain < settings.min_gain
                        else ""
                    )
                )
    return (best[1] if best else None), reason


# --------------------------------------------------------------------------- texto ausente


def find_missing_candidates(
    rgb: np.ndarray, regions: Sequence[TextRegion], limit: int
) -> list[BoundingBox]:
    """Balões claros com tinta tipográfica e sem região de OCR (candidatos)."""
    import cv2

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    bright = (gray > 215).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(bright, connectivity=4)
    covered = np.zeros((h, w), dtype=bool)
    for r in regions:
        b = r.bbox
        covered[b.y : b.y + b.height, b.x : b.x + b.width] = True
    out: list[BoundingBox] = []
    stats_arr = np.asarray(stats)
    for label in range(1, count):
        x, y, bw, bh, area = (int(v) for v in stats_arr[label])
        if area < 1500 or bw > 0.95 * w or bw < 40 or bh < 25 or bh > 1.2 * w:
            continue
        comp = np.asarray(labels[y : y + bh, x : x + bw]) == label
        filled = comp.copy()
        # fecha os buracos (as letras) do balão
        inv = (~comp).astype(np.uint8)
        n_holes, hole_labels, hole_stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
        hole_stats_arr = np.asarray(hole_stats)
        hole_map = np.asarray(hole_labels)
        for hl in range(1, n_holes):
            hx, hy, hw_, hh, _ = (int(v) for v in hole_stats_arr[hl])
            if hx > 0 and hy > 0 and hx + hw_ < bw and hy + hh < bh:
                filled |= hole_map == hl
        ink = filled & ~comp & (gray[y : y + bh, x : x + bw] < 110)
        if ink.sum() < 40:
            continue
        if covered[y : y + bh, x : x + bw][ink].mean() > 0.1:
            continue  # já tem OCR
        _n_ink, _, ink_stats, _ = cv2.connectedComponentsWithStats(
            ink.astype(np.uint8), connectivity=8
        )
        ink_arr = np.asarray(ink_stats)[1:]
        if len(ink_arr) < 3:
            continue
        heights = ink_arr[:, cv2.CC_STAT_HEIGHT]
        med = float(np.median(heights))
        similar = np.mean(np.abs(heights - med) <= 0.5 * med)
        if not (6 <= med <= 80 and similar >= 0.6):
            continue
        ys, xs = np.nonzero(ink)
        out.append(
            BoundingBox(
                x + int(xs.min()), y + int(ys.min()),
                int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1,
            )
        )  # fmt: skip
        if len(out) >= limit:
            break
    return out


# --------------------------------------------------------------------------- execução


def run_second_pass(
    reader: CropReader,
    rgb: np.ndarray,
    regions: Sequence[TextRegion],
    language: str,
    settings: SecondPassSettings,
    *,
    protected: frozenset[str] = frozenset(),
    allow_new: bool = True,
) -> tuple[list[TextRegion], SecondPassRecord, dict[str, dict[str, Any]]]:
    """Relê regiões suspeitas e procura texto ausente.

    Devolve (regiões finais, registro, anotações por região). As anotações dizem
    de qual passagem veio cada região e se a leitura continua incerta.
    """
    import cv2

    started = time.perf_counter()
    h, w = rgb.shape[:2]
    record = SecondPassRecord(
        settings=settings.to_dict(),
        first_pass=[r.to_dict() for r in regions],
        protected_regions=sorted(protected),
    )
    notes: dict[str, dict[str, Any]] = {r.id: {"ocr_pass": "first"} for r in regions}
    final = {r.id: r for r in regions}
    order = [r.id for r in regions]

    def out_of_time() -> bool:
        if time.perf_counter() - started > settings.max_seconds:
            if "max_seconds" not in record.limits_hit:
                record.limits_hit.append("max_seconds")
            return True
        return False

    targets = select_targets(regions, w, h, language, settings, protected)
    if len([r for r in regions if r.id not in protected]) and len(targets) >= settings.max_targets:
        record.limits_hit.append("max_targets")
    for region, reasons in targets:
        if out_of_time():
            break
        crop = _crop_box(region.bbox, w, h)
        x0, y0, x1, y1 = crop
        dark = float(cv2.cvtColor(rgb[y0:y1, x0:x1], cv2.COLOR_RGB2GRAY).mean()) < 100
        plan = strategies_for(reasons, dark, settings.max_attempts)
        attempts: list[dict[str, Any]] = []
        alternatives: list[tuple[str, BoundingBox, str, float]] = []
        for strategy in plan:
            if out_of_time():
                break
            record.attempts += 1
            try:
                text, conf = _attempt(reader, rgb, crop, strategy)
            except Exception as exc:  # motor de OCR é externo: registra e segue
                attempts.append({"strategy": strategy, "error": str(exc)})
                continue
            attempts.append({"strategy": strategy, "text": text, "confidence": round(conf, 4)})
            if text:
                alternatives.append((strategy, region.bbox, text, conf))
        neighbours = [r.text for r in regions if r.id != region.id
                      and _overlap(r.bbox, region.bbox) > 0]  # fmt: skip
        index, why = choose(region, alternatives, language, settings, neighbours)
        entry: dict[str, Any] = {
            "region_id": region.id,
            "reasons": reasons,
            "strategies": plan,
            "attempts": attempts,
            "first_pass": {"text": region.text, "confidence": region.confidence},
        }
        if index is not None:
            strategy, box, text, conf = alternatives[index]
            final[region.id] = replace(region, text=text, confidence=round(min(conf, 1.0), 4))
            notes[region.id] = {"ocr_pass": "second", "strategy": strategy,
                                "first_pass_text": region.text}  # fmt: skip
            entry.update(selected=strategy, reason=why, text=text)
        else:
            entry.update(selected="first_pass", reason=why)
        best = final[region.id]
        uncertain = plausibility(best.text, language) < 0.6 or (best.confidence or 1.0) < 0.7
        if uncertain:
            notes[region.id]["uncertain"] = True
        entry["uncertain"] = uncertain
        record.targets.append(entry)

    if settings.missing_text and not out_of_time():
        # F4-03: uma leitura sem crédito (confiança baixa e texto implausível, como
        # um traço lido como "一" sobre um quadro inteiro) não prova que a área foi
        # lida e não pode esconder um balão da busca.
        credible = [r for r in regions if is_credible(r, language)]
        candidates = find_missing_candidates(rgb, credible, settings.max_missing)
        if len(candidates) >= settings.max_missing:
            record.limits_hit.append("max_missing")
        serial = 0
        for box in candidates:
            if out_of_time():
                break
            gray = cv2.cvtColor(
                rgb[box.y : box.y + box.height, box.x : box.x + box.width], cv2.COLOR_RGB2GRAY
            )
            item: dict[str, Any] = {"bbox": box.to_dict(), "lines": [], "accepted": False}
            # F4-01: o candidato pode ser uma área clara grande (o fundo do quadro) que
            # contém texto já lido. Uma faixa que cobre uma região existente não é texto
            # ausente: relê-la criava uma cópia com a largura do quadro inteiro.
            lines = []
            for ly0, ly1 in split_lines(gray):
                line_box = BoundingBox(box.x, box.y + ly0, box.width, ly1 - ly0)
                if any(_overlap(line_box, r.bbox) > 0.5 for r in credible):
                    item["lines"].append({"bbox": line_box.to_dict(),
                                          "skipped": "já lida na primeira passagem"})  # fmt: skip
                    continue
                lines.append(line_box)
            accepted: list[tuple[BoundingBox, str, float]] = []
            for line_box in lines:
                crop = _crop_box(line_box, w, h)
                reading: tuple[str, float] | None = None
                tried: list[dict[str, Any]] = []
                for strategy in ("upscale", "contrast")[: settings.max_attempts]:
                    if out_of_time():
                        break
                    record.attempts += 1
                    try:
                        text, conf = _attempt(reader, rgb, crop, strategy)
                    except Exception as exc:
                        tried.append({"strategy": strategy, "error": str(exc)})
                        continue
                    tried.append({"strategy": strategy, "text": text, "confidence": round(conf, 4)})
                    if conf >= 0.85 and _letters(text) >= 2 and plausibility(text, language) >= 0.7:
                        reading = (text, conf)
                        break
                item["lines"].append({"bbox": line_box.to_dict(), "attempts": tried})
                if reading is not None:
                    accepted.append((line_box, *reading))
            # Só aceita o candidato se a maior parte das linhas foi lida com segurança.
            if accepted and len(accepted) >= max(1, (len(lines) + 1) // 2):
                if not allow_new:
                    item["reason"] = "página com correção manual: só sugestão"
                else:
                    ids = []
                    for b, text, conf in accepted:
                        serial += 1
                        rid = f"m{serial:03d}"
                        final[rid] = TextRegion(
                            id=rid, bbox=b, text=text, confidence=round(min(conf, 1.0), 4)
                        )
                        order.append(rid)
                        notes[rid] = {"ocr_pass": "missing", "uncertain": True}
                        ids.append(rid)
                    item.update(accepted=True, region_ids=ids)
                    # F4-03: a leitura sem crédito que cobria este texto era lixo
                    # (um traço lido como "一" sobre o quadro). Ela sai, registrada,
                    # para não disputar o balão com o texto real.
                    replaced = [
                        rid for rid in order
                        if rid in final and not rid.startswith("m")
                        and not is_credible(final[rid], language)
                        and _overlap(box, final[rid].bbox) >= 0.8
                    ]  # fmt: skip
                    for rid in replaced:
                        order.remove(rid)
                        notes.pop(rid, None)
                    if replaced:
                        item["replaced_regions"] = [
                            {"id": rid, "text": final[rid].text,
                             "confidence": final[rid].confidence} for rid in replaced
                        ]  # fmt: skip
            else:
                item["reason"] = "nenhuma leitura confiável e plausível"
            record.missing.append(item)
    record.seconds = time.perf_counter() - started
    return [final[i] for i in order], record, notes
