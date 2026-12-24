"""Montage : variation unique du clip + phrase incrustée, export 1080x1920 H.264 / AAC (ffmpeg)."""
import functools
import hashlib
import os
import random
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import store
from .config import RACINE, charger

L, H = 1080, 1920
ZONE_HAUT = 250                     # au-dessus : l'en-tête d'Instagram
ZONE_BAS = 1500                     # en dessous : la légende et les boutons d'Instagram
MARGE_MENTON, MARGE_TETE = 40, 25   # pixels laissés entre la tête et la phrase
LARGEUR_TEXTE = 860
TAILLES = (64, 60, 56, 52, 48, 44)  # texte de taille moyenne ; on ne descend que si la phrase ne tient pas
GRAISSE = "SemiBold"                # police Inter (variable) : Regular, Medium, SemiBold, Bold…
POLICES = [
    RACINE / "assets" / "fonts" / "Inter.ttf",
    RACINE / "assets" / "fonts" / "Poppins-ExtraBold.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
]
TABLE_HDR = RACINE / "assets" / "hdr_vers_normal.cube"
NORMALES = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]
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
    """Durée, piste son, taille affichée et couleurs HDR (lu dans la sortie de ffmpeg, sans ffprobe)."""
    res = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(chemin)], capture_output=True, text=True,
                         errors="replace", timeout=120)
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        raise MontageErreur(f"Vidéo illisible : {Path(str(chemin)).name[:60]}")
    duree = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    taille = re.search(r"Video:.*?, (\d{2,5})x(\d{2,5})", res.stderr)
    largeur, hauteur = (int(taille.group(1)), int(taille.group(2))) if taille else (0, 0)
    if re.search(r"rotation of -?(?:90|270)", res.stderr):       # filmé téléphone tourné : ffmpeg redresse l'image
        largeur, hauteur = hauteur, largeur
    return {"duree": duree, "audio": bool(re.search(r"Stream #.*Audio:", res.stderr)),
            "hdr": "arib-std-b67" in res.stderr, "largeur": largeur, "hauteur": hauteur}


def _couleurs(info: dict) -> str:
    """Filtre qui ramène une vidéo HDR d'iPhone à des couleurs normales (vide si la vidéo n'est pas en HDR).

    Sans lui, le Reel sort avec des couleurs HDR dans un fichier ordinaire : peau grise et image terne sur les écrans
    qui ne savent pas les lire. La table a été relevée sur le rendu d'Apple : les couleurs qu'il voit sur son iPhone.
    """
    if not info["hdr"] or not TABLE_HDR.exists():
        return ""
    return ("scale=in_color_matrix=bt2020:in_range=tv:out_range=pc,format=gbrp10le,"
            f"lut3d=file='{TABLE_HDR}':interp=tetrahedral,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
            "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv,")


def variation(rng: random.Random, duree_clip: float, cfg: dict, miroir: bool = True) -> dict:
    """Tire une variation de montage : découpe, miroir, vitesse ±5-10 %, recadrage, durée.

    « miroir=False » : le clip montre un texte lisible (enseigne, vêtement), qui apparaîtrait à l'envers.
    """
    duree = rng.uniform(cfg["duree_min"], cfg["duree_max"])
    dispo = max(duree_clip - 0.15, 1.0)
    sens = -1 if dispo < duree else rng.choice([-1, 1])        # clip court : ralenti, pour laisser le temps de lire
    vitesse = round(1 + sens * rng.uniform(0.05, 0.10), 3)
    besoin = duree * vitesse                      # secondes de clip consommées
    if besoin > dispo:
        besoin, duree = dispo, dispo / vitesse
    return {
        "debut": round(rng.uniform(0, max(dispo - besoin, 0)), 2),
        "duree": round(duree, 2),
        "vitesse": vitesse,
        "miroir": miroir and rng.random() < 0.5,
        "zoom": round(rng.uniform(1.0, 1.1), 3),
        "cadre_x": round(rng.uniform(0.3, 0.7), 2),
        "cadre_y": round(rng.uniform(0.0, 1.0), 2),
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


@functools.lru_cache(maxsize=512)
def _composer(phrase: str, taille: int) -> dict:
    """La phrase mise en lignes à cette taille : une ligne vide sépare la mise en place et la chute."""
    blocs = nettoyer(phrase).split("\n")
    police, lignes = _police(taille), []
    for bloc in blocs:
        lignes += ([""] if lignes else []) + _equilibrer(bloc, police, LARGEUR_TEXTE)
    maximum = 4 if len(" ".join(blocs).split()) <= 14 else 7
    contour, espacement = max(4, round(taille * 0.09)), round(taille * 0.18)
    boite = ImageDraw.Draw(Image.new("L", (1, 1))).multiline_textbbox(
        (0, 0), "\n".join(lignes), font=police, stroke_width=contour, spacing=espacement, align="center")
    return {"taille": taille, "police": police, "texte": "\n".join(lignes), "contour": contour, "espacement": espacement,
            "decalage": boite[1], "hauteur": boite[3] - boite[1],
            "tient": len([l for l in lignes if l]) <= maximum and all(police.getlength(l) <= LARGEUR_TEXTE for l in lignes)}


def placer(phrase: str, pos_y: float = 0.36, eviter: tuple[float, float] | None = None) -> dict:
    """Où et en quelle taille écrire la phrase. « eviter » : haut et bas de la tête en pixels.

    Sous le menton d'abord, sinon au-dessus de la tête, quitte à réduire un peu le texte. « libre » est faux si la
    phrase ne tient nulle part sans toucher le visage : il faut alors un autre extrait ou un autre clip.
    """
    blocs = [b for b in (_composer(phrase, t) for t in TAILLES) if b["tient"]] or [_composer(phrase, TAILLES[-1])]
    if not eviter:
        haut = pos_y * H - blocs[0]["hauteur"] / 2
        return {**blocs[0], "haut": int(max(ZONE_HAUT, min(haut, ZONE_BAS - blocs[0]["hauteur"]))), "libre": True}
    sous, sur = max(ZONE_HAUT, eviter[1] + MARGE_MENTON), min(ZONE_BAS, eviter[0] - MARGE_TETE)
    jeu = max(0.0, min((pos_y - 0.27) / 0.18, 1.0))              # petite variation d'un Reel à l'autre
    lisibles = [b for b in blocs if b["taille"] >= 56]
    for essais in (lisibles, [b for b in blocs if b["taille"] < 56]):
        for bloc in essais:
            reste = ZONE_BAS - sous - bloc["hauteur"]            # place libre sous le menton
            if reste >= 0:
                return {**bloc, "haut": int(sous + jeu * min(reste, 90)), "libre": True}
        for bloc in essais:
            reste = sur - ZONE_HAUT - bloc["hauteur"]            # place libre au-dessus de la tête
            if reste >= 0:
                return {**bloc, "haut": int(sur - bloc["hauteur"] - jeu * min(reste, 60)), "libre": True}
    return {**blocs[-1], "haut": ZONE_BAS - blocs[-1]["hauteur"], "libre": False}      # le plus bas possible


def tete_a_l_image(v: dict) -> tuple[float, float] | None:
    """Haut et bas de la tête en pixels dans l'image finale (après zoom et recadrage), ou None si on n'en voit pas."""
    if not v.get("visage"):
        return None
    hz = 2 * round(H * v["zoom"] / 2)
    decalage = (hz - H) * v["cadre_y"]
    return v["visage"][0] * hz - decalage, v["visage"][1] * hz - decalage


def image_texte(phrase: str, sortie: Path, pos_y: float = 0.36, eviter: tuple[float, float] | None = None) -> Path:
    """Phrase en blanc avec contour noir, centrée, dans la zone sûre. PNG transparent 1080x1920."""
    p = placer(phrase, pos_y, eviter)
    img = Image.new("RGBA", (L, H), (0, 0, 0, 0))
    ImageDraw.Draw(img).multiline_text((L / 2, p["haut"] - p["decalage"]), p["texte"], font=p["police"], fill="white",
                                       anchor="ma", align="center", spacing=p["espacement"],
                                       stroke_width=p["contour"], stroke_fill="black")
    img.save(sortie)
    return sortie


def monter(source: Path, phrase: str, v: dict, sortie: Path) -> Path:
    """Fabrique le Reel final. Même recette = même résultat (l'aperçu validé est ce qui sera publié)."""
    sortie.parent.mkdir(parents=True, exist_ok=True)
    info = infos(source)
    lz, hz = 2 * round(L * v["zoom"] / 2), 2 * round(H * v["zoom"] / 2)
    calque, couleurs = image_texte(phrase, sortie.with_suffix(".png"), v["texte_y"], tete_a_l_image(v)), _couleurs(info)
    video = (f"[0:v]setpts=PTS/{v['vitesse']},scale={lz}:{hz}:force_original_aspect_ratio=increase,"
             f"crop={L}:{H}:(iw-{L})*{v['cadre_x']}:(ih-{H})*{v['cadre_y']},setsar=1," + couleurs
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
            "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p", "-r", "30", *NORMALES,
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(sortie)]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode != 0 and couleurs:                 # conversion refusée : mieux vaut un Reel un peu pâle que pas de Reel
        store.erreur("conversion des couleurs", res.stderr.strip()[-200:])
        res = subprocess.run([x.replace(couleurs, "") for x in cmd if x not in NORMALES], capture_output=True, text=True,
                             errors="replace")
    calque.unlink(missing_ok=True)
    if res.returncode != 0 or not sortie.exists() or sortie.stat().st_size < 10_000:
        raise MontageErreur(f"Montage en échec ({source.name}) : {res.stderr.strip()[-300:]}")
    return sortie


def alleger(source: Path, sortie: Path, debut: float = 0.0, duree: float = 45.0) -> Path:
    """Vidéo brute → clip prêt à monter : vertical 9:16, 1080 px de large au plus, couleurs normales, H.264, ~5 Mbit/s."""
    sortie.parent.mkdir(parents=True, exist_ok=True)
    couleurs = _couleurs(infos(source))
    res = subprocess.run([
        ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", str(round(debut, 2)), "-t", str(round(duree, 2)),
        "-i", str(source), "-vf",
        "crop='trunc(min(iw,ih*9/16)/2)*2':'trunc(min(ih,iw*16/9)/2)*2',scale='trunc(min(1080,iw)/2)*2':-2,setsar=1,"
        f"fps=30,{couleurs}format=yuv420p", *NORMALES,
        "-c:v", "libx264", "-preset", os.environ.get("BOT_PRESET", "medium"), "-crf", "23", "-maxrate", "5M", "-bufsize", "10M",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(sortie)], capture_output=True, text=True, errors="replace")
    if res.returncode != 0 or not sortie.exists() or sortie.stat().st_size < 10_000:
        sortie.unlink(missing_ok=True)
        raise MontageErreur(f"Vidéo illisible ({res.stderr.strip()[-160:]})")
    return sortie


def capture(source: str, sortie: Path, instant: float = 1.0) -> Path | None:
    """Extrait une image (fichier local ou URL) pour lire la phrase d'un Reel en veille."""
    res = subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", str(instant),
                          "-i", source, "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", str(sortie)],
                         capture_output=True, timeout=90)
    return sortie if res.returncode == 0 and sortie.exists() else None
