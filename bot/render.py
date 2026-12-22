"""Montage : variation unique du clip + phrase incrustée, export 1080x1920 H.264 / AAC (ffmpeg)."""
import hashlib
import os
import random
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import RACINE, charger

L, H = 1080, 1920
ZONE_HAUT = int(H * 0.15) + 10      # rien dans les 15 % du haut
ZONE_BAS = int(H * 0.75) - 10       # rien dans les 25 % du bas
MARGE_VISAGE = 45                   # pixels laissés entre le visage et la phrase
LARGEUR_TEXTE = 860
GRAISSE = "SemiBold"                # police Inter (variable) : Regular, Medium, SemiBold, Bold…
POLICES = [
    RACINE / "assets" / "fonts" / "Inter.ttf",
    RACINE / "assets" / "fonts" / "Poppins-ExtraBold.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
]
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍←-⇿]")


class MontageErreur(RuntimeError):
    pass


def ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if not exe:
            raise MontageErreur("ffmpeg introuvable.") from None
        return exe


def infos(chemin: Path) -> dict:
    """Durée et présence d'une piste son (lu dans la sortie de ffmpeg, sans ffprobe)."""
    res = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(chemin)], capture_output=True, text=True,
                         errors="replace", timeout=120)
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        raise MontageErreur(f"Vidéo illisible : {Path(str(chemin)).name[:60]}")
    duree = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return {"duree": duree, "audio": bool(re.search(r"Stream #.*Audio:", res.stderr))}


def variation(rng: random.Random, duree_clip: float, cfg: dict) -> dict:
    """Tire une variation de montage : découpe, miroir, vitesse ±5-10 %, recadrage, durée 6-12 s."""
    vitesse = round(1 + rng.choice([-1, 1]) * rng.uniform(0.05, 0.10), 3)
    duree = rng.uniform(cfg["duree_min"], cfg["duree_max"])
    besoin = duree * vitesse                      # secondes de clip consommées
    dispo = max(duree_clip - 0.15, 1.0)
    if besoin > dispo:
        besoin, duree = dispo, dispo / vitesse
    return {
        "debut": round(rng.uniform(0, max(dispo - besoin, 0)), 2),
        "duree": round(duree, 2),
        "vitesse": vitesse,
        "miroir": rng.random() < 0.5,
        "zoom": round(rng.uniform(1.0, 1.08), 3),
        "cadre_x": round(rng.uniform(0.3, 0.7), 2),
        "cadre_y": round(rng.uniform(0.3, 0.7), 2),
        "lum": round(rng.uniform(-0.02, 0.02), 3),
        "sat": round(rng.uniform(0.97, 1.05), 3),
        "texte_y": round(rng.uniform(0.27, 0.45), 3),
    }


def signature(clip: str, v: dict) -> str:
    return hashlib.sha1(f"{clip}|{sorted(v.items())}".encode()).hexdigest()[:10]


def etiquette(v: dict) -> str:
    morceaux = [f"début {v['debut']}s", f"{v['duree']}s", f"x{v['vitesse']}", f"zoom {v['zoom']}"]
    if v["miroir"]:
        morceaux.append("miroir")
    return " · ".join(morceaux)


def nettoyer(phrase: str) -> str:
    """Sans emoji ni guillemets autour ; les retours à la ligne (mise en place / chute) sont gardés, 3 blocs au plus."""
    blocs = [re.sub(r"\s+", " ", b).strip() for b in _EMOJI.sub("", phrase).split("\n")]
    blocs = [b for b in blocs if b]
    if len(blocs) > 3:
        blocs = blocs[:2] + [" ".join(blocs[2:])]
    return "\n".join(blocs).strip(" \"«»")


def _police(taille: int) -> ImageFont.FreeTypeFont:
    for p in POLICES:
        if p.exists():
            police = ImageFont.truetype(str(p), taille)
            try:
                police.set_variation_by_name(GRAISSE)      # police variable : choisir la graisse
            except (OSError, ValueError):
                pass                                        # police fixe : rien à régler
            return police
    raise MontageErreur("Aucune police grasse trouvée (assets/fonts).")


def _lignes(mots: list[str], police, largeur: int) -> list[str]:
    lignes, courante = [], ""
    for mot in mots:
        essai = f"{courante} {mot}".strip()
        if courante and police.getlength(essai) > largeur:
            lignes.append(courante)
            courante = mot
        else:
            courante = essai
    return lignes + [courante] if courante else lignes


def _equilibrer(bloc: str, police, largeur: int) -> list[str]:
    """Coupe en lignes de longueurs proches : jamais un « ? » ou un dernier mot tout seul sur sa ligne."""
    mots = []
    for mot in bloc.split():                      # la ponctuation double reste collée au mot d'avant
        if mots and mot in ("?", "!", ":", ";", "%", "»", "?!", "!!", "…"):
            mots[-1] += f" {mot}"
        else:
            mots.append(mot)
    lignes = _lignes(mots, police, largeur)
    while largeur > 300:                          # on resserre tant que le nombre de lignes ne change pas
        essai = _lignes(mots, police, largeur - 20)
        if len(essai) > len(lignes) or any(police.getlength(l) > largeur - 20 for l in essai):
            break
        lignes, largeur = essai, largeur - 20
    return lignes


def image_texte(phrase: str, sortie: Path, pos_y: float = 0.36, eviter: tuple[float, float] | None = None) -> Path:
    """Phrase en blanc gras avec contour noir, centrée, dans la zone sûre. PNG transparent 1080x1920.

    « eviter » : haut et bas du visage en pixels. La phrase se place alors juste dessous, sinon juste dessus.
    """
    blocs = nettoyer(phrase).split("\n")
    maximum = 4 if len(" ".join(blocs).split()) <= 14 else 7
    for taille in range(64, 40, -4):              # texte de taille moyenne (plus petit que les gros titres)
        police = _police(taille)
        lignes = []
        for bloc in blocs:                        # une ligne vide entre la mise en place et la chute
            lignes += ([""] if lignes else []) + _equilibrer(bloc, police, LARGEUR_TEXTE)
        if len([l for l in lignes if l]) <= maximum and all(police.getlength(l) <= LARGEUR_TEXTE for l in lignes):
            break
    contour = max(4, round(taille * 0.09))
    texte = "\n".join(lignes)
    img = Image.new("RGBA", (L, H), (0, 0, 0, 0))
    dessin = ImageDraw.Draw(img)
    espacement = round(taille * 0.18)
    boite = dessin.multiline_textbbox((0, 0), texte, font=police, stroke_width=contour, spacing=espacement,
                                      align="center")
    hauteur = boite[3] - boite[1]
    haut = int(pos_y * H - hauteur / 2)
    if eviter:
        sous, sur = eviter[1] + MARGE_VISAGE, eviter[0] - MARGE_VISAGE
        jeu = max(0.0, min((pos_y - 0.27) / 0.18, 1.0))          # petite variation d'un Reel à l'autre
        if ZONE_BAS - sous >= hauteur:                           # la phrase tient sous le menton
            haut = int(sous + jeu * min(ZONE_BAS - sous - hauteur, 90))
        elif sur - ZONE_HAUT >= hauteur:                         # sinon au-dessus du front
            haut = int(sur - hauteur - jeu * min(sur - ZONE_HAUT - hauteur, 60))
        else:                                                    # sinon le plus bas possible : jamais sur les yeux
            haut = ZONE_BAS - hauteur
    haut = max(ZONE_HAUT, min(haut, ZONE_BAS - hauteur))
    dessin.multiline_text((L / 2, haut - boite[1]), texte, font=police, fill="white", anchor="ma",
                          align="center", spacing=espacement, stroke_width=contour, stroke_fill="black")
    img.save(sortie)
    return sortie


def monter(source: Path, phrase: str, v: dict, sortie: Path) -> Path:
    """Fabrique le Reel final. Même recette = même résultat (l'aperçu validé est ce qui sera publié)."""
    sortie.parent.mkdir(parents=True, exist_ok=True)
    info = infos(source)
    lz, hz = 2 * round(L * v["zoom"] / 2), 2 * round(H * v["zoom"] / 2)
    eviter = None
    if v.get("visage"):                    # zone du visage ramenée dans l'image finale (zoom + recadrage)
        decalage = (hz - H) * v["cadre_y"]
        eviter = (v["visage"][0] * hz - decalage, v["visage"][1] * hz - decalage)
    calque = image_texte(phrase, sortie.with_suffix(".png"), v["texte_y"], eviter)
    video = (f"[0:v]setpts=PTS/{v['vitesse']},scale={lz}:{hz}:force_original_aspect_ratio=increase,"
             f"crop={L}:{H}:(iw-{L})*{v['cadre_x']}:(ih-{H})*{v['cadre_y']},setsar=1,"
             + ("hflip," if v["miroir"] else "")
             + f"eq=brightness={v['lum']}:saturation={v['sat']},fps=30,format=yuv420p[fond];"
             "[fond][1:v]overlay=0:0:format=auto[v]")
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
           "-ss", str(v["debut"]), "-t", str(round(v["duree"] * v["vitesse"], 3)), "-i", str(source),
           "-i", str(calque)]
    garder = v.get("son_clip", charger().get("garder_son_clip", True))
    if info["audio"] and garder:
        filtres = video + f";[0:a]atempo={v['vitesse']},aresample=48000[a]"
    else:  # son du clip retiré (seule la musique ajoutée par Instagram s'entendra) ou absent : piste silencieuse
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        filtres = video + ";[2:a]anull[a]"
    cmd += ["-filter_complex", filtres, "-map", "[v]", "-map", "[a]", "-t", str(v["duree"]),
            "-c:v", "libx264", "-preset", os.environ.get("BOT_PRESET", "medium"), "-profile:v", "high", "-crf", "20",
            "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(sortie)]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    calque.unlink(missing_ok=True)
    if res.returncode != 0 or not sortie.exists() or sortie.stat().st_size < 10_000:
        raise MontageErreur(f"Montage en échec ({source.name}) : {res.stderr.strip()[-300:]}")
    return sortie


def capture(source: str, sortie: Path, instant: float = 1.0) -> Path | None:
    """Extrait une image (fichier local ou URL) pour lire la phrase d'un Reel en veille."""
    res = subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", str(instant),
                          "-i", source, "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", str(sortie)],
                         capture_output=True, timeout=90)
    return sortie if res.returncode == 0 and sortie.exists() else None


def planche(source: Path, sortie: Path) -> Path | None:
    """Trois instants du clip côte à côte (début, milieu, fin) : sert à repérer où se trouve le visage."""
    sortie.parent.mkdir(parents=True, exist_ok=True)
    duree = infos(source)["duree"]
    vues = []
    for k, part in enumerate((0.15, 0.5, 0.85)):
        vue = capture(str(source), sortie.with_name(f"{sortie.stem}-{k}.jpg"), round(duree * part, 2))
        if vue:
            vues.append(Image.open(vue).convert("RGB").resize((270, 480)))
            vue.unlink(missing_ok=True)
    if not vues:
        return None
    image = Image.new("RGB", (270 * len(vues), 480), "black")
    for k, vue in enumerate(vues):
        image.paste(vue, (270 * k, 0))
    image.save(sortie, quality=82)
    return sortie
