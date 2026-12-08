# Epicer'INT

Application Django pour centraliser la gestion des produits, des membres et des distributions alimentaires d'Épicer'INT.

## Lancer le projet

Prérequis : Git, Docker Compose et Bash (Git Bash ou WSL sous Windows).

```bash
git clone https://github.com/RabahSend/Epicer-int.git
cd Epicer-int
sh ./run.sh
```

L'application démarre avec `run.sh`. Ce script lance `docker compose up --build`.

L'application est accessible sur [http://localhost:8080](http://localhost:8080).

L'administration est sur [http://localhost:8080/admin/](http://localhost:8080/admin/).
Les e-mails envoyés par l'application sont lisibles sur [http://localhost:8025](http://localhost:8025).

Au premier démarrage, le conteneur génère les clés VAPID des notifications push et les conserve dans le volume Docker `vapid_data`. Elles ne sont pas dans le dépôt, et elles ne sont pas régénérées ensuite, pour que les abonnements déjà enregistrés restent valides.

## Comptes par défaut

Au démarrage, Docker crée le compte administrateur. Les données de démonstration (catégories, produits en stock, un cotisant déjà membre et une distribution active) ne sont chargées que si `SEED_DEMO=1`. C'est la valeur par défaut dans `docker-compose.yml` : si la variable est absente ou vide, elle reste à `1`. Pour un déploiement en production, la fixer explicitement à `0`.

- **Admin :** `admin@epicerint.local` / `projetinfo1A`
- **Cotisant :** `membre@epicerint.local` / `projetinfo1A`

Pour arrêter les services :

```bash
docker compose down
```

## Tests

Les tests tournent dans Docker. Les paquets restent dans les conteneurs.

```bash
docker compose run --rm --entrypoint python web manage.py test --exclude-tag=e2e
```

Les tests end to end ouvrent Chromium dans un conteneur à part. Le premier lancement construit l'image.

```bash
docker compose --profile e2e run --rm --build e2e
```

## Règles d'accès

- Les visiteurs peuvent consulter les produits actifs et leur disponibilité.
- L'inscription envoie un e-mail de confirmation. Tant que le lien n'est pas ouvert, la connexion est refusée. Créer un compte ne valide pas la cotisation et n'ouvre pas le panier.
- Après cotisation auprès de l'association, un administrateur active le champ "cotisation active" du compte dans l'administration Django. Seuls les membres actifs peuvent ajouter des produits au panier, dans la limite du stock.
- Un membre actif commande depuis son panier, puis paie. Sans clés SumUp, le paiement se fait sur une page du site. Avec les clés, SumUp prend le relais.
- Dans l'administration, une commande payée peut être marquée prête, puis récupérée.

## Roadmap

- [x] Gestion des comptes des cotisants et authentification
- [x] Gestion des produits et des stocks
- [x] Consultation du catalogue et préparation du panier
- [x] Passage et validation des commandes
- [x] Paiement en ligne
- [x] Organisation du retrait des commandes lors des distributions
- [x] Notifications aux utilisateurs par e-mail
- [x] Notifications dans le navigateur et notifications push
- [ ] Tableau de bord administrateur (optionnel)

## Modèle de données

Le modèle de données a évolué au cours du projet. Une première version du MCD a servi de point de départ à un travail itératif sur les entités, les cardinalités et les contraintes métier. Cette réflexion a abouti au modèle actuel, désormais aligné avec l’implémentation Django.

[Consulter la première version du MCD - obsolète](docs/cahiers-de-labo/MCD_EpicerINT_outdated.png)

### Modèle actuel

![Graphe actuel des modèles](docs/models.png)

Pour régénérer le graphe :

```bash
docker compose exec web python manage.py graph_models users catalog orders notifications core --disable-abstract-fields --exclude-models AbstractUser,AbstractBaseUser,PermissionsMixin,Group,Permission -o /tmp/models.png
docker compose cp web:/tmp/models.png docs/models.png
