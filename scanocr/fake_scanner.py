"""Deterministic page fixture kept outside the production scan path."""

from __future__ import annotations

from .model import Page


_FIXTURE_TEXTS = (
    """Compte rendu de la réunion du lundi.

La séance commence à neuf heures dans la grande salle du rez-de-chaussée. Les personnes
présentes relisent l'ordre du jour, corrigent deux noms propres et ajoutent une question
sur l'accessibilité des documents administratifs. Cette première page contient plusieurs
phrases et plusieurs lignes afin que la lecture continue ne s'arrête pas immédiatement.

La discussion porte ensuite sur les délais, la répartition des tâches et les essais à
réaliser avec un lecteur d'écran. Chaque décision est reformulée clairement. Une dernière
lecture permet de vérifier la ponctuation, les accents et les retours à la ligne avant la
clôture de la séance.""",
    """Lettre reçue le douze avril.

Madame, Monsieur, je vous écris afin de confirmer la réception de votre dossier. Toutes
les pièces annoncées sont présentes, mais le second paragraphe de l'attestation reste
difficile à lire. Le texte simulé contient volontairement des dates, des nombres et des
phrases assez longues pour exercer la navigation par mot, par ligne et par caractère.

Merci de relire cette transcription et de corriger les éventuelles erreurs. Vous pouvez
modifier librement le contenu dans la zone de texte, changer de page, puis revenir ici
pour vérifier que les corrections ont bien été conservées dans le document.""",
    """Extrait d'un carnet de voyage.

Au lever du jour, le train quitte lentement la gare et traverse une succession de champs
encore couverts de brume. Les annonces deviennent lointaines, tandis que les voyageurs
rangent leurs billets et cherchent leurs places. Cette page offre un texte continu adapté
à un essai réel de la commande Dire tout d'Orca.

Après plusieurs kilomètres, le paysage change. Des maisons apparaissent près de la voie,
puis une rivière accompagne le train jusqu'à la ville suivante. Le narrateur note les
détails observés et laisse quelques lignes blanches entre les paragraphes.""",
    """Notice de préparation culinaire.

Commencez par rassembler les ingrédients sur une table dégagée. Mélangez doucement la
farine, l'eau et une pincée de sel, puis laissez reposer la pâte pendant vingt minutes.
Pendant ce temps, préparez les légumes et vérifiez la température du four.

La seconde partie de la recette décrit plusieurs étapes successives. Elle permet de tester
l'interruption de la lecture, le déplacement du caret et la reprise de l'édition au milieu
d'un paragraphe. Aucun contenu de cette page ne provient d'un véritable moteur OCR.""",
    """Article de démonstration sur les bibliothèques.

Une bibliothèque de quartier est à la fois un lieu de lecture, de rencontre et de travail.
Les rayonnages sont organisés par thème, mais les documents numériques demandent une autre
forme de classement. Les usagers doivent pouvoir retrouver un ouvrage sans dépendre de sa
présentation visuelle.

L'équipe prépare donc une série d'ateliers consacrés aux formats accessibles. Les essais
porteront sur la navigation au clavier, les titres, les descriptions et la restitution des
textes longs. Ce dernier échantillon complète la rotation des cinq fixtures disponibles.""",
)


class FakeScanner:
    """Returns varied pages without pretending to implement a scanner protocol."""

    def __init__(self) -> None:
        self._scan_count = 0

    def scan(self) -> Page:
        self._scan_count += 1
        fixture_index = (self._scan_count - 1) % len(_FIXTURE_TEXTS)
        return Page(
            id=f"fake-page-{self._scan_count}",
            image_fixture=f"fixture-{fixture_index + 1}",
            text=_FIXTURE_TEXTS[fixture_index],
        )
