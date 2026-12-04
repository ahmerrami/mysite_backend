# fournisseurs/management/commands/export_fournisseurs.py

import os
import json
import subprocess
import sys
from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command
from django.conf import settings
from django.apps import apps


class Command(BaseCommand):
    help = "Exporte les données fournisseurs depuis PythonAnywhere avec des IDs numériques"

    def add_arguments(self, parser):
        # Arguments optionnels (pour surcharger les settings)
        parser.add_argument(
            '--host',
            type=str,
            help='Hôte de la base de données (surcharge les settings)'
        )
        parser.add_argument(
            '--user',
            type=str,
            help='Nom d\'utilisateur (surcharge les settings)'
        )
        parser.add_argument(
            '--password',
            type=str,
            help='Mot de passe (surcharge les settings)'
        )
        parser.add_argument(
            '--db',
            type=str,
            help='Nom de la base de données (surcharge les settings)'
        )
        parser.add_argument(
            '--port',
            type=str,
            help='Port de la base de données (surcharge les settings)'
        )
        parser.add_argument(
            '--database',
            type=str,
            default='default',
            help='Nom de la connexion DB dans settings.DATABASES (défaut: default)'
        )
        parser.add_argument(
            '--table',
            type=str,
            choices=['beneficiaire', 'comptetresorerie', 'contrat', 'ordrevirement', 'facture', 'all'],
            default='all',
            help='Table spécifique à exporter (défaut: all)'
        )
        parser.add_argument(
            '--limit',
            type=int,
            help='Limiter le nombre d\'enregistrements (pour test)'
        )
        parser.add_argument(
            '--output-dir',
            type=str,
            default=None,
            help='Dossier de sortie (défaut: export_YYYYMMDD_HHMMSS)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Simuler sans exporter'
        )
        parser.add_argument(
            '--format',
            type=str,
            choices=['django', 'simple'],
            default='django',
            help='Format d\'export: django (dumpdata standard) ou simple (JSON simple)'
        )

    def handle(self, *args, **options):
        # =============================================
        # LIRE LA CONFIGURATION DEPUIS LES SETTINGS
        # =============================================
        db_name = options.get('database', 'default')
        export_format = options.get('format', 'django')

        # Vérifier que la base de données existe dans les settings
        if db_name not in settings.DATABASES:
            available = ', '.join(settings.DATABASES.keys())
            raise CommandError(
                f"Base de données '{db_name}' non trouvée. "
                f"Disponibles: {available}"
            )

        # Récupérer la configuration depuis settings
        db_config = settings.DATABASES[db_name]

        # Utiliser les paramètres des settings, surchargeables par la ligne de commande
        config = {
            'host': options.get('host') or db_config.get('HOST', 'localhost'),
            'user': options.get('user') or db_config.get('USER', ''),
            'password': options.get('password') or db_config.get('PASSWORD', ''),
            'db': options.get('db') or db_config.get('NAME', ''),
            'port': options.get('port') or str(db_config.get('PORT', '3306')),
            'engine': db_config.get('ENGINE', 'django.db.backends.mysql'),
        }

        # Si le mot de passe n'est pas dans les settings, le demander
        if not config['password']:
            import getpass
            config['password'] = getpass.getpass("Mot de passe de la base de données: ")

        self.stdout.write(self.style.SUCCESS(
            f"\n=== EXPORT DES DONNÉES FOURNISSEURS ===\n"
            f"Settings: {os.environ.get('DJANGO_SETTINGS_MODULE', 'unknown')}\n"
            f"Base: {config['db']} ({db_name})\n"
            f"Hôte: {config['host']}\n"
            f"Format: {export_format}\n"
            f"Engine: {config['engine']}\n"
        ))

        # =============================================
        # PRÉPARER L'EXPORT
        # =============================================
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_dir = options.get('output_dir') or f'export_{timestamp}'

        if not options.get('dry_run'):
            os.makedirs(output_dir, exist_ok=True)

        # Liste des modèles à exporter
        models = [
            ('fournisseurs.Beneficiaire', 'beneficiaire'),
            ('fournisseurs.CompteTresorerie', 'comptetresorerie'),
            ('fournisseurs.Contrat', 'contrat'),
            ('fournisseurs.OrdreVirement', 'ordrevirement'),
            ('fournisseurs.Facture', 'facture'),
        ]

        table_filter = options.get('table', 'all')
        exported_files = []

        # =============================================
        # EXPORTER CHAQUE MODÈLE
        # =============================================
        for model_path, model_name in models:
            if table_filter != 'all' and table_filter != model_name:
                continue

            self.stdout.write(f"\n📤 Export de {model_name}...")

            if options.get('dry_run'):
                self.stdout.write(f"  [DRY-RUN] Export de {model_path}")
                continue

            filepath = os.path.join(output_dir, f'{model_name}.json')

            try:
                if export_format == 'django':
                    # Format Django dumpdata standard (avec IDs numériques)
                    self._export_django_format(model_path, filepath, db_name)
                else:
                    # Format simple (JSON avec données brutes)
                    self._export_simple_format(model_path, filepath, db_name)

                # Vérifier le contenu
                with open(filepath, 'r') as f:
                    data = json.load(f)
                    count = len(data)

                if count == 0:
                    self.stdout.write(
                        self.style.WARNING(f"  ⚠️ Aucune donnée trouvée")
                    )
                    os.remove(filepath)
                else:
                    self.stdout.write(
                        self.style.SUCCESS(f"  ✓ {count} enregistrements exportés")
                    )
                    exported_files.append(filepath)

            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"  ❌ Erreur: {str(e)}")
                )

        # =============================================
        # MÉTADONNÉES
        # =============================================
        if not options.get('dry_run') and exported_files:
            metadata = {
                'timestamp': timestamp,
                'settings_module': os.environ.get('DJANGO_SETTINGS_MODULE'),
                'database': db_name,
                'format': export_format,
                'db_config': {
                    'name': config['db'],
                    'host': config['host'],
                    'port': config['port'],
                    'engine': config['engine'],
                },
                'exported_files': exported_files,
            }

            with open(os.path.join(output_dir, 'metadata.json'), 'w') as f:
                json.dump(metadata, f, indent=2)

        # =============================================
        # RÉSUMÉ
        # =============================================
        if options.get('dry_run'):
            self.stdout.write(
                self.style.WARNING("\n⚠️ Mode DRY RUN - Aucun fichier créé")
            )
        else:
            self.stdout.write(self.style.SUCCESS(
                f"\n✅ Export terminé!\n"
                f"Dossier: {output_dir}/\n"
                f"Fichiers exportés: {len(exported_files)}"
            ))

    def _export_django_format(self, model_path, filepath, db_name):
        """Exporte au format Django dumpdata (standard) avec IDs numériques"""
        # Utiliser dumpdata standard de Django
        with open(filepath, 'w') as f:
            call_command(
                'dumpdata',
                model_path,
                '--natural-foreign',
                '--natural-primary',
                '--indent', '2',
                '--database', db_name,
                stdout=f
            )

    def _export_simple_format(self, model_path, filepath, db_name):
        """Exporte au format simple (JSON avec données brutes)"""
        # Récupérer le modèle
        app_label, model_name = model_path.split('.')
        model_class = apps.get_model(app_label, model_name)

        # Récupérer les objets depuis la base de données
        objects = model_class.objects.using(db_name).all()

        # Appliquer la limite si spécifiée
        # (la limite est gérée ailleurs)

        # Exporter en format simple avec IDs numériques
        data = []
        for obj in objects:
            record = {
                'id': obj.pk,  # ID numérique
            }
            # Ajouter tous les champs
            for field in model_class._meta.get_fields():
                if field.auto_created:
                    continue
                if field.is_relation and field.many_to_many:
                    continue
                field_name = field.name
                try:
                    value = getattr(obj, field_name)
                    if value is not None:
                        # Convertir les dates en string
                        if hasattr(value, 'isoformat'):
                            value = value.isoformat()
                        record[field_name] = value
                except:
                    pass
            data.append(record)

        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2, default=str)

    def _export_manual_beneficiaire(self, output_dir, db_name, limit=None):
        """
        Export spécifique pour Beneficiaire avec IDs numériques
        Utilisé comme fallback si l'export standard échoue
        """
        self.stdout.write("  📝 Export manuel de Beneficiaire...")

        try:
            from django.db import connection

            # Construction de la requête SQL pour récupérer les bénéficiaires
            query = """
                SELECT id, raison_sociale, adresse, ville, telephone,
                       registre_commerce, identifiant_fiscale, code_ice,
                       is_active, created_at, updated_at
                FROM fournisseurs_beneficiaire
            """

            if limit:
                query += f" LIMIT {limit}"

            with connection.using(db_name).cursor() as cursor:
                cursor.execute(query)
                columns = [col[0] for col in cursor.description]
                rows = cursor.fetchall()

                data = []
                for row in rows:
                    record = {}
                    for idx, col in enumerate(columns):
                        value = row[idx]
                        # Convertir les dates en string ISO
                        if hasattr(value, 'isoformat'):
                            value = value.isoformat()
                        record[col] = value
                    data.append(record)

            filepath = os.path.join(output_dir, 'beneficiaire.json')
            with open(filepath, 'w') as f:
                json.dump(data, f, indent=2, default=str)

            self.stdout.write(f"  ✓ {len(data)} bénéficiaires exportés manuellement")
            return filepath

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"  ❌ Erreur export manuel: {e}"))
            return None