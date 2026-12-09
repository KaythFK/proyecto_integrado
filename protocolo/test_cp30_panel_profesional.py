from datetime import date, timedelta

from django.contrib.auth.models import Group, User
from django.test import Client
from django.urls import reverse

from actividadApp.models import Actividad
from administracionApp.models import Cargo, Delegacion, Periodo, Profesional
from monitoreoApp.models import Indicador, Meta
from protocolo.base import CasoProtocolo
from protocolo.datos import crear
from tuboApp.models import Compromiso


class CasoCP30(CasoProtocolo):
    codigo = 'CP-30'
    nombre = 'Panel del profesional: selector de período y estado sin metas'

    def test_protocolo(self):
        hoy = date.today()
        usuario = User.objects.create_user('profesional', password='x')
        usuario.groups.add(Group.objects.get_or_create(name='Profesional')[0])
        profesional = Profesional.objects.create(rut='1-9', nombres='Ana', apellido_paterno='Pérez', correo='ana@p.cl',
                                                 id_cargo=crear(Cargo), id_delegacion=crear(Delegacion), usuario=usuario)
        cliente = Client()
        cliente.force_login(usuario)

        def periodo(nombre, inicio, termino):
            return Periodo.objects.create(nombre=nombre, fecha_inicio=inicio, fecha_termino=termino, dias_computables=10,
                                          umbral_regular=60, umbral_exelencia=90, version_parametros=1)

        vigente = periodo('Vigente', hoy - timedelta(days=10), hoy + timedelta(days=10))
        pasado = periodo('Pasado', hoy - timedelta(days=60), hoy - timedelta(days=30))

        meta = crear(Meta, id_periodo=pasado, valor_objetivo=4)
        Indicador.objects.create(avance=0, cumplimiento=0, ponderacion=0, ajuste=0, meta_id_meta=meta, id_funcionario=profesional)
        actividad = crear(Actividad, id_profesional=profesional, id_meta=meta)
        crear(Compromiso, id_actividad=actividad, id_funcionario=profesional)

        url = reverse('actividadApp:dashboard_profesional')

        r = cliente.get(url)
        html = r.content.decode()
        self.verificar('El panel carga', r.status_code == 200)
        self.verificar('Muestra el selector de período con todos los períodos',
                       f'href="?periodo={vigente.pk}"' in html and f'href="?periodo={pasado.pk}"' in html and 'Vigente' in html and 'Pasado' in html)
        self.verificar('Sin parámetro se elige el período vigente', r.context['periodo_actual'] == vigente)
        self.verificar('Sin metas en el período: estado SIN METAS, no ROJO',
                       r.context['sin_metas'] and r.context['semaforo'] is None and 'SIN METAS' in html)
        self.verificar('Sin metas: no muestra la alerta de bajo el umbral', 'bajo el umbral de desviación' not in html)
        self.verificar('Sin metas: explica que no hay metas asignadas', 'No tienes metas asignadas en el período Vigente' in html)
        self.verificar('Las actividades se cuentan solo del período elegido', r.context['total_asignadas'] == 0)
        self.verificar('El Tubo no muestra compromisos de otro período', r.context['compromisos_tubo'].count() == 0)

        r = cliente.get(url, {'periodo': pasado.pk})
        html = r.content.decode()
        self.verificar('Al elegir otro período se usa ese período', r.context['periodo_actual'] == pasado)
        self.verificar('Con metas: calcula el semáforo (0 % de 100 % esperado = ROJO)',
                       not r.context['sin_metas'] and r.context['semaforo'] == 'ROJO' and r.context['mi_avance']['esperado'] == 100.0)
        self.verificar('Con metas: muestra la alerta de bajo el umbral', 'bajo el umbral de desviación' in html)
        self.verificar('Cuenta las actividades del período elegido', r.context['total_asignadas'] == 1)
        self.verificar('El Tubo muestra los compromisos del período elegido', r.context['compromisos_tubo'].count() == 1)
        self.verificar('El selector queda marcado en el período elegido', f'href="?periodo={pasado.pk}" aria-current="true"' in html)

        self.verificar('Un período inválido vuelve al vigente', cliente.get(url, {'periodo': 'abc'}).context['periodo_actual'] == vigente)
        self.verificar('Un período inexistente vuelve al vigente', cliente.get(url, {'periodo': 99999}).context['periodo_actual'] == vigente)
        self.finalizar()
