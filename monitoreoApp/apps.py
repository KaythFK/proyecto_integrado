from django.apps import AppConfig


class MonitoreoappConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'monitoreoApp'

    def ready(self):
        from . import signals  # noqa: F401  (recalcula los indicadores al cambiar evidencias, actividades o compromisos)
