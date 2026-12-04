from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import Client
from django.urls import reverse

from actividadApp.models import Actividad, Evidencia
from administracionApp.models import Cargo, Delegacion, Periodo, Profesional
from monitoreoApp.models import Indicador, Meta
from protocolo.base import CasoProtocolo
from protocolo.datos import crear


class CasoCP31(CasoProtocolo):
    codigo = 'CP-31'
    nombre = 'Aprobar una evidencia suma al avance del funcionario dueño de la actividad'

    def test_protocolo(self):
        hoy = date.today()
        cargo, delegacion = crear(Cargo), crear(Delegacion)

        def persona(nombre, rol, rut):
            usuario = User.objects.create_user(nombre, password='x')
            usuario.groups.add(Group.objects.get_or_create(name=rol)[0])
            return Profesional.objects.create(rut=rut, nombres=nombre, apellido_paterno='P', correo=f'{nombre}@p.cl',
                                              id_cargo=cargo, id_delegacion=delegacion, usuario=usuario)

        delegado = persona('delegado', 'Delegado', '1-9')
        ana = persona('ana', 'Profesional', '2-7')
        beto = persona('beto', 'Profesional', '3-5')

        periodo = Periodo.objects.create(nombre='Vigente', fecha_inicio=hoy - timedelta(days=10), fecha_termino=hoy + timedelta(days=10),
                                         dias_computables=10, umbral_regular=60, umbral_exelencia=90, version_parametros=1)
        meta = crear(Meta, id_periodo=periodo, valor_objetivo=4)
        # Ana tiene el primer indicador de la meta; la actividad que se aprueba es de Beto.
        indicador_ana = Indicador.objects.create(avance=0, cumplimiento=0, ponderacion=0, ajuste=0, meta_id_meta=meta, id_funcionario=ana)
        indicador_beto = Indicador.objects.create(avance=0, cumplimiento=0, ponderacion=0, ajuste=0, meta_id_meta=meta, id_funcionario=beto)

        def ingreso(profesional, archivos=2):
            actividad = crear(Actividad, id_profesional=profesional, id_meta=meta)
            lote = f'lote-{actividad.pk}'
            evidencias = [Evidencia.objects.create(archivo_foto='evidencias/prueba.png', metadatos={'lote_id': lote}, id_actividad=actividad)
                          for _ in range(archivos)]
            return actividad, evidencias

        cliente = Client()
        cliente.force_login(delegado.usuario)
        url = reverse('actividadApp:crear_validacion')

        def aprobar(evidencia, decision='APROBADO'):
            return cliente.post(f'{url}?evidencia={evidencia.pk}', {'decision': decision, 'version': 1, 'id_evidencia': evidencia.pk,
                                                                'id_validador': delegado.pk})

        actividad_aprobada, evidencias = ingreso(beto)
        r = aprobar(evidencias[0])
        actividad_aprobada.refresh_from_db()
        self.verificar('Al aprobar, la actividad pasa a Finalizada con la fecha de hoy',
                       actividad_aprobada.estado_progreso == 'FINALIZADA' and actividad_aprobada.fecha_finalizacion == hoy)
        indicador_ana.refresh_from_db()
        indicador_beto.refresh_from_db()
        self.verificar('La validación se registra', r.status_code == 302)
        self.verificar('Se aprueban todos los archivos del ingreso',
                       all(e.estado_revision == 'APROBADO' for e in Evidencia.objects.filter(pk__in=[e.pk for e in evidencias])))
        self.verificar('El avance suma al dueño de la actividad', indicador_beto.avance == Decimal('1.00'))
        self.verificar('Un ingreso con dos archivos suma una sola actividad', indicador_beto.avance == Decimal('1.00'))
        self.verificar('El cumplimiento se recalcula (1 de 4 = 25 %)', indicador_beto.cumplimiento == Decimal('25.00'))
        self.verificar('No suma al otro funcionario de la misma meta', indicador_ana.avance == Decimal('0.00'))

        actividad_rechazada, evidencias = ingreso(beto, archivos=1)
        aprobar(evidencias[0], decision='RECHAZADO')
        indicador_beto.refresh_from_db()
        actividad_rechazada.refresh_from_db()
        self.verificar('Una evidencia rechazada no suma', indicador_beto.avance == Decimal('1.00'))
        self.verificar('Una evidencia rechazada no finaliza la actividad', actividad_rechazada.estado_progreso != 'FINALIZADA')

        from actividadApp.models import Validacion
        validacion = Validacion.objects.filter(id_evidencia=evidencias[0]).first()
        cliente.post(reverse('actividadApp:editar_validacion', args=[validacion.pk]),
                     {'decision': 'APROBADO', 'version': 2, 'id_evidencia': evidencias[0].pk, 'id_validador': delegado.pk})
        actividad_rechazada.refresh_from_db()
        self.verificar('Editar la validación a aprobada también finaliza la actividad', actividad_rechazada.estado_progreso == 'FINALIZADA')
        Evidencia.objects.filter(pk=evidencias[0].pk).update(estado_revision='RECHAZADO')
        actividad_rechazada.save()  # recalcula el avance como antes de la edición
        indicador_beto.refresh_from_db()

        indicador_ana.delete()
        _, evidencias = ingreso(ana, archivos=1)
        aprobar(evidencias[0])
        nuevo = Indicador.objects.filter(meta_id_meta=meta, id_funcionario=ana).first()
        self.verificar('Si el funcionario no tenía indicador se crea con su avance', nuevo is not None and nuevo.avance == Decimal('1.00'))

        panel = Client()
        panel.force_login(beto.usuario)
        r = panel.get(reverse('actividadApp:dashboard_profesional'))
        self.verificar('El panel del profesional muestra el avance aprobado', r.context['mi_avance']['cumplimiento'] == 25.0)

        r = cliente.get(reverse('monitoreoApp:dashboard_delegado'))
        fila_beto = next((f for f in r.context['filas'] if f['funcionario'] == beto), None)
        self.verificar('El panel del delegado muestra el avance aprobado', fila_beto is not None and fila_beto['cumplimiento'] == 25.0)

        coordinador = User.objects.create_user('coordinador', password='x')
        coordinador.groups.add(Group.objects.get_or_create(name='Coordinador')[0])
        panel_coordinador = Client()
        panel_coordinador.force_login(coordinador)
        r = panel_coordinador.get(reverse('tuboApp:dashboard_coordinador'))
        fila = next((f for f in r.context['filas'] if f['nombre'] == delegacion.nombre), None)
        # Ana 25 % y Beto 25 % → la delegación queda en 25 %.
        self.verificar('El panel del coordinador muestra el avance de la delegación', fila is not None and fila['cumplimiento'] == 25.0)
        self.verificar('Las tarjetas del coordinador cuentan solo las actividades activas del período',
                       r.context['total'] == Actividad.objects.filter(estado=True, id_meta__id_periodo=periodo).count())

        actividad_beto = Evidencia.objects.filter(id_actividad__id_profesional=beto, estado_revision='APROBADO').first().id_actividad
        actividad_beto.estado = False
        actividad_beto.save()
        indicador_beto.refresh_from_db()
        self.verificar('Al desactivar la actividad aprobada se descuenta del avance', indicador_beto.avance == Decimal('0.00'))
        actividad_beto.estado = True
        actividad_beto.save()
        indicador_beto.refresh_from_db()
        self.verificar('Al reactivarla vuelve a sumar', indicador_beto.avance == Decimal('1.00'))

        evidencias_beto = list(Evidencia.objects.filter(id_actividad=actividad_beto))
        evidencias_beto[0].estado = False
        evidencias_beto[0].save()
        indicador_beto.refresh_from_db()
        self.verificar('Desactivar un archivo cuando quedan otros aprobados no descuenta', indicador_beto.avance == Decimal('1.00'))

        validacion = Validacion.objects.filter(id_evidencia=evidencias_beto[1]).first()
        cliente.post(reverse('actividadApp:editar_validacion', args=[validacion.pk]),
                     {'decision': 'RECHAZADO', 'version': 2, 'id_evidencia': evidencias_beto[1].pk, 'id_validador': delegado.pk})
        indicador_beto.refresh_from_db()
        self.verificar('Editar la validación a rechazada descuenta el avance', indicador_beto.avance == Decimal('0.00'))

        from django.core.management import call_command
        Indicador.objects.filter(pk=indicador_beto.pk).update(avance=3, cumplimiento=75)
        from io import StringIO
        call_command('recalcular_indicadores', stdout=StringIO())
        indicador_beto.refresh_from_db()
        self.verificar('El comando recalcular_indicadores corrige avances mal guardados', indicador_beto.avance == Decimal('0.00'))

        cerrado = Periodo.objects.create(nombre='Cerrado', fecha_inicio=hoy - timedelta(days=60), fecha_termino=hoy - timedelta(days=30),
                                         dias_computables=10, umbral_regular=60, umbral_exelencia=90, version_parametros=1)
        meta_cerrada = crear(Meta, id_periodo=cerrado, valor_objetivo=4)
        indicador_cerrado = Indicador.objects.create(avance=0, cumplimiento=0, ponderacion=0, ajuste=0, meta_id_meta=meta_cerrada, id_funcionario=beto)
        actividad = crear(Actividad, id_profesional=beto, id_meta=meta_cerrada)
        evidencia = Evidencia.objects.create(archivo_foto='evidencias/prueba.png', id_actividad=actividad)
        aprobar(evidencia)
        indicador_cerrado.refresh_from_db()
        self.verificar('En un período cerrado no modifica el indicador', indicador_cerrado.avance == Decimal('0.00'))
        self.finalizar()
