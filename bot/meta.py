"""API officielle Instagram (Facebook Login) : publication, sons, statistiques, veille, jeton.

Tout passe par graph.facebook.com / rupload.facebook.com. Aucune automatisation de l'app ou du site.
"""
import json
import os
import subprocess
import time

import requests

CHAMPS_INSIGHTS = ["views", "reach", "likes", "comments", "shares", "saved",
                   "ig_reels_avg_watch_time", "ig_reels_video_view_total_time"]
CHAMPS_VEILLE = [
    "id,caption,comments_count,like_count,view_count,media_type,media_product_type,timestamp,permalink,media_url,thumbnail_url",
    "id,caption,comments_count,like_count,view_count,media_type,media_product_type,timestamp,permalink,media_url",
    "id,caption,comments_count,like_count,view_count,media_type,media_product_type,timestamp,permalink",
    "id,comments_count,like_count,view_count",
]


class MetaErreur(RuntimeError):
    def __init__(self, message, code=None, sous_code=None, http=None):
        super().__init__(message)
        self.code, self.sous_code, self.http = code, sous_code, http

    @property
    def parametre_refuse(self) -> bool:
        return self.code == 100

    @property
    def jeton_invalide(self) -> bool:
        return self.code == 190

    @property
    def limite_atteinte(self) -> bool:
        return self.sous_code == 2207042 or self.code in (4, 17, 32, 613)


class Meta:
    def __init__(self, jeton: str, version: str = "v27.0", ig_id: str = ""):
        self.jeton = jeton
        self.graph = f"https://graph.facebook.com/{version}"
        self.ig_id = ig_id

    # ------------------------------------------------------------------ bas niveau
    def _appel(self, methode: str, chemin: str, params=None, delai=60, auth=True):
        entetes = {"Authorization": f"Bearer {self.jeton}"} if auth else {}
        url = chemin if chemin.startswith("http") else self.graph + chemin
        try:
            if methode == "GET":
                r = requests.get(url, params=params, headers=entetes, timeout=delai)
            else:
                r = requests.post(url, data=params, headers=entetes, timeout=delai)
        except requests.RequestException as err:
            raise MetaErreur(f"Meta injoignable : {type(err).__name__}") from None
        try:
            rep = r.json()
        except ValueError:
            raise MetaErreur(f"Réponse Meta illisible (HTTP {r.status_code})", http=r.status_code) from None
        if isinstance(rep, dict) and rep.get("error"):
            err = rep["error"]
            message = err.get("error_user_msg") or err.get("message") or "erreur inconnue"
            raise MetaErreur(message, err.get("code"), err.get("error_subcode"), r.status_code)
        return rep

    # ------------------------------------------------------------------ compte
    def trouver_compte(self) -> dict:
        """Cherche le compte Instagram pro relié à une Page Facebook de l'utilisateur."""
        rep = self._appel("GET", "/me/accounts", {
            "fields": "name,instagram_business_account{id,username}", "limit": 100})
        for page in rep.get("data", []):
            ig = page.get("instagram_business_account")
            if ig:
                self.ig_id = ig["id"]
                return {"ig_id": ig["id"], "username": ig.get("username", ""), "page": page.get("name", "")}
        raise MetaErreur("Aucun compte Instagram professionnel relié à une Page Facebook n'a été trouvé "
                         "avec ce jeton (voir GUIDE_INSTALLATION.md, étape 1).")

    def profil(self) -> dict:
        return self._appel("GET", f"/{self.ig_id}", {
            "fields": "username,name,biography,followers_count,follows_count,media_count,website,profile_picture_url"})

    def mes_medias(self, limite: int = 50) -> list:
        rep = self._appel("GET", f"/{self.ig_id}/media", {
            "fields": "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count",
            "limit": limite})
        return rep.get("data", [])

    def abonnes_en_ligne(self) -> dict:
        """Heures où les abonnés sont en ligne (si Meta fournit encore cette mesure)."""
        try:
            rep = self._appel("GET", f"/{self.ig_id}/insights", {"metric": "online_followers", "period": "lifetime"})
            valeurs = rep["data"][0]["values"]
            return next((v["value"] for v in reversed(valeurs) if v.get("value")), {})
        except (MetaErreur, KeyError, IndexError):
            return {}

    # ------------------------------------------------------------------ statistiques
    def insights(self, media_id: str) -> dict:
        champs = list(CHAMPS_INSIGHTS)
        while champs:
            try:
                rep = self._appel("GET", f"/{media_id}/insights", {"metric": ",".join(champs)})
                break
            except MetaErreur as err:
                if not err.parametre_refuse or len(champs) <= 3:
                    raise
                champs = champs[:-1]  # retire la mesure la plus récente / la moins sûre et réessaie
        brut = {}
        for item in rep.get("data", []):
            valeur = None
            if item.get("values"):
                valeur = item["values"][0].get("value")
            elif item.get("total_value"):
                valeur = item["total_value"].get("value")
            brut[item["name"]] = valeur or 0
        return {
            "vues": brut.get("views", 0), "portee": brut.get("reach", 0), "likes": brut.get("likes", 0),
            "commentaires": brut.get("comments", 0), "partages": brut.get("shares", 0),
            "enregistrements": brut.get("saved", 0),
            "tps_moyen_s": round(brut.get("ig_reels_avg_watch_time", 0) / 1000, 2),
        }

    # ------------------------------------------------------------------ veille
    def decouverte(self, username: str, nb: int = 12) -> dict:
        """Business Discovery : profil public + dernières publications d'un autre compte pro."""
        derniere = None
        for champs in CHAMPS_VEILLE:
            requete = (f"business_discovery.username({username})"
                       f"{{username,name,followers_count,media_count,media.limit({nb}){{{champs}}}}}")
            try:
                rep = self._appel("GET", f"/{self.ig_id}", {"fields": requete})
                bd = rep["business_discovery"]
                bd["medias"] = bd.pop("media", {}).get("data", [])
                return bd
            except MetaErreur as err:
                derniere = err
                if not err.parametre_refuse:
                    break
        raise derniere

    # ------------------------------------------------------------------ sons
    def sons_tendance(self, recherche: str = "", type_audio: str = "music") -> list:
        params = {"audio_type": type_audio, "user_id": self.ig_id}
        if recherche:
            params["search_query"] = recherche
        rep = self._appel("GET", "/ig_audio", params)
        sons = rep.get("audio") or rep.get("data") or []
        return [{
            "audio_id": str(s.get("audio_id") or s.get("id")),
            "titre": s.get("title", ""),
            "artiste": s.get("display_artist") or s.get("ig_username") or "",
            "duree_s": round((s.get("duration_in_ms") or 0) / 1000),
        } for s in sons if s.get("audio_id") or s.get("id")]

    # ------------------------------------------------------------------ publication
    def limite(self) -> dict:
        rep = self._appel("GET", f"/{self.ig_id}/content_publishing_limit", {"fields": "quota_usage,config"})
        d = (rep.get("data") or [{}])[0]
        return {"utilise": d.get("quota_usage", 0), "total": (d.get("config") or {}).get("quota_total", 50)}

    def creer_conteneur(self, legende: str, audio: dict | None = None, essai: bool = False,
                        video_url: str = "") -> tuple[str, str]:
        params = {"media_type": "REELS"}
        if legende.strip():
            params["caption"] = legende
        if video_url:
            params["video_url"] = video_url
            if not essai:
                params["share_to_feed"] = "true"
        else:
            params["upload_type"] = "resumable"
        if audio:
            params["audio_configuration"] = json.dumps(audio)
        if essai:
            params["trial_params"] = json.dumps({"graduation_strategy": "SS_PERFORMANCE"})
        rep = self._appel("POST", f"/{self.ig_id}/media", params, delai=120)
        return rep["id"], rep.get("uri", "")

    def televerser(self, uri: str, chemin) -> None:
        taille = os.path.getsize(chemin)
        entetes = {"Authorization": f"OAuth {self.jeton}", "offset": "0", "file_size": str(taille)}
        try:
            with open(chemin, "rb") as f:
                r = requests.post(uri, data=f, headers=entetes, timeout=600)
            rep = r.json()
        except (requests.RequestException, ValueError) as err:
            raise MetaErreur(f"Envoi du fichier impossible : {type(err).__name__}") from None
        if not rep.get("success"):
            info = rep.get("debug_info") or rep.get("error") or {}
            raise MetaErreur(f"Envoi du fichier refusé : {info.get('message') or rep.get('message') or rep}")

    def attendre(self, conteneur: str, max_s: int = 330) -> None:
        """Attend que Meta ait fini de traiter la vidéo (FINISHED)."""
        debut = time.time()
        while True:
            rep = self._appel("GET", f"/{conteneur}", {"fields": "status_code,status"})
            code = rep.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise MetaErreur(f"Traitement de la vidéo en échec : {rep.get('status') or code}")
            if time.time() - debut > max_s:
                raise MetaErreur("La vidéo n'a pas fini d'être traitée par Meta au bout de 5 minutes.")
            time.sleep(10)

    def statut_conteneur(self, conteneur: str) -> str:
        """PUBLISHED, FINISHED, IN_PROGRESS, ERROR, EXPIRED… ou chaîne vide si Meta ne répond pas."""
        try:
            return self._appel("GET", f"/{conteneur}", {"fields": "status_code"}).get("status_code", "")
        except MetaErreur:
            return ""

    def publier_conteneur(self, conteneur: str) -> str:
        return self._appel("POST", f"/{self.ig_id}/media_publish", {"creation_id": conteneur}, delai=120)["id"]

    def lien(self, media_id: str) -> str:
        try:
            return self._appel("GET", f"/{media_id}", {"fields": "permalink"}).get("permalink", "")
        except MetaErreur:
            return ""

    def type_audio(self, media_id: str) -> str:
        """MUSIC ou ORIGINAL_SOUND : permet de vérifier qu'une musique a bien été attachée."""
        try:
            return self._appel("GET", f"/{media_id}", {"fields": "media_audio_type"}).get("media_audio_type", "")
        except MetaErreur:
            return ""

    # ------------------------------------------------------------------ jeton
    def etat_jeton(self, app_id: str, app_secret: str) -> dict:
        rep = self._appel("GET", "/debug_token", {
            "input_token": self.jeton, "access_token": f"{app_id}|{app_secret}"}, auth=False)
        d = rep.get("data", {})
        return {"valide": d.get("is_valid", False), "expire": d.get("expires_at", 0),
                "donnees_expire": d.get("data_access_expires_at", 0), "droits": d.get("scopes", [])}

    def nouveau_jeton(self, app_id: str, app_secret: str) -> str:
        rep = self._appel("GET", "/oauth/access_token", {
            "grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": app_secret,
            "fb_exchange_token": self.jeton}, auth=False)
        return rep["access_token"]


def enregistrer_secret(nom: str, valeur: str, pat: str) -> None:
    """Met à jour un secret GitHub du dépôt (outil « gh », présent sur les machines GitHub Actions)."""
    env = dict(os.environ, GH_TOKEN=pat)
    res = subprocess.run(["gh", "secret", "set", nom], input=valeur, text=True, env=env,
                         capture_output=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError("Impossible d'enregistrer le nouveau jeton dans les secrets GitHub "
                           "(vérifie le secret GH_PAT).")
