"""Étape 2 — Claude lit chaque article retenu et en extrait des faits structurés.

On force une réponse au format JSON via un « outil » (tool use) : Claude ne peut
répondre qu'en remplissant le schéma ci-dessous. Aucune donnée personnelle
(nom, âge, origine, nationalité) n'est demandée ni conservée.
"""
import os

from .communes import NOMS

COMMUNES = sorted(NOMS.values()) + ["inconnue"]

SCHEMA = {
    "name": "enregistrer_faits",
    "description": "Enregistre les agressions décrites dans l'article.",
    "input_schema": {
        "type": "object",
        "properties": {
            "pertinent": {"type": "boolean",
                          "description": "Vrai seulement si l'article relate au moins un fait précis de violence contre des personnes ou des véhicules, survenu à Mayotte."},
            "evenements": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "date": {"type": ["string", "null"], "description": "Date du fait, AAAA-MM-JJ. null si inconnue."},
                        "commune": {"type": "string", "enum": COMMUNES},
                        "lieu": {"type": ["string", "null"],
                                 "description": "Village, quartier ou lieu-dit (ex. Kawéni, Majicavo, Tsararano). Jamais d'adresse précise."},
                        "axe": {"type": ["string", "null"], "description": "Route nationale si citée : RN1, RN2, RN3, RN4…"},
                        "type": {"type": "string", "enum": [
                            "agression_physique", "vol_avec_violence", "caillassage",
                            "barrage_coupeurs_de_route", "rixe_affrontement",
                            "intrusion_etablissement", "violence_sexuelle", "autre_violence"]},
                        "lien_drogue_alcool": {"type": "boolean",
                                               "description": "Vrai si l'article relie ce fait à la drogue (dont « la chimique ») ou à l'alcool."},
                        "sur_route": {"type": "boolean"},
                        "abords_ecole": {"type": "boolean", "description": "Dans ou près d'un établissement scolaire, ou visant un bus scolaire."},
                        "creneau": {"type": "string", "enum": ["matin", "midi", "apres_midi", "soir", "nuit", "inconnu"]},
                        "gravite": {"type": "integer", "enum": [1, 2, 3],
                                    "description": "1 menace/dégâts matériels, 2 violence ou blessés légers, 3 blessé grave, arme, ou mort."},
                        "bilan": {"type": "boolean",
                                  "description": "Vrai si c'est un récapitulatif chiffré ou un fait ancien rappelé (procès, anniversaire) plutôt qu'un fait récent."},
                    },
                    "required": ["commune", "type", "sur_route", "abords_ecole", "creneau", "gravite", "bilan"],
                },
            },
        },
        "required": ["pertinent", "evenements"],
    },
}

CONSIGNE = """Tu aides un projet artistique qui cartographie la façon dont la presse
relate les agressions à Mayotte. Lis l'article et remplis l'outil.
Règles :
- Ne relève que des faits précis (qui s'est passé où et quand), pas les débats,
  les annonces politiques ni les statistiques générales.
- Un article peut relater plusieurs faits distincts : un élément par fait.
- N'écris jamais de nom de personne, d'âge, d'origine ni de nationalité.
- Si le lieu n'est pas à Mayotte, pertinent = false.
- Une saisie de drogue ou une ivresse sans violence contre une personne
  n'est pas un fait à relever. Une violence liée à la drogue ou à l'alcool
  en est un : la relever, avec lien_drogue_alcool = vrai.
- Un viol ou une agression sexuelle : type violence_sexuelle, sans aucun
  détail sur la victime.
- Date de publication de l'article : {date}. Déduis la date du fait
  (« hier soir », « mardi »…) à partir d'elle."""


def extraire(article: dict, modele: str) -> dict:
    import anthropic  # importé ici pour que le mode démo marche sans clé

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    rep = client.messages.create(
        model=modele,
        max_tokens=1200,
        system=CONSIGNE.format(date=article["date_publication"]),
        tools=[SCHEMA],
        tool_choice={"type": "tool", "name": "enregistrer_faits"},
        messages=[{"role": "user", "content":
                   f"Source : {article['source']}\nTitre : {article['titre']}\n\n{article['resume']}"}],
    )
    for bloc in rep.content:
        if bloc.type == "tool_use":
            return bloc.input
    return {"pertinent": False, "evenements": []}
