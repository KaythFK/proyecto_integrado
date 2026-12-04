from django.core.management.base import BaseCommand

from monitoreoApp.models import Indicador
from monitoreoApp.services import sincronizar_indicador


class Command(BaseCommand):
    help = ('Recalcula avance, cumplimiento y semáforo de los indicadores activos de períodos abiertos '
            'desde las evidencias aprobadas y los compromisos realizados. No modifica períodos cerrados.')

    def add_arguments(self, parser):
        parser.add_argument('--simular', action='store_true', help='Muestra los cambios sin guardarlos.')

    def handle(self, *args, simular=False, **options):
        indicadores = (Indicador.objects.filter(estado=True)
                       .select_related('meta_id_meta__id_periodo', 'id_funcionario')
                       .order_by('meta_id_meta__id_periodo', 'id_funcionario'))
        revisados = cambiados = 0
        for indicador in indicadores:
            periodo = indicador.meta_id_meta.id_periodo if indicador.meta_id_meta_id else None
            if periodo is None or not periodo.esta_abierto:
                continue
            revisados += 1
            antes = (indicador.avance, indicador.cumplimiento, indicador.semaforo)
            sincronizar_indicador(indicador, guardar=not simular)
            despues = (indicador.avance, indicador.cumplimiento, indicador.semaforo)
            if antes != despues:
                cambiados += 1
                funcionario = indicador.id_funcionario
                self.stdout.write(f'{periodo.nombre} | {funcionario.nombres} {funcionario.apellido_paterno} | meta #{indicador.meta_id_meta_id}: '
                                  f'avance {antes[0]} -> {despues[0]}, cumplimiento {antes[1]} -> {despues[1]}, {antes[2]} -> {despues[2]}')
        accion = 'cambiarían' if simular else 'actualizados'
        self.stdout.write(self.style.SUCCESS(f'{revisados} indicadores revisados, {cambiados} {accion}.'))
