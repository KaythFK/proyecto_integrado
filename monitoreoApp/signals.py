"""
Mantiene al día los indicadores que leen todos los paneles (profesional, delegado, coordinador, tablero e informes).

Cada vez que cambia algo que forma el avance (una evidencia, una actividad o un compromiso del Tubo) se recalcula el
indicador del funcionario dueño de la actividad en la meta de la actividad. Nunca se tocan períodos cerrados.
"""
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from actividadApp.models import Actividad, Evidencia
from tuboApp.models import Compromiso

from .services import recalcular_avance


@receiver(pre_save, sender=Actividad)
def recordar_meta_y_funcionario(sender, instance, **kwargs):
    """Guarda la meta y el funcionario anteriores para recalcular también el indicador que deja de recibir la actividad."""
    anterior = sender.objects.filter(pk=instance.pk).values('id_meta_id', 'id_profesional_id').first() if instance.pk else None
    instance._avance_anterior = (anterior['id_meta_id'], anterior['id_profesional_id']) if anterior else None


@receiver(post_save, sender=Actividad)
def actividad_guardada(sender, instance, raw=False, **kwargs):
    if raw:
        return
    pares = {(instance.id_meta_id, instance.id_profesional_id)}
    anterior = getattr(instance, '_avance_anterior', None)
    if anterior:
        pares.add(anterior)
    for meta_id, profesional_id in pares:
        recalcular_avance(meta_id, profesional_id)


@receiver(post_save, sender=Evidencia)
def evidencia_guardada(sender, instance, raw=False, **kwargs):
    if raw or not instance.id_actividad_id:
        return
    actividad = instance.id_actividad
    recalcular_avance(actividad.id_meta_id, actividad.id_profesional_id)


@receiver(post_save, sender=Compromiso)
def compromiso_guardado(sender, instance, raw=False, **kwargs):
    if raw or not instance.id_actividad_id:
        return
    actividad = instance.id_actividad
    recalcular_avance(actividad.id_meta_id, actividad.id_profesional_id)
