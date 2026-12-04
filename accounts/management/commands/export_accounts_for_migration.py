# accounts/management/commands/export_accounts_for_migration.py
from django.core.management.base import BaseCommand
from django.apps import apps
import json
import gzip
from datetime import datetime

class Command(BaseCommand):
    help = 'Exporte tous les modèles de l\'application accounts pour migration'

    def add_arguments(self, parser):
        parser.add_argument(
            'app_label',
            help='Nom de l\'application à exporter'
        )
        parser.add_argument(
            '--chunk-size',
            type=int,
            default=500,
            help='Nombre d\'objets par chunk'
        )
        parser.add_argument(
            '--compress',
            action='store_true',
            help='Compresser la sortie en gzip'
        )
        parser.add_argument(
            '--exclude-models',
            nargs='+',
            default=[],  # ← IMPORTANT: ajouter default=[]
            help='Modèles à exclure (ex: --exclude-models Log Session)'
        )

    def handle(self, *args, **kwargs):
        app_label = kwargs['app_label']
        chunk_size = kwargs['chunk_size']
        compress = kwargs['compress']
        exclude_models = kwargs.get('exclude_models', [])  # ← Utiliser .get() avec default=[]

        self.stdout.write(f"🔍 Export de l'application : {app_label}")

        # Récupérer tous les modèles de l'application
        try:
            app_config = apps.get_app_config(app_label)
        except LookupError:
            self.stdout.write(f"❌ Application '{app_label}' non trouvée")
            return

        models = app_config.get_models()

        # Filtrer les modèles exclus
        models_to_export = []
        for model in models:
            model_name = model.__name__
            # Vérifier si exclude_models n'est pas None et si le modèle n'est pas exclu
            if exclude_models and model_name in exclude_models:
                self.stdout.write(f"  - Modèle exclu : {model_name}")
            else:
                models_to_export.append(model)

        # Ordonner les modèles par dépendances
        ordered_models = self._order_models_by_dependencies(models_to_export)

        # Exporter chaque modèle
        export_data = {
            'version': '1.0',
            'export_date': datetime.now().isoformat(),
            'app_label': app_label,
            'models': {}
        }

        total_objects = 0
        for model in ordered_models:
            model_name = model.__name__
            self.stdout.write(f"\n📦 Export du modèle : {model_name}")

            model_data = self._export_model(model, chunk_size)
            export_data['models'][model_name] = model_data
            total_objects += len(model_data)

            self.stdout.write(f"  ✅ {len(model_data)} objets exportés")

        # Sauvegarder le fichier
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = f"{app_label}_export_{timestamp}"

        if compress:
            output_file += '.json.gz'
            with gzip.open(output_file, 'wt', encoding='utf-8') as f:
                json.dump(export_data, f, indent=2, default=str)
        else:
            output_file += '.json'
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(export_data, f, indent=2, default=str)

        self.stdout.write(f"\n✅ Export terminé : {output_file}")
        self.stdout.write(f"   Total : {total_objects} objets exportés")

    def _order_models_by_dependencies(self, models):
        """Ordonne les modèles pour que les parents soient exportés avant les enfants"""
        from django.db.models import ForeignKey

        # Créer un graphe de dépendances
        graph = {}
        for model in models:
            graph[model] = []
            for field in model._meta.fields:
                if isinstance(field, ForeignKey):
                    related_model = field.related_model
                    if related_model in models:
                        graph[model].append(related_model)

        # Tri topologique (DFS)
        visited = set()
        ordered = []

        def dfs(model):
            if model in visited:
                return
            visited.add(model)
            for dependency in graph.get(model, []):
                if dependency in models:
                    dfs(dependency)
            ordered.append(model)

        for model in models:
            if model not in visited:
                dfs(model)

        return ordered

    def _export_model(self, model, chunk_size):
        """Exporte un modèle avec toutes ses données"""
        data = []
        queryset = model.objects.all()
        total = queryset.count()

        if total == 0:
            return data

        for start in range(0, total, chunk_size):
            chunk = list(queryset[start:start + chunk_size])
            for obj in chunk:
                obj_data = self._serialize_object(obj)
                data.append(obj_data)

            # Afficher la progression
            progress = min(start + chunk_size, total)
            self.stdout.write(f"  - {progress}/{total} objets traités", ending='\r')

        self.stdout.write(f"  - {total}/{total} objets traités")
        return data

    def _serialize_object(self, obj):
        """Sérialise un objet avec gestion des relations"""
        data = {
            'pk': obj.pk,
            'fields': {}
        }

        for field in obj._meta.fields:
            value = getattr(obj, field.name)
            if value is None:
                data['fields'][field.name] = None
            elif hasattr(value, 'pk'):  # ForeignKey
                data['fields'][field.name] = value.pk
            elif isinstance(value, datetime):
                data['fields'][field.name] = value.isoformat()
            elif hasattr(value, 'strftime'):  # Date
                data['fields'][field.name] = value.strftime('%Y-%m-%d')
            elif isinstance(value, (int, float, str, bool)):
                data['fields'][field.name] = value
            else:
                # Pour les autres types, on tente une conversion en string
                data['fields'][field.name] = str(value)

        return data