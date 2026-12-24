"""L'image : texte jamais sur le visage, enseignes à l'endroit, couleurs d'iPhone, vidéos brutes mises au format."""
from commun import *  # noqa: F403
from commun import _monter
from PIL import Image, ImageStat

print("Texte et visage")
rng, tailles = random.Random(5), []
textes = ["Moi quand le réveil sonne", "J'ai dit que je rentrais tôt.\nIl est tôt demain.",
          "Ma copine a rangé mes affaires de sport pour me faire plaisir.\nJe ne retrouverai plus jamais mes affaires de sport de ma vie."]
libres = 0
for n in range(600):
    haut = rng.uniform(-50, 1100)
    tete = (haut, haut + rng.uniform(150, 700))
    p = render.placer(textes[n % 3], rng.uniform(0.27, 0.45), tete)
    if p["libre"]:
        libres += 1
        tailles.append(p["taille"])
        bas = p["haut"] + p["hauteur"]
        assert bas <= tete[0] or p["haut"] >= tete[1], (tete, p)
        assert p["haut"] >= render.ZONE_HAUT and bas <= render.ZONE_BAS, (tete, p)
verifier(libres > 500 and min(tailles) >= 44, f"600 positions de tête : le texte ne touche jamais le visage ({libres} placés, taille {min(tailles)} à {max(tailles)})")
serre = render.placer(textes[2], 0.4, (300, 1450))
verifier(not serre["libre"], "aucune place à côté du visage : signalé, pour changer d'extrait ou de clip")
fiche = {"tetes": [[1, 0.2, 0.4], [2, 0.3, 0.5], [3]], "ecrit": "", "texte": "x"}
z = videotheque.tete(fiche, 0.9, 2.2)
verifier(z[0] <= 0.2 and z[1] >= 0.5 and videotheque.tete({"tetes": [[1], [2]]}, 0, 3) is None,
         "tête qui bouge : toute la zone parcourue pendant l'extrait est protégée")

print("Montage")
app = jobs.App()
store.ecrire("clips", {f"clip{i}.mp4": {"tetes": [[t, 0.2, 0.42] for t in range(0, 14)], "ecrit": "PIZZA" if i % 2 else "", "texte": f"clip {i}"}
                       for i in range(7)})
miroirs, visages = 0, 0
for n in range(60):
    reel = {"phrase": textes[n % 3], "id": f"x{n}"}
    planner.habiller(app, reel, set())
    v = reel["recette"]
    miroirs += v["miroir"] and int(reel["clip"][4]) % 2
    t, p = render.tete_a_l_image(v), render.placer(reel["phrase"], v["texte_y"], render.tete_a_l_image(v))
    visages += not (p["haut"] + p["hauteur"] <= t[0] or p["haut"] >= t[1])
verifier(miroirs == 0 and visages == 0, "60 Reels préparés : aucune enseigne à l'envers, aucun texte sur le visage")

# trois textes veulent le même clip en premier : chacun en reçoit un choisi pour lui, jamais un clip au hasard
liste = [{"phrase": textes[0], "clips_voulus": v} for v in (["clip1.mp4", "clip2.mp4"], ["clip1.mp4"], ["clip1.mp4", "clip3.mp4", "clip2.mp4"], ["clip2.mp4", "clip1.mp4", "clip4.mp4"])]
debut = time.time()
donnes = planner.repartir(app, liste, {"clip6.mp4"})
verifier(donnes[1] == "clip1.mp4" and len(set(donnes.values())) == 4 and all(donnes[i] in liste[i]["clips_voulus"] for i in range(4)),
         f"chaque texte reçoit une vidéo choisie pour lui, même quand plusieurs veulent la même ({time.time() - debut:.1f} s)")

print("Couleurs filmées à l'iPhone (HDR)")
ff = [render.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
hdr = tmp / "clips" / "hdr.mp4"
subprocess.run(ff + ["-f", "lavfi", "-i", "color=c=0xB08070:size=1080x1920:rate=30:duration=4", "-vf",
                     "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc:range=tv", "-c:v", "libx264", "-preset", "ultrafast",
                     "-pix_fmt", "yuv420p", "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", str(hdr)], check=True)
recette = {**render.variation(rng, 4, {"duree_min": 5, "duree_max": 6}), "lum": 0, "sat": 1}
fait = _monter(hdr, "Couleurs", recette, tmp / "sorties" / "hdr.mp4")


def couleur(chemin):
    subprocess.run(ff + ["-ss", "1", "-i", str(chemin), "-frames:v", "1", "-vf",
                         "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,crop=200:200:20:1650", str(tmp / "c.png")], check=True)
    return ImageStat.Stat(Image.open(tmp / "c.png").convert("HSV")).mean[1]


verifier(render.infos(hdr)["hdr"] and not render.infos(fait)["hdr"], "vidéo HDR reconnue ; le Reel sort en couleurs normales")
verifier(couleur(fait) > couleur(hdr) * 1.3, f"la peau n'est plus grise : couleurs {couleur(fait) / couleur(hdr):.1f} fois plus vives que les pixels bruts")
table, render.TABLE_HDR = render.TABLE_HDR, tmp / "table_abimee.cube"
render.TABLE_HDR.write_text("pas une table")
secours = _monter(hdr, "Couleurs", recette, tmp / "sorties" / "secours.mp4")
render.TABLE_HDR = table
verifier(render.infos(secours)["duree"] >= 4 and "conversion des couleurs" in store.ERREURS.read_text(),
         "conversion en panne : le Reel est monté quand même, et la raison est gardée")
verifier(recette["vitesse"] < 1 and render.infos(fait)["duree"] >= 4, "clip trop court : ralenti, pour laisser le temps de lire")

print("Vidéos brutes mises au format")
large = fabriquer_video("large", "1920x1080", 5)
v = render.infos(render.alleger(large, tmp / "large9.mp4", 1, 3))
verifier((v["largeur"], v["hauteur"]) == (606, 1078) or abs(v["largeur"] / v["hauteur"] - 9 / 16) < 0.01, "vidéo filmée à l'horizontale : recadrée en vertical")
verifier(2.8 <= v["duree"] <= 3.2, "extrait de la bonne durée")
v = render.infos(render.alleger(hdr, tmp / "hdr9.mp4"))
verifier(not v["hdr"] and v["largeur"] == 1080, "vidéo HDR envoyée sur Telegram : convertie dès l'arrivée")
try:
    (tmp / "faux.mp4").write_bytes(b"pas une video" * 2000)
    render.alleger(tmp / "faux.mp4", tmp / "faux9.mp4")
    verifier(False, "fichier illisible refusé")
except render.MontageErreur:
    verifier(not (tmp / "faux9.mp4").exists(), "fichier illisible refusé, sans rien laisser derrière")

print("Anciens Reels de la réserve")
store.ecrire("clips", {**store.lire("clips", {}), "hdr.mp4": {"tetes": [[1, 0.2, 0.42]], "ecrit": "", "texte": "hdr"}})
base = {"debut": 0, "duree": 5, "vitesse": 1, "miroir": False, "zoom": 1, "cadre_x": .5, "cadre_y": .5, "lum": 0, "sat": 1, "texte_y": .36}
retire = {"id": "a", "phrase": textes[0], "clip": "disparu.mp4", "recette": dict(base)}
planner.remettre_a_niveau(app, retire)
envers = {"id": "b", "phrase": textes[0], "clip": "clip1.mp4", "recette": {**base, "miroir": True}}
planner.remettre_a_niveau(app, envers)
bon = {"id": "c", "phrase": textes[0], "clip": "clip2.mp4", "recette": dict(base)}
planner.remettre_a_niveau(app, bon)
verifier(retire["clip"] in app.source.lister(), "vidéo retirée depuis : une autre prend sa place")
verifier(envers["clip"] == "clip1.mp4" and not envers["recette"]["miroir"], "enseigne à l'envers : remontée à l'endroit, même vidéo")
verifier(bon["clip"] == "clip2.mp4" and bon["recette"]["visage"] == [0.2, 0.42] and bon["recette"]["duree"] == 5,
         "bon montage gardé, avec la vraie position du visage")
print("\nTout est bon.")
